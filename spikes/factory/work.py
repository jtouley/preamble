"""Runs a plan. It is the only code here that sends anything, and the only code that is given a secret.

A **job** is one partition of one source for one named run. Its record lives in the project's state, and whoever holds
its lease works on it. The number of the lease (`fence`) goes up each time it's taken, and every write checks it in the
same step. So a worker that was thought dead can finish its sentence, and can't write it down.

    asked for  ->  running  ->  succeeded
                     |  ^
                     v  |        waiting: out of time, or the publisher said later. The next start goes on from there
                   waiting
                     |
                     v
                   failed, denied, cancelled: the end of this job. Another try is another run
"""

import hashlib
import json
import os
import shutil
import time
import traceback
import uuid
from collections.abc import Callable, Iterator, Mapping
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit

from protego import Protego
from pydantic import ValidationError

from spikes.composed.transport import Refused as NotSent
from spikes.composed.transport import answer, opened

from . import secret
from .model import ENGINE, Limits, Plan, Refused, Settings, joined
from .parts import Ask, Page, Storage, shut
from .state import Doc, State

MOVES, MOVED = 5, (301, 302, 303, 307, 308)
ROBOTS_BYTES = 500 * 1024
STRIPS_UP_TO = 32 * 2**20
BUSY, RATE_LIMIT_S = 3, 61.0  # as in Covenant: how often a 429 is waited out, and for how long at least
LONGEST_RESUME_S = 86_400  # the most that `resume_within_s` takes
LOOK_S = 1  # measured on the Hub: a look takes 0.06 s, and a change 0.4 s or, now and then, 30
TURNS = 8  # how often a turn is taken anew when the store answered too late for it
ENDED = ("succeeded", "failed", "denied", "cancelled")
# Why a lost part may be fetched again. A load that a consumer rejected isn't here: the bytes are fine.
LOST = ("part_missing", "part_corrupt")


class Stopped(Exception):
    """The run ended without a receipt. `state` and `reason` are from fixed lists, and the message holds no address."""

    def __init__(self, state: str, reason: str, message: str = "") -> None:
        super().__init__(message or reason)
        self.state, self.reason = state, reason


class Busy(Stopped):
    def __init__(self, message: str) -> None:
        super().__init__("held", "already_running", message)


class Conflict(Stopped):
    def __init__(self, message: str) -> None:
        super().__init__("held", "conflict", message)


class Lost(Stopped):
    def __init__(self) -> None:
        super().__init__("held", "lease_lost", "another worker has taken this job over")


def job_of(plan: Plan, run: str) -> str:
    """The same source, partition and run name are one job, wherever and however often it's started."""
    said = json.dumps([plan.project, plan.source, plan.partition or plan.parameters, run], sort_keys=True)
    return str(uuid.uuid5(uuid.NAMESPACE_URL, said))


def _stamp(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, UTC).isoformat()


def _wait_asked(header: str | None, now: float) -> float | None:
    if header is None:
        return None
    if header.strip().isdecimal():
        return float(header)
    try:
        return max(0.0, parsedate_to_datetime(header).timestamp() - now)
    except (ValueError, TypeError):
        return None


def _accepted(where: str, status: int, said: Mapping[str, str], now: float) -> None:
    if status not in (200, 201, 202):
        wait = _wait_asked(said.get("retry-after"), now)
        wait = max(wait or 0, RATE_LIMIT_S) if status == 429 or (status == 503 and wait) else None
        raise NotSent(f"{where} answered {status}", again=status == 429 or status >= 500, wait=wait)
    if said.get("content-encoding", "identity") != "identity":
        raise NotSent(f"{where} was asked for plain bytes and sent packed ones")


def _robots(status: int, said: Mapping[str, str], body: Iterator[bytes]) -> Protego | None:
    """A publisher's rules, where 404 means that there are none, and None that they couldn't be read."""
    if status >= 500 or 300 <= status < 400 or status in (401, 403, 429):
        return None
    if status == 200 and said.get("content-encoding", "identity") != "identity":
        return None  # packed rules read as text would be no rules
    text = b""
    for chunk in body if status == 200 else ():
        text += chunk
        if len(text) >= ROBOTS_BYTES:
            break
    return Protego.parse(text[:ROBOTS_BYTES].decode("utf-8", "replace"))


