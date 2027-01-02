"""Runs a plan: robots, pace, retries, pages, saved parts and one receipt at the end."""

import fcntl
import hashlib
import json
import os
import sqlite3
import time
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib.parse import unquote, unquote_plus, urlencode, urljoin, urlsplit

import httpcore2
from protego import Protego

from .config import Cursor, Link, Number, Offset, Plan, Policy, Single
from .transport import Refused, answer, opened

TRIES, MOVES = 3, 5
MOVED = (301, 302, 303, 307, 308)
ROBOTS_BYTES = 500 * 1024
SCHEMA = """
CREATE TABLE IF NOT EXISTS pace (host TEXT PRIMARY KEY, next REAL);
CREATE TABLE IF NOT EXISTS part (plan TEXT, run TEXT, ordinal INT, said TEXT, PRIMARY KEY (plan, run, ordinal));
CREATE TABLE IF NOT EXISTS receipt (id TEXT PRIMARY KEY, plan TEXT, run TEXT, said TEXT, UNIQUE (plan, run));
"""


def _wait_asked(header: str | None) -> float | None:
    if header is None:
        return None
    if header.strip().isdecimal():
        return float(header)
    try:
        return max(0.0, (parsedate_to_datetime(header) - datetime.now(UTC)).total_seconds())
    except (ValueError, TypeError):
        return None


