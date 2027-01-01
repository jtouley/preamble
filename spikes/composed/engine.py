"""Runs a plan: robots, pace, retries, pages, saved parts and one receipt at the end."""

import hashlib
import json
import os
import sqlite3
import time
import uuid
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urljoin, urlsplit

import httpcore2
from protego import Protego

from .config import Cursor, Link, Number, Offset, Plan, Single
from .transport import Refused, answer, opened

TRIES = 3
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
        self.db.executescript("PRAGMA journal_mode=WAL;" + SCHEMA)
        self.robots: dict[str, Protego | None] = {}

    def turn(self, host: str, interval: float) -> None:
        """Take the host's next free moment, for every process that shares this state, then wait for it."""
        self.db.execute("BEGIN IMMEDIATE")
        row = self.db.execute("SELECT next FROM pace WHERE host = ?", (host,)).fetchone()
        mine = max(time.time(), row[0] if row else 0.0)
        self.db.execute("REPLACE INTO pace VALUES (?, ?)", (host, mine + interval))
        self.db.execute("COMMIT")
        time.sleep(max(0.0, mine - time.time()))

    def allowed(self, pool: httpcore2.ConnectionPool, plan: Plan, url: str) -> None:
        host = str(urlsplit(url).hostname)
        if not plan.policy.robots:
            return
        if host not in self.robots:
            self.turn(host, plan.policy.interval_s)
            with answer(
                pool, f"https://{host}/robots.txt", {"User-Agent": plan.headers["User-Agent"]}
            ) as said:
                status, _, body = said
                if status >= 500 or status in (401, 403, 429):
                    raise Refused(f"{host} did not give its robots.txt ({status}), so nothing was asked for")
                text = b"".join(body)[: 500 * 1024].decode("utf-8", "replace") if status == 200 else ""
            self.robots[host] = Protego.parse(text)
        rules = self.robots[host]
        if rules and not rules.can_fetch(url, plan.headers["User-Agent"]):
            raise Refused(f"{host} asks programs not to read {urlsplit(url).path}")

    def fetch(self, pool: httpcore2.ConnectionPool, plan: Plan, url: str) -> dict[str, Any]:
        """One response, saved whole under its hash, or Refused."""
        host = str(urlsplit(url).hostname)
        if host not in (plan.policy.hosts or ()):
            raise Refused(f"{host} is not a host of this source")
        self.allowed(pool, plan, url)
        secret = {name: os.environ[env] for name, env in plan.secret_headers.items()}
        for attempt in range(1, TRIES + 1):
            self.turn(host, plan.policy.interval_s)
            try:
                return self._once(pool, plan, url, {**plan.headers, **secret})
            except Refused as exc:
                wait = exc.wait if exc.wait is not None else 0.5 * 2**attempt
                if not exc.again or attempt == TRIES or wait > plan.policy.max_wait_s:
                    raise
                time.sleep(wait)
        raise AssertionError

    def _once(
        self, pool: httpcore2.ConnectionPool, plan: Plan, url: str, headers: dict[str, str]
    ) -> dict[str, Any]:
        where = f"{urlsplit(url).hostname}{urlsplit(url).path}"
        staged = self.objects / f".{uuid.uuid4().hex}.part"
        digest, size = hashlib.sha256(), 0
        try:
            with answer(pool, url, headers) as (status, said, body), staged.open("wb") as file:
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
            "url": url, "sha256": digest.hexdigest(), "bytes": size, "media_type": said.get("content-type"),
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
        if row and (held := json.loads(row[0]))["url"] == url:
            file = self.objects / held["sha256"]
            if file.is_file() and hashlib.sha256(file.read_bytes()).hexdigest() == held["sha256"]:
                return dict(held)
        got = self.fetch(pool, plan, url)
        self.db.execute("REPLACE INTO part VALUES (?, ?, ?, ?)", (*key, json.dumps(got)))
        return got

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
                _with(plan, {pages.parameter: number + 1})
                if (page[pages.items] if pages.items else page)
                else None
            )
        if isinstance(pages, Offset):
            asked = {pages.size_parameter: pages.size, pages.parameter: pages.size * number}
            return _with(plan, asked) if len(page) >= pages.size else None
        for name in pages.field.split("."):
            page = page.get(name) or {}
        return _with(plan, {pages.parameter: page}) if page else None

    def run(self, plan: Plan, run: str) -> dict[str, Any]:
        """Every part of one plan, then a receipt. The same plan and run give the same receipt again."""
        if held := self._receipt(plan, run):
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
                url = self._next(plan, url, len(parts), parts[-1])
        receipt = {
            "schema_version": "1", "receipt_id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{plan.digest}/{run}")),
            "project": plan.project, "source": plan.source, "partition": plan.inputs, "run_id": run,
            "plan_digest": plan.digest, "acquired_at": datetime.now(UTC).isoformat(),
            "parts": [{"ordinal": n, **p} for n, p in enumerate(parts, 1)],
            "completion": {"condition": plan.pages.type, "parts": len(parts)},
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


def _with(plan: Plan, asked: dict[str, Any]) -> str:
    return f"{plan.url}{'&' if urlsplit(plan.url).query else '?'}{urlencode(asked, safe='$*:')}"


def _first(plan: Plan) -> str:
    match plan.pages:
        case Number(parameter=name):
            return _with(plan, {name: 1})
        case Offset(parameter=name, size_parameter=size_name, size=size):
            return _with(plan, {size_name: size, name: 0})
        case Cursor(parameter=name, first=str(first)):
            return _with(plan, {name: first})
    return plan.url