class Runner:
    def __init__(
        self, state: State, objects: Storage, disk: Path, *, who: str | None = None,
        environ: Mapping[str, str] = os.environ, handles: Mapping[str, Path] | None = None,
        clock: Callable[[], float] = time.time, sleep: Callable[[float], None] = time.sleep, lease_s: float = 300,
        choices: Mapping[str, Any] | None = None,
    ) -> None:  # fmt: skip
        self.state, self.objects = state, objects
        self.staging = disk / "staging"
        self.disk = self.staging / f"{os.getpid()}-{uuid.uuid4().hex}"
        self.who, self.environ, self.handles = who or uuid.uuid4().hex, environ, handles or {}
        self.clock, self.sleep, self.lease_s, self.choices = clock, sleep, lease_s, choices or {}
        self.robots: dict[str, Protego | None] = {}
        self.window: dict[str, tuple[float, float]] = {}  # a publisher's turns that are ours: from, to
        self.heard: dict[str, float] = {}  # when we last looked whether it said to wait
        self.asked, self.looked = 0, 0.0

    def sent(self) -> None:
        """A request has gone out, and nothing is written down yet. An experiment dies here, or after `noted`."""

    def noted(self) -> None:
        """An answer is saved."""

    # --- the job ---

    def run(self, plan: Plan, run: str, *, follows: Doc | None = None) -> Doc:
        """The receipt of this job, new or as it was. `follows` names the request to fetch a lost part again."""
        used = self._before(plan)
        job = self._claim(plan, run, follows)
        if job["state"] == "succeeded":
            return self._finished(plan, job)
        self._sweep_after_the_dead()
        self.disk.mkdir(parents=True, exist_ok=True)
        try:
            return self._work(used, job)
        except Stopped as exc:
            if exc.state in (*ENDED, "waiting"):
                self._end(job, exc.state, exc.reason)
            raise
        except (Refused, NotSent) as exc:
            self._end(job, "failed", "refused")
            raise Stopped("failed", "refused", str(exc)) from None
        except (PermissionError, LookupError, TypeError, ValueError, AttributeError) as exc:
            self._end(job, "failed", "part_broken")
            # Where, and not its words: those may quote an answer. A person finds them by running it again.
            at = traceback.extract_tb(exc.__traceback__)[-1]
            raise Stopped("failed", "part_broken", f"{type(exc).__name__} in {Path(at.filename).name}:{at.lineno}") from exc  # fmt: skip
        finally:
            shutil.rmtree(self.disk, ignore_errors=True)  # what wasn't to be kept

    def _before(self, plan: Plan) -> Plan:
        """What can be known without asking anybody. Returns the plan with the limits that a person added."""
        chosen = self.choices.get(plan.source, {})
        plan = plan.model_copy(update={"settings": self._tightened(plan, chosen)})
        if plan.settings.stays == "machine" and self.objects.place != "machine":
            raise Refused(f"{plan.source} may not leave this machine, and these files go to a shared store")
        self.secrets = {
            env: secret.checked(env, self.environ.get(env))
            for env in (*plan.secret_headers.values(), *plan.secret_parameters.values())
        }
        self.agent = ""
        if plan.parts["request"]["type"] != "handle":
            if plan.settings.user_agent_env is None:
                raise Refused("nobody is named in `user_agent_env`, and a publisher should know who asks")
            self.agent = self.environ.get(plan.settings.user_agent_env, "")
            if not self.agent:
                raise Refused(f"{plan.settings.user_agent_env} is not set")
        if chosen.get("paused"):
            raise Stopped("held", "paused", f"{plan.source} is paused by choice {chosen['id']}")
        if plan.settings.may_store is False and plan.settings.keep == "bytes":
            raise Stopped(
                "held", "storage_barred", f"{plan.source} may not be kept, by choice {chosen['id']}"
            )
        if plan.paid and plan.settings.keep == "fingerprint":
            raise Stopped("held", "storage_barred", f"{plan.source} is paid for, and choice {chosen['id']} would throw the answer away")  # fmt: skip
        return plan

    def _tightened(self, plan: Plan, chosen: Mapping[str, Any]) -> Settings:
        try:
            limits = Limits.model_validate(chosen.get("limits") or {})
        except ValidationError:
            raise Stopped(
                "held", "choices_unreadable", f"choice {chosen['id']} says more than a limit"
            ) from None
        said = Settings.model_validate(limits.model_dump(exclude_none=True))
        return joined([("plan", plan.settings), ("choice", said)])[0]

    def _claim(self, plan: Plan, run: str, follows: Doc | None) -> Doc:
        name, now = job_of(plan, run), self.clock()
        job, turn, mark = f"job/{name}", f"turn/{plan.source}", self._mark(plan)
        root = self._chain(plan, follows) if follows else None
        again = f"again/{root}"

        def decide(held: Mapping[str, Doc | None]) -> dict[str, Doc | None]:
            was = held[job]
            if was is not None:
                self._same(plan, was, run)
                if was["state"] in ENDED:
                    return {job: was}
            self._free(was, held[turn], name, plan.source, run)
            new = self._taken(was, {
                "version": 1, "job": name, "run": run, "source": plan.source, "partition": plan.partition,
                "plan_digest": plan.digest, "engine": ENGINE, "since": (held[mark] or {}).get("mark"),
                "follows": follows, "root": root or name, "started": _stamp(now), "attempt": 0, "fence": 0,
            })  # fmt: skip
            wrote: dict[str, Doc | None] = {job: new, turn: {"job": name, "until": new["until"]}}
            if follows and was is None:
                wrote[again] = self._allowed_again(plan, held[again], follows)
            return {**wrote, **_line(new, now)}

        got = self.state.change([job, turn, mark, *([again] if root else [])], decide)[job]
        assert got is not None
        if got["state"] in ENDED and got["state"] != "succeeded":
            raise Stopped(
                got["state"], got["reason"], f"{run} ended as {got['state']}. Another try is another run"
            )
        return got

    def _taken(self, was: Doc | None, fresh: Doc) -> Doc:
        """The job as ours for one lease. Unless we hold it already, the fence goes up, and whoever held it can't write."""
        now = self.clock()
        new = {**fresh, "attempt": 0, "fence": 0, "cancel": False, **(was or {}),
               "state": "running", "reason": None, "who": self.who, "until": now + self.lease_s}  # fmt: skip
        if was and was["who"] == self.who and was["until"] > now:
            return new
        return new | {"fence": new["fence"] + 1, "attempt": new["attempt"] + 1}

    def _free(self, was: Doc | None, turn: Doc | None, name: str, source: str, run: str) -> None:
        """Neither this job nor its source is in the hands of somebody who still lives."""
        now = self.clock()
        if was and was["who"] != self.who and was["until"] > now:
            raise Busy(f"{run} is being worked on until {_stamp(was['until'])}")
        if turn and turn["job"] != name and turn["until"] > now:
            raise Busy(f"{source} is being read by another run")

    def _same(self, plan: Plan, was: Doc, run: str) -> None:
        if was["engine"].partition(".")[0] != ENGINE.partition(".")[0]:
            raise Conflict(
                f"{run} was begun by version {was['engine']}, and this is {ENGINE}. Start another run"
            )
        if was["plan_digest"] != plan.digest:
            raise Conflict(
                f"{run} was begun with another plan. Start another run, so that the two aren't mixed"
            )

    def _chain(self, plan: Plan, follows: Doc) -> str:
        """The first job of the line that this one wants to add to."""
        if missing := {"request", "receipt", "reason", "authorized_by"} - follows.keys():
            raise Refused(f"a request to fetch again has to say {sorted(missing)}")
        if follows["reason"] not in LOST:
            raise Refused(f"{follows['reason']} is no reason to ask a publisher again")
        receipt = self.state.read(f"receipt/{follows['receipt']}")
        if receipt is None or receipt["plan_digest"] != plan.digest:
            raise Refused("there is no such receipt of this plan")
        job = self.state.read(f"job/{receipt['job']}")
        assert job is not None
        return str(job["root"])

    def _allowed_again(self, plan: Plan, held: Doc | None, follows: Doc) -> Doc:
        asked = list((held or {}).get("requests", []))
        if follows["request"] not in asked:
            asked.append(follows["request"])
        if len(asked) > (plan.settings.reacquire or 0):
            raise Stopped("held", "asked_again_enough", f"{plan.source}: a lost part was fetched again {len(asked) - 1} time(s), and that is the limit")  # fmt: skip
        return {"requests": asked}

    def _finished(self, plan: Plan, job: Doc) -> Doc:
        receipt = self.state.read(f"receipt/{job['receipt']}")
        assert receipt is not None
        if self.state.read(f"gone/{receipt['receipt_id']}"):
            raise Stopped(
                "held", "expired", "this run has a receipt, and its files were deleted when their time was up"
            )
        for part in receipt["parts"]:
            if part["object_ref"] and not self._stands(part):
                raise Stopped(
                    "held", "part_missing", "this run has a receipt, and a file it names is gone or changed"
                )
        return receipt

    def cancel(self, plan: Plan, run: str) -> str:
        """Stops a job from anywhere. If it's done already, its receipt stands."""
        job = f"job/{job_of(plan, run)}"

        def decide(held: Mapping[str, Doc | None]) -> dict[str, Doc | None]:
            was = held[job]
            if was is None:
                raise Refused(f"there is no run {run}")
            if was["state"] in ENDED:
                return {job: was}
            now = self.clock()
            idle = was["until"] <= now or was["state"] == "waiting"
            new = {**was, "cancel": True}
            new |= {"state": "cancelled", "reason": "cancelled", "until": 0} if idle else {}
            return {job: new, **(_line(new, now) if idle else {})}

        return str((self.state.change([job], decide)[job] or {})["state"])

    def _mine(self, job: Doc, was: Doc | None) -> Doc:
        """The job as it stands, if it's still ours to write to."""
        if was is None or was["fence"] != job["fence"] or was["who"] != self.who:
            raise Lost
        if was["cancel"]:
            raise Stopped("cancelled", "cancelled")
        return was

    def _beat(self, job: Doc) -> None:
        """Before each request: still ours, not cancelled, and not for the store to guess whether we live."""
        key, now = f"job/{job['job']}", self.clock()
        if now < job["until"] - self.lease_s * 2 / 3 and self.state.turns_s:
            # A change costs seconds there, so it comes with each third of the lease. A look costs a fraction of one.
            if now - self.looked >= LOOK_S:
                self.looked = now
                self._mine(job, self.state.read(key))
            return
        turn = f"turn/{job['source']}"

        def decide(held: Mapping[str, Doc | None]) -> dict[str, Doc | None]:
            was = self._mine(job, held[key])
            return {
                key: {**was, "until": now + self.lease_s},
                turn: {"job": job["job"], "until": now + self.lease_s},
            }

        job["until"] = (self.state.change([key, turn], decide)[key] or {})["until"]

    def _end(self, job: Doc, state: str, reason: str) -> None:
        key, turn = f"job/{job['job']}", f"turn/{job['source']}"

        def decide(held: Mapping[str, Doc | None]) -> dict[str, Doc | None]:
            was = held[key]
            if was is None or was["fence"] != job["fence"] or was["state"] in ENDED:
                return {}
            new = {**was, "state": state, "reason": reason, "until": 0}
            return {key: new, turn: None, **_line(new, self.clock()), **self._given_back(held)}

        self.state.change([key, turn, *self.window], decide)

    # --- the work ---

    def _work(self, plan: Plan, job: Doc) -> Doc:
        self.job, self.waits, self.began = job, list(plan.settings.retry_waits_s or ()), self.clock()
        parts = self._saved(plan, job)
        pages = plan.made("pages")
        incremental = plan.made("incremental") if "incremental" in plan.parts else None
        with shut():
            since = incremental.since(job["since"]) if incremental else {}
            first = plan.made("request").first(plan.parameters, since)
        ask, place, mark = (
            (_ask(parts[-1]["next"]), parts[-1]["place"], parts[-1]["mark"])
            if parts
            else (first, None, job["since"])
        )
        seen: list[Page] = [self._page(part) for part in parts if part["keep"]]
        with opened() as pool:
            while ask is not None:
                self._may_ask(plan, ask, parts)
                self._beat(job)
                self._pause(ask.wait_s)
                part, page = self._fetch(pool, plan, job, ask, len(parts) + 1)
                with shut():
                    following = pages.after(page, first, place)
                    if incremental and ask.keep:
                        mark = incremental.mark(page, mark)
                following, place = following or (None, None)
                part |= {"next": _said(self._proposal(plan, following)), "place": place, "mark": mark}
                self._note(job, part)
                self.noted()
                parts.append(part)
                seen += [page] if ask.keep else []
                ask = _ask(part["next"])
        with shut():
            missing = plan.made("completion").missing(seen)
        if missing:
            raise Stopped("failed", "incomplete", missing)
        return self._commit(plan, job, [p for p in parts if p["keep"]], mark)

    def _may_ask(self, plan: Plan, ask: Ask, parts: list[Doc]) -> None:
        if self.clock() - self.began >= (plan.settings.time_limit_s or 0):
            raise Stopped("waiting", "out_of_time")
        if len(parts) >= (plan.settings.max_requests or 0):
            raise Stopped("failed", "too_many_requests")
        before = [(p["ask"]["url"], p["ask"]["body"]) for p in parts if p["keep"]]
        if ask.keep and (ask.url, ask.body) in before:
            raise Stopped("failed", "page_repeated")

    def _saved(self, plan: Plan, job: Doc) -> list[Doc]:
        """The parts of an earlier try, unless the first is too old or one is gone: then the list may have moved. What was
        paid for is never too old, and its note isn't deleted."""
        names = self.state.names(f"part/{job['job']}/")
        parts = [said for name in names if (said := self.state.read(name))]
        if not parts:
            return []
        age = self.clock() - datetime.fromisoformat(parts[0]["retrieved_at"]).timestamp()
        whole = all(not p["keep"] or (p["object_ref"] and self._stands(p)) for p in parts)
        paid = any(p["bought"] for p in parts)
        if whole and (paid or age <= (plan.settings.resume_within_s or 0)):
            return parts
        names = [name for name, said in zip(names, parts, strict=True) if not said["bought"]]
        self.state.change([f"job/{job['job']}"], lambda held: self._mine(job, held[f"job/{job['job']}"]) and dict.fromkeys(names))  # fmt: skip
        return []

    def _stands(self, part: Doc) -> bool:
        file = self.objects.path(part["object_ref"])
        if file is None:
            return False
        with file.open("rb") as held:
            return hashlib.file_digest(held, "sha256").hexdigest() == part["sha256"]

    def _page(self, part: Doc) -> Page:
        file = self.objects.path(part["object_ref"]) if part["object_ref"] else None
        return Page(part["url"], file or Path(os.devnull), part["marks"])

    def _proposal(self, plan: Plan, ask: Ask | None) -> Ask | None:
        """What a part would like to ask next, without our key where the publisher repeated it."""
        if ask is None:
            return None
        home = urlsplit(ask.url).hostname == self._home(plan)
        url = secret.clean(ask.url, self.secrets.values(), plan.secret_parameters, home=home)
        return Ask(url, ask.method, ask.body, ask.wait_s, ask.keep)

    def _home(self, plan: Plan) -> str | None:
        """The one host that is sent the keys: the one the configuration names, never one that a page names."""
        return urlsplit(plan.parts["request"]["settings"].get("url", "")).hostname

    def _note(self, job: Doc, part: Doc) -> None:
        key, name = f"job/{job['job']}", f"part/{job['job']}/{part['number']:05}"
        bill = f"spend/{job['source']}"

        def decide(held: Mapping[str, Doc | None]) -> dict[str, Doc | None]:
            self._mine(job, held[key])
            return {name: part, **self._settled(held[bill], part.get("bought"), "charged", bill, name)}

        self.state.change([key, bill], decide, soon=part.get("bought") is None)

    def _commit(self, plan: Plan, job: Doc, parts: list[Doc], mark: Any) -> Doc:
        """The receipt, the mark and the end of the job, in one step."""
        now = self.clock()
        oldest = min(datetime.fromisoformat(p["retrieved_at"]).timestamp() for p in parts)
        name = str(uuid.uuid5(uuid.NAMESPACE_URL, job["job"]))
        key, turn, marks, days = (
            f"job/{job['job']}",
            f"turn/{job['source']}",
            self._mark(plan),
            plan.settings.keep_days,
        )
        fields = ("url", "served_from", "sha256", "byte_length", "media_type", "retrieved_at", "object_ref",
                  "robots", "sent_sha256", "marks")  # fmt: skip
        receipt = {
            "version": 1, "receipt_id": name, "project": plan.project, "source": plan.source, "job": job["job"],
            "run": job["run"], "partition": plan.partition, "plan_digest": job["plan_digest"], "engine": ENGINE,
            "source_revision": hashlib.sha256("".join(p["sha256"] for p in parts).encode()).hexdigest(),
            "acquired_at": _stamp(now), "expires_at": _stamp(oldest + days * 86400) if days else None,
            "keep": plan.settings.keep, "stays": plan.settings.stays, "deletion": plan.settings.deletion,
            "range": {"since": job["since"], "until": mark} if "incremental" in plan.parts else None,
            "completion": {"by": plan.parts["completion"]["type"], "part_count": len(parts)},
            "follows": job["follows"], "choice": self.choices.get(plan.source, {}).get("id"),
            "parts": [{"ordinal": n, **{f: p[f] for f in fields}} for n, p in enumerate(parts, 1)],
        }  # fmt: skip

        def decide(held: Mapping[str, Doc | None]) -> dict[str, Doc | None]:
            was = held[key]
            if was and was["state"] == "succeeded" and was["fence"] == job["fence"]:
                return {}
            new = {**self._mine(job, was), "state": "succeeded", "reason": None, "receipt": name, "until": 0}
            wrote = {
                key: new,
                turn: None,
                f"receipt/{name}": receipt,
                **_line(new, now),
                **self._given_back(held),
            }
            return wrote | ({marks: {"mark": mark, "receipt": name}} if "incremental" in plan.parts else {})

        self.state.change([key, *self.window], decide)
        return receipt

    def _mark(self, plan: Plan) -> str:
        """One mark for what the address asks about. A parameter that isn't in it, such as the day of the run, makes
        no new beginning."""
        asked = json.dumps(plan.parts["request"]["settings"])
        fixed = {k: v for k, v in plan.parameters.items() if "{" + k + "}" in asked}
        return f"mark/{plan.source}/{hashlib.sha256(json.dumps(fixed, sort_keys=True).encode()).hexdigest()[:16]}"

    # --- one request ---

    def _fetch(self, pool: Any, plan: Plan, job: Doc, ask: Ask, number: int) -> tuple[Doc, Page]:
        if plan.paid and (held := self._bought(plan, ask)):
            return {**held, "number": number}, self._page(held)
        bought = self._reserve(plan, job, ask) if plan.paid else None
        staged = self.disk / f"{uuid.uuid4().hex}.part"
        try:
            got = self._picked(plan, ask, staged) if ask.url.startswith("handle:") else self._answered(pool, plan, ask, staged)  # fmt: skip
            got |= self._without_key(plan, staged)
            part = {
                "number": number, "url": ask.url, "ask": _said(ask), "keep": ask.keep, "bought": bought,
                "retrieved_at": _stamp(self.clock()), **got,
            }  # fmt: skip
            kept = ask.keep and plan.settings.keep == "bytes"
            if kept:
                part["object_ref"] = self.objects.put(staged, part["sha256"])
                return part, self._page(part)
            part["object_ref"] = None
            held = self.disk / f"{job['job']}-{number}.read"
            staged.replace(held)  # a part reads it until the run ends, and then it's gone
            return part, Page(ask.url, held, got["marks"])
        finally:
            staged.unlink(missing_ok=True)

    def _sweep_after_the_dead(self) -> None:
        """A process that was killed leaves what it was reading. The next one on this machine deletes it."""
        for folder in self.staging.glob("*-*"):
            if not Path(f"/proc/{folder.name.partition('-')[0]}").exists():
                shutil.rmtree(folder, ignore_errors=True)

    def _without_key(self, plan: Plan, staged: Path) -> Doc:
        """The bytes as sent, unless they repeat our key. Then nothing is kept, or a copy without it that says so."""
        wanted = secret.sought(self.secrets.values())
        with staged.open("rb") as file:
            sent = hashlib.file_digest(file, "sha256").hexdigest()
        if not secret.stands_in(staged, wanted):
            return {"sha256": sent, "sent_sha256": None, "byte_length": staged.stat().st_size}
        if plan.settings.echoed_secret != "strip" or staged.stat().st_size > STRIPS_UP_TO:  # noqa: S105
            raise Stopped("failed", "secret_echoed", "the answer repeats our key, so it was not kept")
        secret.strip(staged, wanted)
        return {"sha256": hashlib.sha256(staged.read_bytes()).hexdigest(), "sent_sha256": sent, "byte_length": staged.stat().st_size}  # fmt: skip

    def _picked(self, plan: Plan, ask: Ask, staged: Path) -> Doc:
        source = self.handles.get(ask.url.removeprefix("handle:"))
        if source is None:
            raise Refused(f"no file was handed in as {ask.url.removeprefix('handle:')}")
        size = 0
        with source.open("rb") as file, staged.open("wb") as out:
            while chunk := file.read(2**16):
                size += len(chunk)
                if size > (plan.settings.max_bytes or 0):
                    raise Stopped("failed", "too_large")
                out.write(chunk)
            out.flush()
            os.fsync(out.fileno())
        return {
            "served_from": None,
            "media_type": "application/octet-stream",
            "robots": "not asked for",
            "marks": {},
        }

    def _answered(self, pool: Any, plan: Plan, ask: Ask, staged: Path) -> Doc:
        """One answer, over as many redirects as it takes, each of them checked like the first."""
        at = ask.url
        for _ in range(MOVES + 1):
            got = self._tried(pool, plan, ask, at, staged)
            if isinstance(got, dict):
                return {**got, "served_from": f"{urlsplit(at).hostname}{urlsplit(at).path}", "robots": self._rules_said(plan, at)}  # fmt: skip
            if ask.method != "GET":
                raise Stopped("failed", "post_redirected")
            at = urljoin(at, got)
            at = secret.clean(at, self.secrets.values(), plan.secret_parameters, home=urlsplit(at).hostname == self._home(plan))  # fmt: skip
        raise Stopped("failed", "too_many_redirects")

    def _tried(self, pool: Any, plan: Plan, ask: Ask, url: str, staged: Path) -> Doc | str:
        host = str(urlsplit(url).hostname)
        if host not in (plan.settings.hosts or ()):
            raise Stopped("denied", "host_not_allowed", f"{host} is not a host of this source")
        self._obey(pool, plan, url)
        headers = {**plan.headers, "User-Agent": self.agent}
        if host == self._home(plan):
            headers |= {name: self.secrets[env] for name, env in plan.secret_headers.items()}
            url = _keyed(url, {name: self.secrets[env] for name, env in plan.secret_parameters.items()})
        once, busy = ask.method != "GET" or plan.paid is not None, 0
        while True:
            self._turn(plan, host)
            try:
                return self._once(pool, plan, ask, url, headers, staged)
            except NotSent as exc:
                busy = self._after_a_no(plan, host, exc, once, busy)

    def _after_a_no(self, plan: Plan, host: str, no: NotSent, once: bool, busy: int) -> int:
        """Waits as long as it takes until the same may be asked again, or ends the run. `busy` counts how often the
        publisher was there and said when to come back, which uses up none of the run's own waits."""
        asked = no.wait or 0.0
        self._hold(plan, host, asked)
        if not no.again:
            raise Stopped("failed", "refused", str(no)) from None
        if asked > (plan.settings.max_wait_s or 0):
            self._next_wait(asked, once, "publisher_said_later", str(no))
            return 0
        if asked and not once:
            self._pause(asked)
            if busy < BUSY:
                return busy + 1
        self._next_wait(0, once, "no_answer", str(no))
        return 0

    def _next_wait(self, asked: float, once: bool, reason: str, why: str) -> None:
        """One of the run's waits, as Covenant counts them: for the whole run, and never one shorter than was asked for."""
        self.waits = [wait for wait in self.waits if wait >= asked]
        if once or not self.waits:
            raise Stopped("failed" if once and reason == "no_answer" else "waiting", reason, why) from None
        self._pause(self.waits.pop(0))

    def _pause(self, seconds: float) -> None:
        """Waits, and shows now and then that we live, so that nobody takes the job over and a cancel is heard."""
        until = self.clock() + seconds
        while (left := until - self.clock()) > 0:
            self.sleep(min(left, self.lease_s / 3))
            self._beat(self.job)

    def _once(
        self, pool: Any, plan: Plan, ask: Ask, url: str, headers: dict[str, str], staged: Path
    ) -> Doc | str:
        where, limit = f"{urlsplit(url).hostname}{urlsplit(url).path}", plan.settings.max_bytes or 0
        body = None if ask.body is None else json.dumps(ask.body).encode()
        headers = headers | (
            {"Content-Type": "application/json", "Content-Length": str(len(body))} if body else {}
        )
        size, began = 0, self.clock()
        self.asked += 1
        with (
            answer(pool, url, headers, ask.method, body) as (status, said, chunks),
            staged.open("wb") as file,
        ):
            self.sent()
            if status in MOVED and "location" in said:
                return said["location"]
            _accepted(where, status, said, self.clock())
            for chunk in chunks:
                size += len(chunk)
                if size > limit:
                    raise Stopped("failed", "too_large", f"{where} is over the limit of {limit} bytes")
                if self.clock() - began > (plan.settings.max_seconds or 0):
                    raise Stopped("failed", "too_slow", f"{where} took over {plan.settings.max_seconds:g} s")
                file.write(chunk)
            file.flush()
            os.fsync(file.fileno())
        kind = said.get("content-type", "application/octet-stream").partition(";")[0].strip()
        marks = {name: said[name] for name in Page.HEADERS if name in said}
        wanted = secret.sought(self.secrets.values())
        if wanted and any(map(wanted.in_text, marks.values())):
            marks = {}
        return {"media_type": kind, "marks": marks}

    # --- the publisher's rules ---

    def _rules_said(self, plan: Plan, url: str) -> str:
        if plan.settings.robots == "ignore":
            return "not asked for"
        return "unreadable" if self.robots.get(str(urlsplit(url).hostname)) is None else "obeyed"

    def _obey(self, pool: Any, plan: Plan, url: str) -> None:
        host = str(urlsplit(url).hostname)
        if plan.settings.robots == "ignore":
            return
        if host not in self.robots:
            self.robots[host] = self._rules(pool, plan, host)
        rules = self.robots[host]
        if rules is None and plan.settings.robots_unreadable != "fetch":
            del self.robots[host]
            raise Stopped(
                "waiting",
                "robots_unreadable",
                f"{host} did not give its robots.txt, so nothing was asked for",
            )
        if rules is not None and not rules.can_fetch(url, self.agent):
            raise Stopped("denied", "robots", f"{host} asks programs not to read {urlsplit(url).path}")

    def _rules(self, pool: Any, plan: Plan, host: str) -> Protego | None:
        at = f"https://{host}/robots.txt"
        for _ in range(MOVES + 1):
            there = str(urlsplit(at).hostname)
            if there not in (plan.settings.hosts or ()):
                return None
            self._turn(plan, there)
            try:
                with answer(pool, at, {"User-Agent": self.agent}) as (status, said, body):
                    if status not in MOVED or "location" not in said:
                        return _robots(status, said, body)
                    at = urljoin(at, said["location"])
            except NotSent:
                return None
        return None

    def _group(self, plan: Plan, host: str) -> str:
        """Hosts of one site share its turns, as Covenant has it. Another name joins what a site's name doesn't."""
        return f"quota/{plan.settings.quota_group or '.'.join(host.split('.')[-2:])}"

    def _turn(self, plan: Plan, host: str) -> None:
        """Waits for our next moment with this publisher. Turns are taken from the state, so every machine that shares it
        waits its turn, and for `turns_s` ahead where a change is slow. One that has passed by the time the store has
        answered belongs to somebody else. Then another is taken, as much later as the store has shown to need."""
        key, gap, lead = self._group(plan, host), 1 / (plan.settings.requests_per_second or 1), 0.0
        slack = max(gap / 20, 0.01)
        for _ in range(TURNS):
            self._listen(key)
            start, end = self.window.get(key, (0.0, 0.0))
            if max(self.clock(), start) > end - gap + slack:
                start, end = self.window[key] = self._taken_turns(plan, key, gap, lead)
            if start - self.clock() > LOOK_S:
                self._pause(start - self.clock() - LOOK_S / 2)
                continue
            self.sleep(max(0.0, start - self.clock()))
            now = self.clock()
            if now <= end - gap + slack:
                self.window[key] = (max(start, now) + gap, end)
                return
            lead = 2 * (lead + now - start)
        raise Stopped("waiting", "turns_missed", f"{key}: the store is too slow to take a turn in time")

    def _taken_turns(self, plan: Plan, key: str, gap: float, lead: float) -> tuple[float, float]:
        span, now = max(1, int(self.state.turns_s / gap)) * gap, self.clock()

        def decide(held: Mapping[str, Doc | None]) -> dict[str, Doc | None]:
            was = held[key] or {"next": 0.0}
            begin = max(now + lead, was["next"])
            if begin - now > (plan.settings.max_wait_s or 0):
                said = was.get("wait", 0) > now
                raise Stopped("waiting", "publisher_said_later" if said else "turns_taken", f"{key} is taken for longer than we may wait")  # fmt: skip
            return {key: {**was, "next": begin + span, "by": self.who}}

        end = (self.state.change([key], decide)[key] or {})["next"]
        self.heard[key] = self.clock()
        return end - span, end

    def _listen(self, key: str) -> None:
        """Whether the publisher has told somebody else to wait, since we took our turns. Then they're void."""
        if key not in self.window or self.clock() - self.heard.get(key, 0) < LOOK_S:
            return
        self.heard[key] = self.clock()
        if ((self.state.read(key) or {}).get("wait") or 0) > max(self.clock(), self.window[key][0]):
            del self.window[key]

    def _hold(self, plan: Plan, host: str, seconds: float) -> None:
        """The publisher said how long to wait, and everybody waits."""
        if not seconds:
            return
        key, until = self._group(plan, host), self.clock() + seconds
        self.window.pop(key, None)

        def decide(held: Mapping[str, Doc | None]) -> dict[str, Doc | None]:
            was = held[key] or {"next": 0.0}
            return {key: {**was, "next": max(until, was["next"]), "wait": max(until, was.get("wait", 0))}}

        self.state.change([key], decide)

    def _given_back(self, held: Mapping[str, Doc | None]) -> dict[str, Doc | None]:
        """The turns that we took and don't need, if nobody has taken any after them."""
        return {
            key: {**was, "next": start}
            for key, (start, end) in self.window.items()
            if (was := held[key]) and was.get("by") == self.who and was["next"] == end and start < end
        }

    # --- what costs ---

    def _reserve(self, plan: Plan, job: Doc, ask: Ask) -> str:
        """Written down before it's sent. One whose outcome nobody noted stops everything until a person has looked."""
        assert plan.paid is not None
        bill, key = f"spend/{plan.source}", f"job/{job['job']}"
        what = self._wanted(plan, ask)
        mine = f"{job['job']}:{job['fence']}"
        month, price, budget = _stamp(self.clock())[:7], plan.paid.price, plan.paid.per_month

        def decide(held: Mapping[str, Doc | None]) -> dict[str, Doc | None]:
            self._mine(job, held[key])
            said = dict((held[bill] or {}).get("asked", {}))
            was = said.get(what)
            if was and was["state"] == "sent" and was["by"] != mine:
                raise Stopped("waiting", "charge_unclear", "a paid request was sent and its answer never noted. See whether it was charged, then settle it")  # fmt: skip
            if was and was["state"] == "charged":
                raise Stopped(
                    "failed",
                    "bought_already",
                    "this was bought before and its file is gone. It is not bought twice",
                )
            spent = sum(
                s["price"] for s in said.values() if s["month"] == month and s["state"] != "not_charged"
            )
            if not was or was["state"] == "not_charged":
                if spent + price > budget:
                    raise Stopped("waiting", "budget_spent", f"{spent:g} of {budget:g} spent in {month}")
                said[what] = {"state": "sent", "price": price, "month": month, "by": mine}
            return {bill: {"asked": said}}

        self.state.change([bill, key], decide)
        return what

    def _wanted(self, plan: Plan, ask: Ask) -> str:
        """One purchase: this request for this partition. Next month's refresh is another partition, and bought anew."""
        said = [ask.url, ask.method, ask.body, plan.partition]
        return hashlib.sha256(json.dumps(said, sort_keys=True).encode()).hexdigest()[:24]

    def _bought(self, plan: Plan, ask: Ask) -> Doc | None:
        """An answer that an earlier run paid for, if its file still stands. Whatever became of that run, it's used."""
        bill = self.state.read(f"spend/{plan.source}") or {"asked": {}}
        note = bill["asked"].get(self._wanted(plan, ask), {}).get("part")
        part = self.state.read(note) if note else None
        return part if part and self._stands(part) else None

    def _settled(
        self, held: Doc | None, what: str | None, outcome: str, bill: str, part: str | None = None
    ) -> dict[str, Doc | None]:
        if what is None or held is None:
            return {}
        said = dict(held["asked"])
        said[what] = {**said[what], "state": outcome} | ({"part": part} if part else {})
        return {bill: {"asked": said}}

    def unclear(self, source: str) -> list[str]:
        said = (self.state.read(f"spend/{source}") or {}).get("asked", {})
        return [what for what, entry in said.items() if entry["state"] == "sent"]

    def settle(self, source: str, what: str, *, charged: bool) -> None:
        """A person, or the provider's own list of charges, says what came of it."""
        bill = f"spend/{source}"
        outcome = "charged" if charged else "not_charged"
        self.state.change([bill], lambda held: self._settled(held[bill], what, outcome, bill))

    # --- the end of a copy ---

    def expire(self) -> list[Doc]:
        """Deletes the files of every receipt whose time is up, and the pages of runs that ended without one. A receipt
        stays, with a note of what came of it. A source that is being read is left for the next time."""
        moment = datetime.fromtimestamp(self.clock(), UTC)
        receipts = [r for name in self.state.names("receipt/") if (r := self.state.read(name))]
        gone = {name.removeprefix("gone/") for name in self.state.names("gone/")}
        over = [r for r in receipts if _over(r, moment) and r["receipt_id"] not in gone]
        live = {
            p["object_ref"]
            for r in receipts
            if r not in over and r["receipt_id"] not in gone
            for p in r["parts"]
        }
        wrote: list[Doc] = []
        me = f"expire-{self.who}"
        jobs = [j for name in self.state.names("job/") if (j := self.state.read(name))]
        left = {j["job"]: parts for j in jobs if (parts := self._left_over(j))}
        for source in sorted({r["source"] for r in over} | {j["source"] for j in jobs if j["job"] in left}):
            try:
                self.state.change([f"turn/{source}"], lambda held, s=source: self._quiet(held, s, me))  # type: ignore[misc]
            except Busy:
                continue
            begun = [j for j in jobs if j["source"] == source and j["job"] not in left]
            wanted = live | {
                p["object_ref"] for j in begun if j["state"] not in ENDED for p in self._parts(j).values()
            }
            for parts in (left[j["job"]] for j in jobs if j["source"] == source and j["job"] in left):
                self.objects.drop({p["object_ref"] for p in parts.values()} - wanted - {None})
                self.state.change([], lambda _, parts=parts: dict.fromkeys(parts))  # type: ignore[misc]
            for receipt in (r for r in over if r["source"] == source):
                refs = {p["object_ref"] for p in receipt["parts"]} - wanted - {None}
                said = {
                    "receipt": receipt["receipt_id"],
                    "at": moment.isoformat(),
                    "why": "expired",
                    "files": self.objects.drop(refs),
                }
                self.state.change([], lambda _, said=said: {f"gone/{said['receipt']}": said})  # type: ignore[misc]
                wrote.append(said)
            self.state.change([f"turn/{source}"], lambda _, s=source: {f"turn/{s}": None})  # type: ignore[misc]
        return wrote

    def _quiet(self, held: Mapping[str, Doc | None], source: str, me: str) -> dict[str, Doc | None]:
        turn = held[f"turn/{source}"]
        if turn and turn["job"] != me and turn["until"] > self.clock():
            raise Busy(f"{source} is being read")
        return {f"turn/{source}": {"job": me, "until": self.clock() + self.lease_s}}

    def _parts(self, job: Doc) -> dict[str, Doc]:
        return {
            name: said for name in self.state.names(f"part/{job['job']}/") if (said := self.state.read(name))
        }

    def _left_over(self, job: Doc) -> dict[str, Doc]:
        """The notes of a run that has no receipt and won't get one: it ended, or it has waited for longer than any
        source may say that it can go on. What was paid for is kept, since the next run would buy it again."""
        parts = self._parts(job) if job["state"] != "succeeded" else {}
        if not parts or any(p.get("bought") for p in parts.values()):
            return {}
        newest = max(datetime.fromisoformat(p["retrieved_at"]).timestamp() for p in parts.values())
        idle = job["until"] <= self.clock() and newest + LONGEST_RESUME_S <= self.clock()
        return parts if job["state"] in ENDED or idle else {}


def _over(receipt: Doc, now: datetime) -> bool:
    return receipt["expires_at"] is not None and datetime.fromisoformat(receipt["expires_at"]) <= now


def _line(job: Doc, now: float) -> dict[str, Doc | None]:
    """One line for each time a job changes. This is what a control plane reads."""
    said = {k: job[k] for k in ("version", "job", "run", "source", "partition", "plan_digest", "state", "reason",
                                "attempt", "follows")}  # fmt: skip
    said |= {
        "at": _stamp(now),
        "receipt": job.get("receipt"),
        "lease_until": _stamp(job["until"]) if job["until"] else None,
    }
    return {f"runs/{job['job']}/{job['attempt']:03}-{job['state']}": said}


def _said(ask: Ask | None) -> Doc | None:
    return None if ask is None else dict(vars(ask))


def _ask(said: Doc | None) -> Ask | None:
    return None if said is None else Ask(**said)


def _keyed(url: str, asked: Mapping[str, str]) -> str:
    from .parts import with_query

    return with_query(url, asked)