class Runner:
    def __init__(self, state: Path, objects: Path) -> None:
        self.state, self.objects = state, objects
        objects.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(state / "state.db", isolation_level=None, timeout=60)
        # Changing a new file to WAL doesn't wait its turn, so two workers that start together take a lock first.
        with (state / "state.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.db.executescript("PRAGMA journal_mode=WAL;" + SCHEMA)
        self.robots: dict[str, Protego] = {}
        self.unread: set[str] = set()  # hosts whose robots.txt could not be read

    def turn(self, host: str, policy: Policy) -> None:
        """Take the host's next free moment, for every process that shares this state, then wait for it."""
        self.db.execute("BEGIN IMMEDIATE")
        row = self.db.execute("SELECT next FROM pace WHERE host = ?", (host,)).fetchone()
        mine = max(time.time(), row[0] if row else 0.0)
        late = mine - time.time() > policy.max_wait_s
        if not late:
            self.db.execute("REPLACE INTO pace VALUES (?, ?)", (host, mine + policy.interval_s))
        self.db.execute("COMMIT")
        if late:
            raise Refused(f"{host} asked for a longer wait than {policy.max_wait_s:g} s")
        time.sleep(max(0.0, mine - time.time()))

    def hold(self, host: str, seconds: float) -> None:
        """The publisher said how long to wait, and every process waits."""
        until = (host, time.time() + seconds)
        self.db.execute(
            "INSERT INTO pace VALUES (?, ?) ON CONFLICT DO UPDATE SET next = max(next, excluded.next)", until
        )

    def rules(self, pool: httpcore2.ConnectionPool, plan: Plan, host: str) -> Protego:
        """A host's robots.txt, from wherever it has moved to among the approved hosts."""
        at = f"https://{host}/robots.txt"
        for _ in range(MOVES + 1):
            there = str(urlsplit(at).hostname)
            if there not in (plan.policy.hosts or ()):
                break
            self.turn(there, plan.policy)
            with answer(pool, at, {"User-Agent": plan.headers["User-Agent"]}) as (status, said, body):
                if status in MOVED and "location" in said:
                    at = urljoin(at, said["location"])
                elif status >= 500 or 300 <= status < 400 or status in (401, 403, 429):
                    raise Refused(f"{host} did not give its robots.txt ({status}), so nothing was asked for")
                elif status == 200 and said.get("content-encoding", "identity") != "identity":  # packed rules
                    raise Refused(f"{host} sent its robots.txt packed, so nothing was asked for")
                else:
                    return Protego.parse(_start(body) if status == 200 else "")
        raise Refused(f"{host} keeps its robots.txt where this source may not go, so nothing was asked for")

    def allowed(self, pool: httpcore2.ConnectionPool, plan: Plan, url: str) -> None:
        host = str(urlsplit(url).hostname)
        if not plan.policy.robots:
            return
        if host in self.unread and plan.policy.robots_unreadable == "fetch":
            return
        if host not in self.robots:
            try:
                self.robots[host] = self.rules(pool, plan, host)
            except Refused:
                if plan.policy.robots_unreadable != "fetch":
                    raise
                self.unread.add(host)
                return
        if not self.robots[host].can_fetch(url, plan.headers["User-Agent"]):
            raise Refused(f"{host} asks programs not to read {urlsplit(url).path}")

    def fetch(self, pool: httpcore2.ConnectionPool, plan: Plan, url: str) -> dict[str, Any]:
        """One response, saved whole under its hash, or Refused. A redirect gets every check again, and the
        secrets go to the source's own host alone."""
        home, at = urlsplit(plan.url).hostname, url  # from the configuration, never from a page's next link
        for _ in range(MOVES + 1):
            got = self._tried(pool, plan, at, secrets=urlsplit(at).hostname == home)
            if isinstance(got, dict):
                # Where it was moved to can be a signed address, so its query is left out.
                host = str(urlsplit(at).hostname)
                rules = "unreadable" if host in self.unread else "obeyed"
                rules = rules if plan.policy.robots else "not asked for"
                return {"url": url, "served_from": f"{host}{urlsplit(at).path}", "robots": rules, **got}
            at = _clean(plan, urljoin(at, got))
        raise Refused(f"{home} redirected more than {MOVES} times")

    def _tried(
        self, pool: httpcore2.ConnectionPool, plan: Plan, url: str, *, secrets: bool
    ) -> dict[str, Any] | str:
        """One address, asked until it answers: the saved response, or where it has moved to."""
        host = str(urlsplit(url).hostname)
        if host not in (plan.policy.hosts or ()):
            raise Refused(f"{host} is not a host of this source")
        self.allowed(pool, plan, url)
        headers = dict(plan.headers)
        if secrets:
            headers |= {name: os.environ[env] for name, env in plan.secret_headers.items()}
            url = _with(url, {name: os.environ[env] for name, env in plan.secret_parameters.items()})
        for attempt in range(1, TRIES + 1):
            self.turn(host, plan.policy)
            try:
                return self._once(pool, plan, url, headers)
            except Refused as exc:
                # The next turn waits for as long as was asked, or gives up if that's too long.
                self.hold(host, exc.wait or 0.0)
                if not exc.again or attempt == TRIES:
                    raise
                time.sleep(0.5 * 2**attempt if exc.wait is None else 0.0)
        raise AssertionError

    def _once(
        self, pool: httpcore2.ConnectionPool, plan: Plan, url: str, headers: dict[str, str]
    ) -> dict[str, Any] | str:
        where = f"{urlsplit(url).hostname}{urlsplit(url).path}"
        staged = self.objects / f".{uuid.uuid4().hex}.part"
        digest, size = hashlib.sha256(), 0
        try:
            with answer(pool, url, headers) as (status, said, body), staged.open("wb") as file:
                if status in MOVED and "location" in said:
                    return said["location"]
                if status != 200:
                    wait = _wait_asked(said.get("retry-after"))
                    raise Refused(
                        f"{where} answered {status}", again=status == 429 or status >= 500, wait=wait
                    )
                if said.get("content-encoding", "identity") != "identity":
                    raise Refused(f"{where} was asked for plain bytes and sent {said['content-encoding']}")
                for chunk in body:
                    size += len(chunk)
                    if size > plan.policy.max_bytes:
                        raise Refused(f"{where} is over the limit of {plan.policy.max_bytes} bytes")
                    digest.update(chunk)
                    file.write(chunk)
                file.flush()
                os.fsync(file.fileno())
            if plan.sha256 not in (None, digest.hexdigest()):
                raise Refused(f"{where} does not have the SHA-256 it should")
            os.replace(staged, self.objects / digest.hexdigest())
        finally:
            staged.unlink(missing_ok=True)
        return {
            "sha256": digest.hexdigest(), "byte_length": size,
            "object_ref": f"objects/{digest.hexdigest()}",
            "media_type": said.get("content-type", "application/octet-stream").partition(";")[0].strip(),
            "retrieved_at": datetime.now(UTC).isoformat(),
        }  # fmt: skip

    def part(
        self, pool: httpcore2.ConnectionPool, plan: Plan, run: str, ordinal: int, url: str
    ) -> dict[str, Any]:
        """The saved part, or the fetched one: the bytes first, then the line that says so."""
        key = (plan.digest, run, ordinal)
        row = self.db.execute(
            "SELECT said FROM part WHERE plan = ? AND run = ? AND ordinal = ?", key
        ).fetchone()
        if row and (held := json.loads(row[0]))["url"] == url and self._stands(held):
            return dict(held)
        got = self.fetch(pool, plan, url)
        self.db.execute("REPLACE INTO part VALUES (?, ?, ?, ?)", (*key, json.dumps(got)))
        return got

    def _stands(self, part: dict[str, Any]) -> bool:
        """Whether a saved part is still there, and still what was saved."""
        file = self.objects / part["sha256"]
        return file.is_file() and hashlib.sha256(file.read_bytes()).hexdigest() == part["sha256"]

    def _next(self, plan: Plan, url: str, number: int, part: dict[str, Any]) -> str | None:
        """Where the next page is, or None after the last."""
        pages = plan.pages
        if isinstance(pages, Single):
            return None
        page = json.loads((self.objects / part["sha256"]).read_bytes())
        if isinstance(pages, Link):
            return urljoin(url, page[pages.field]) if page.get(pages.field) else None
        if isinstance(pages, Number):
            return (
                _with(plan.url, {pages.parameter: number + 1})
                if (page[pages.items] if pages.items else page)
                else None
            )
        if isinstance(pages, Offset):
            asked = {pages.size_parameter: pages.size, pages.parameter: pages.size * number}
            return _with(plan.url, asked) if len(page) >= pages.size else None
        mark = _at(page, pages.field)
        if not mark or (pages.items and not _at(page, pages.items)):
            return None
        return _with(plan.url, {pages.parameter: mark})

    def run(self, plan: Plan, run: str) -> dict[str, Any]:
        """Every part of one plan, then a receipt. The same plan and run give the same receipt again, and never for
        files that are gone or changed."""
        if held := self._receipt(plan, run):
            if not all(self._stands(part) for part in held["parts"]):
                raise Refused(f"{plan.source} {run} has a receipt, and a file it names is missing or changed")
            return held
        parts: list[dict[str, Any]] = []
        url: str | None = _first(plan)
        with opened() as pool:
            while url:
                if len(parts) == plan.policy.max_pages:
                    raise Refused(f"more than {plan.policy.max_pages} pages")
                if url in {p["url"] for p in parts}:
                    raise Refused("the next page is one already read")
                parts.append(self.part(pool, plan, run, len(parts) + 1, url))
                following = self._next(plan, url, len(parts), parts[-1])
                url = following and _clean(plan, following)
        name = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{plan.digest}/{run}"))
        receipt = {
            "schema_version": 1, "receipt_id": name,
            "project": plan.project, "source": plan.source, "partition": plan.inputs, "run_id": run,
            "plan_digest": plan.digest, "acquired_at": datetime.now(UTC).isoformat(), "expires_at": None,
            "parts": [{"part_id": f"{name}-{n}", "ordinal": n, **p} for n, p in enumerate(parts, 1)],
            "completion": {"condition": plan.pages.type, "part_count": len(parts)},
        }  # fmt: skip
        text = json.dumps(receipt, indent=1, sort_keys=True)
        # Another worker may have finished the same run first. One receipt stands, and both are given that one.
        said = (receipt["receipt_id"], plan.digest, run, text)
        self.db.execute("INSERT OR IGNORE INTO receipt VALUES (?, ?, ?, ?)", said)
        return self._receipt(plan, run) or receipt

    def _receipt(self, plan: Plan, run: str) -> dict[str, Any] | None:
        row = self.db.execute(
            "SELECT said FROM receipt WHERE plan = ? AND run = ?", (plan.digest, run)
        ).fetchone()
        return dict(json.loads(row[0])) if row else None


def _start(body: Iterator[bytes]) -> str:
    """As much of a robots.txt as RFC 9309 asks a reader to take, and no more of it is read."""
    text = b""
    for chunk in body:
        text += chunk
        if len(text) >= ROBOTS_BYTES:
            break
    return text[:ROBOTS_BYTES].decode("utf-8", "replace")


def _at(page: Any, path: str) -> Any:
    """What stands at a dotted path, or None."""
    for name in path.split("."):
        page = (page or {}).get(name)
    return page


def _with(url: str, asked: dict[str, Any]) -> str:
    if not asked:
        return url
    return f"{url}{'&' if urlsplit(url).query else '?'}{urlencode(asked, safe='$*:')}"


def _clean(plan: Plan, url: str) -> str:
    """An address that a publisher gave, without the secrets it may repeat. The rest stays as it was sent."""
    values = {
        os.environ[env] for env in (*plan.secret_headers.values(), *plan.secret_parameters.values())
    } - {""}
    bare, _, query = url.partition("#")[0].partition("?")

    def holds(text: str) -> bool:
        return any(v in read for v in values for read in (text, unquote(text), unquote_plus(text)))

    def secret(pair: str) -> bool:
        return unquote_plus(pair.partition("=")[0]) in plan.secret_parameters or holds(pair)

    kept = "&".join(pair for pair in query.split("&") if not secret(pair))
    if holds(bare) or holds(kept):
        raise Refused(f"{urlsplit(url).hostname} gave an address with a secret in it")
    return f"{bare}?{kept}" if kept else bare


def _first(plan: Plan) -> str:
    match plan.pages:
        case Number(parameter=name):
            return _with(plan.url, {name: 1})
        case Offset(parameter=name, size_parameter=size_name, size=size):
            return _with(plan.url, {size_name: size, name: 0})
        case Cursor(parameter=name, first=str(first)):
            return _with(plan.url, {name: first})
    return plan.url
