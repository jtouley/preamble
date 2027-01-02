# /// script
# requires-python = "==3.13.*"
# dependencies = ["httpcore2==2.18.4", "protego==0.7.0", "pydantic==2.14.4", "pyyaml==6.0.5"]
# ///
"""The acceptance suite: `PYTHONPATH=. uv run --locked --script spikes/factory/run.py`. Under a minute, and offline.

A sixth project by configuration alone, a new capability through one registered part, the rules that no part gets round,
and one source all the way from its catalog entry to its receipt. `--check` compares with the results that are committed
and writes nothing, which is how CI runs it on a machine that isn't the one they came from.
"""

import importlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from collections.abc import Callable
from importlib.metadata import version
from pathlib import Path
from typing import Any

from spikes.common.replay import Replay

HERE = Path(__file__).parent
PROJECTS = HERE / "projects"
RESULTS = HERE.parent / "results" / "acceptance.json"
KEY = "made-up/key+00000000"
MIXED = "Bearer AbCd/efGh+IjKl=1234"  # its letters count, and so they may not be folded
ENGINE = [
    HERE / f"{name}.py"
    for name in ("model", "parts", "state", "hub", "secret", "work", "lists", "unpack", "cli")
]


class Suite:
    def __init__(self, work: Path) -> None:
        self.work, self.checks, self.said = work, [], {}  # type: ignore[var-annotated]
        self.group = ""
        self.replay = Replay(work)
        for name in ("rivers", "rivers-history", "edges", "trials"):
            self.replay.add(PROJECTS / name / "fixtures")
        self.replay.start(work)
        from spikes.common import offline

        assert offline
        os.environ |= {
            "RIVERS_CONTACT": "rivers admin@example.com",
            "EDGE_KEY": f"Bearer {KEY}",
            "RIVERS_KEY": "Bearer made-up-key-0000",
        }

    def check(self, name: str, question: str, ok: bool, why: str) -> None:
        said = {
            "name": name,
            "group": self.group,
            "question": question,
            "verdict": "pass" if ok else "fail",
            "why": why,
        }
        self.checks.append(said)
        print(f"{name:24} {said['verdict']:5} {why}", flush=True)

    def runner(self, disk: str, **more: Any) -> Any:
        from spikes.factory.state import Folder, Sqlite
        from spikes.factory.work import Runner

        home = self.work / disk
        home.mkdir(exist_ok=True)
        return Runner(Sqlite(home / "state.db"), Folder(home / "objects"), home, **more)

    def plan(
        self, project: str, source: str, change: Callable[[dict[str, Any]], None] | None = None, **given: str
    ) -> Any:
        """A plan of a project as it stands, or with one change made to its file."""
        import yaml

        from spikes.factory.model import load, plan

        root = PROJECTS / project
        if change:
            said = yaml.safe_load((root / "preamble.yaml").read_text())
            change(said)
            copy = Path(tempfile.mkdtemp(dir=self.work))
            if (root / "catalog").is_dir():
                shutil.copytree(root / "catalog", copy / "catalog")
            (copy / "preamble.yaml").write_text(yaml.safe_dump(said))
            root = copy
        return plan(root, load(root), source, given)

    def told(self, call: Callable[[], Any]) -> tuple[str, str]:
        """(the kind of refusal, its words), or what was accepted."""
        from spikes.factory.model import Refused
        from spikes.factory.work import Stopped

        try:
            call()
        except Stopped as exc:
            return exc.reason, str(exc)
        except Refused as exc:
            return "configuration", str(exc)
        return "accepted", ""

    def holds(self, disk: str, *wanted: bytes) -> list[str]:
        """Files of a machine in which any of these bytes stand."""
        found = [
            p
            for p in (self.work / disk).rglob("*")
            if p.is_file() and any(w in p.read_bytes() for w in wanted)
        ]
        return [str(p.relative_to(self.work / disk)) for p in found]


class AnswerLost:
    """A store whose every change went through, and whose answer got lost. So each is decided once more."""

    def __init__(self, state: Any) -> None:
        self.state = state

    def __getattr__(self, name: str) -> Any:
        return getattr(self.state, name)

    def change(self, keys: list[str], decide: Any, **more: Any) -> Any:
        self.state.change(keys, decide, **more)
        return self.state.change(keys, decide, **more)


def lost_answers(s: Suite) -> None:
    s.group = "jobs"
    runner = s.runner("lost")
    runner.state = AnswerLost(runner.state)
    before = len(s.replay.log)
    receipts = [
        runner.run(s.plan("trials", source, **given), "one")
        for source, given in (("long", {}), ("priced", {"item": "a"}))
    ]
    jobs = [runner.state.read(name) for name in runner.state.names("job/")]
    charges = [(c["state"], c["price"]) for c in runner.state.read("spend/priced")["asked"].values()]
    seen = (
        len(s.replay.asked(before)),
        [len(r["parts"]) for r in receipts],
        [(j["attempt"], j["fence"]) for j in jobs],
        charges,
    )
    s.check("answer_lost", "Every change goes through, and its answer is lost. Is each job still done once, and paid once?",
            seen == (6, [5, 1], [(1, 1), (1, 1)], [("charged", 5)]), f"{seen[0]} requests for 6 files, and {len(charges)} charge of 5")  # fmt: skip


def sixth(s: Suite) -> None:
    """Rivers: a list in pages and a file of a month. It's in no line of the engine."""
    s.group = "sixth project"
    import spikes.factory.parts as parts

    named = [p.name for p in ENGINE if re.search("rivers|gauge|readings", p.read_text(), re.IGNORECASE)]
    own = [p for p in (PROJECTS / "rivers").rglob("*.py")]
    lines = sum(len([x for x in p.read_text().splitlines() if x.strip()]) for p in (PROJECTS / "rivers").glob("**/*.yaml") if "fixtures" not in p.parts)  # fmt: skip
    before, runner = len(s.replay.log), s.runner("rivers")
    gauges, readings = (
        s.plan("rivers", "gauges", as_of="2027-01-02"),
        s.plan("rivers", "readings", month="2026-12"),
    )
    receipts = {p.source: runner.run(p, "january") for p in (gauges, readings)}
    asked = s.replay.asked(before)
    sent = [s.replay.answer(a)[2] for a in asked]
    kept = [runner.objects.path(p["object_ref"]).read_bytes() for r in receipts.values() for p in r["parts"]]
    s.check("sixth_by_config", "Is an unrelated sixth project read by configuration and fixtures alone?",
            not own and not named and all(a.known for a in asked) and kept == sent and len(kept) == 4,
            f"{lines} lines of YAML, {len(own)} of Python, and its name is in no file of the engine; 3 pages and 1 file, each as sent")  # fmt: skip
    s.check("sixth_built_in", "With only the parts that come with Preamble?",
            not [r for r in parts.PARTS.values() if r.by != "spikes.factory.parts"], f"{len(parts.PARTS)} parts, all built in")  # fmt: skip
    s.said["trace"] = {
        "values": {k: v for k, v in readings.explain().items() if k in ("hosts", "max_bytes", "requests_per_second", "retry_waits_s", "robots")},
        "requests": [f"{a.method} {a.url}" for a in s.replay.log[before:]],
        "checkpoint": {k: v for k, v in runner.state.read(f"part/{receipts['gauges']['job']}/00002").items() if k in ("number", "url", "sha256", "next", "place")},
        "receipt": {k: v for k, v in receipts["gauges"].items() if k != "parts"},
    }  # fmt: skip
    s.said["plans"] = {p.source: {"digest": p.digest, "parts": {k: v["type"] for k, v in p.parts.items()}} for p in (gauges, readings)}  # fmt: skip


def extension(s: Suite) -> None:
    s.group = "extension"
    reason, words = s.told(lambda: s.plan("rivers-history", "history"))
    s.check(
        "extension_missing",
        "Is a project refused when a part that it counts on isn't installed?",
        reason == "configuration",
        words,
    )
    importlib.import_module("spikes.factory.projects.rivers-history.export_job")
    reason, words = s.told(
        lambda: s.plan("rivers-history", "history", lambda p: p["extensions"].update({"pages.export_job": 2}))
    )
    s.check("extension_version", "And when it has another version?", reason == "configuration", words)
    made, before, runner = s.plan("rivers-history", "history"), len(s.replay.log), s.runner("history")
    receipt = runner.run(made, "once")
    steps = [f"{a.method} {a.url.rpartition('/')[2]}" for a in s.replay.asked(before)]
    code = len(
        [x for x in (PROJECTS / "rivers-history" / "export_job.py").read_text().splitlines() if x.strip()]
    )
    s.check("extension_new_kind", "Does one registered part add a kind of source that the words can't say?",
            steps == ["POST exports", "GET e9", "GET e9", "GET e9", "GET e9.csv"] and len(receipt["parts"]) == 1,
            f"{code} lines: a file made on request, asked for, waited for and fetched; {len(steps)} requests, and 1 file kept")  # fmt: skip
    s.said["plans"]["history"] = {
        "digest": made.digest,
        "parts": {k: v["type"] for k, v in made.parts.items()},
    }
    from spikes.factory.parts import part

    try:
        part("pages", "export_job")(type("Twin", (), {}))
        words = "accepted"
    except ValueError as exc:
        words = str(exc)
    s.check("extension_twice", "Is an ID that two packages claim refused?", "already" in words, words)


def levels(s: Suite) -> None:
    s.group = "levels"
    before = len(s.replay.log)
    for name, question, change in (
        ("loosened_by_source", "A source asks for more than its profile allows. Is it refused, with both lines named?",
         lambda p: p["sources"]["gauges"].update(requests_per_second=50)),
        ("loosened_past_catalog", "And for more than its catalog entry allows?",
         lambda p: p["sources"]["readings"].update(max_bytes=30_000_000)),
        ("host_added", "And for a host that the profile leaves out?",
         lambda p: p["sources"]["gauges"].update(hosts=["levels.example", "evil.example"])),
    ):  # fmt: skip
        source, given = (
            ("readings", {"month": "2026-12"}) if "catalog" in name else ("gauges", {"as_of": "2027-01-02"})
        )
        reason, words = s.told(lambda c=change, src=source, g=given: s.plan("rivers", src, c, **g))  # type: ignore[misc]
        s.check(name, question, reason == "configuration" and "looser than" in words, words)
    wide = s.plan("rivers", "gauges", as_of="2027-01-02").explain()["requests_per_second"]
    s.check("catalog_wider", "The publisher allows 10 a second and the profile 5. Is it 5, without a complaint?",
            wide["value"] == 5, f"{wide['value']}, from {wide['from']}")  # fmt: skip
    reason, words = s.told(lambda: s.plan("rivers", "readings", month="../../etc"))
    s.check(
        "slot_only",
        "Can a run fill a slot with something else than its pattern allows?",
        reason == "configuration",
        words,
    )
    reason, words = s.told(lambda: s.plan("rivers", "readings", month="2026-12", max_bytes="1"))
    s.check("no_other_slot", "Or set something that isn't a slot?", reason == "configuration", words)
    held = {k: os.environ.pop(k) for k in ("EDGE_KEY", "RIVERS_CONTACT")}
    dry = subprocess.run([sys.executable, "-m", "spikes.factory.cli", "plan", "own-links", "--project", str(PROJECTS / "edges")],  # noqa: S603
                         capture_output=True, text=True, check=False)  # fmt: skip
    os.environ |= held
    s.check("dry_run", "Does a dry run name each secret and the line behind each value, with no secret set?",
            dry.returncode == 0 and '"EDGE_KEY"' in dry.stdout and KEY not in dry.stdout and '"from": "defaults' in dry.stdout,
            f"{len(json.loads(dry.stdout)['values'])} values, each with its line; EDGE_KEY only as a name")  # fmt: skip
    s.check("levels_ask_nobody", "Was anything asked for during all of this?", len(s.replay.log) == before, f"{len(s.replay.log) - before} requests")  # fmt: skip


def illegal(s: Suite) -> None:
    """Pairs that can't work. Each is tried, and the table in the spec is made from these."""
    s.group = "illegal"
    before, rows = len(s.replay.log), []

    def source(**new: Any) -> Callable[[dict[str, Any]], None]:
        return lambda p: p["sources"]["gauges"].update(new)

    cases: list[tuple[str, Callable[[dict[str, Any]], None]]] = [
        ("Pages that are read from JSON, and `format: bytes`", source(format="bytes")),
        ("A checksum for one file, and a source in pages", source(completion={"type": "sha256", "is": "0" * 64})),
        ("`incremental` by a field, and `format: bytes`",
         source(format="bytes", pages={"type": "single"}, completion={"type": "ended"}, incremental={"type": "newest", "parameter": "a", "field": "b", "start": "c"})),
        ("Terms that allow no copy, and `keep: bytes`", source(may_store=False)),
        ("A price, and retries", source(paid={"price": 1, "per_month": 2})),
        ("Every copy to be deleted, and no `keep_days`", source(deletion="every_copy")),
        ("A price, and `keep: fingerprint`", source(paid={"price": 1, "per_month": 2}, retry_waits_s=[], keep="fingerprint")),
        ("A POST, and pages that change the address", source(request={"type": "template", "url": "https://levels.example/v2/gauges", "method": "POST"})),
        ("A file that a person picked, and pages", source(request={"type": "handle", "name": "x"})),
        ("A list that comes from a source which waits for this one", lambda p: p["sources"].update(
            readings={**p["sources"]["readings"], "format": "json", "completion": {"type": "ended"}, "discovery": {"type": "from_receipt", "source": "gauges", "take": {"month": "m"}}},
            gauges={**p["sources"]["gauges"], "discovery": {"type": "from_receipt", "source": "readings", "take": {"as_of": "d"}}})),
        ("`partition_by` something that isn't a parameter", source(partition_by=["day"])),
        ("A key typed where a variable's name belongs", source(secret_headers={"Authorization": "Bearer abcdefgh"})),
        ("A header named like a secret, among the ordinary ones", source(headers={"X-Api-Key": "abcdefgh"})),
        ("A key in the address", source(request={"type": "template", "url": "https://levels.example/v2/gauges?api_key=abcdefgh"})),
        ("An address outside `hosts`", source(request={"type": "template", "url": "https://evil.example/v2/gauges"})),
        ("A part that nobody registered", source(pages={"type": "os.system"})),
        ("A word that Preamble doesn't know", source(robot="obey")),
    ]  # fmt: skip
    for what, change in cases:
        reason, words = s.told(lambda c=change: s.plan("rivers", "gauges", c, as_of="2027-01-02"))  # type: ignore[misc]
        rows.append(
            {"what": what, "refused": reason == "configuration", "why": words.replace("preamble.yaml: ", "")}
        )
    s.said["illegal"] = rows
    good = [r for r in rows if r["refused"]]
    s.check("illegal_refused", "Is each pair that can't work refused before the first request?",
            len(good) == len(rows) and len(s.replay.log) == before,
            f"{len(good)} of {len(rows)}, {len(s.replay.log) - before} requests; accepted: {[r['what'] for r in rows if not r['refused']]}")  # fmt: skip


def rogues(s: Suite) -> None:
    s.group = "no way round"
    rogue = importlib.import_module("spikes.factory.projects.edges.rogue")
    from spikes.factory.work import Stopped

    def paged(kind: str) -> Callable[[dict[str, Any]], None]:
        return lambda p: p["sources"]["short"].update(pages={"type": kind}, completion={"type": "ended"})

    def connected() -> int:
        log = s.work / "connects"
        return log.read_text().count("\n") if log.exists() else 0

    for kind, question, wanted in (
        ("elsewhere", "A part proposes an address on another host. Is it sent?", "host_not_allowed"),
        ("plain_http", "And one without encryption?", "refused"),
        ("itself", "A part opens a connection by itself. Does it get one?", "part_broken"),
    ):
        before = len(s.replay.log), connected()
        try:
            s.runner("rogue").run(s.plan("edges", "short", paged(kind)), kind)
            reason = "accepted"
        except Stopped as exc:
            reason = exc.reason
        s.check(f"rogue_{kind}", question, reason == wanted and len(s.replay.log) == before[0] + 1 and connected() == before[1] + 1,
                f"no: {reason}; 1 request, which was the first page")  # fmt: skip

    def curious(p: dict[str, Any]) -> None:
        p["sources"]["own-links"].update(pages={"type": "curious", "seen": []})

    rogue.Curious.model_rebuild()
    shown: list[str] = []
    whole = rogue.Curious.after
    rogue.Curious.after = lambda self, page, first, place: (
        shown.append(f"{vars(page)} {vars(first)} {place}") or whole(self, page, first, place)
    )
    s.runner("rogue").run(s.plan("edges", "own-links", curious), "curious")
    s.check("rogue_curious", "Is there a key in anything that a part is given?", bool(shown) and KEY not in str(shown),
            "no. It could still read the environment, as any installed code can, so parts are reviewed like the rest")  # fmt: skip


def keys(s: Suite) -> None:
    s.group = "keys"
    from urllib.parse import quote

    forms = (KEY.encode(), KEY.replace("/", "\\/").encode(), quote(KEY, safe="").encode())
    for name in ("plain", "escaped", "encoded"):
        reason, _ = s.told(lambda n=name: s.runner("echo").run(s.plan("edges", f"echo-{n}"), "one"))  # type: ignore[misc]
        found = s.holds("echo", *forms)
        s.check(f"echo_{name}", f"A publisher repeats our key ({name}). Does it reach the store, a note or a message?",
                reason == "secret_echoed" and not found, f"no: {reason}, and it stands in {len(found)} files")  # fmt: skip
    receipt = s.runner("echo").run(s.plan("edges", "echo-stripped"), "one")
    part = receipt["parts"][0]
    kept = (s.work / "echo" / part["object_ref"]).read_bytes()
    s.check("echo_stripped", "Where a source says so, is a copy kept without the key, that says it isn't the original?",
            b"[removed]" in kept and b'"level": 151' in kept and part["sent_sha256"] not in (None, part["sha256"]) and not s.holds("echo", *forms),
            "kept with [removed]; the receipt has the checksum of what was sent and of what is kept")  # fmt: skip
    os.environ["EDGE_KEY"] = "Bearer abc"
    reason, words = s.told(lambda: s.runner("echo").run(s.plan("edges", "echo-plain"), "short"))
    os.environ["EDGE_KEY"] = f"Bearer {KEY}"
    s.check(
        "key_too_short",
        "Is a key refused that is too short to be found again in an answer?",
        reason == "configuration",
        words,
    )
    runner = s.runner("links")
    receipt = runner.run(s.plan("edges", "own-links"), "one")
    dump = "".join(sqlite3.connect(s.work / "links" / "state.db").iterdump())
    s.check("next_link_own", "A next link names the key's parameter. Is ours sent, once, and noted nowhere?",
            len(receipt["parts"]) == 2 and receipt["parts"][1]["url"] == "https://edge.example/linked?page=2" and KEY not in dump,
            f"noted as {receipt['parts'][1]['url']}")  # fmt: skip
    before = len(s.replay.log)
    receipt = runner.run(s.plan("edges", "signed"), "one")
    away = s.replay.log[-1]
    s.check("redirect_signed", "A redirect to another host has a parameter of the same name, as part of its signature. Is it left alone, and ours kept back?",
            len(s.replay.log) == before + 2 and "theirs-and-not-ours" in away.url and KEY not in str(away) and "theirs" not in json.dumps(receipt),
            f"followed as it was given; noted as {receipt['parts'][0]['served_from']}")  # fmt: skip


def every_form(s: Suite) -> None:
    s.group = "keys"
    from spikes.factory import secret

    wanted, plain = secret.sought([MIXED]), MIXED.split()[1]
    told = {
        "small hex": plain.replace("/", "%2f").replace("+", "%2b").replace("=", "%3d"),
        "escaped twice": plain.replace("/", "%252F").replace("+", "%252b"),
        "JSON numbers": plain.replace("+", "\\u002B").replace("/", "\\u002f"),
        "JSON in JSON": plain.replace("/", "\\\\/").replace("+", "\\\\u002b"),
        "HTML numbers": plain.replace("+", "&#43;").replace("/", "&#x2F;").replace("=", "&#061;"),
        "HTML names": plain.replace("+", "&plus;").replace("/", "&sol;").replace("=", "&equals;"),
    }
    page, missed = s.work / "form", []
    for name, written in told.items():
        page.write_bytes(b"x" * 1020 + written.encode() + b"y" * 1000)
        found = secret.stands_in(page, wanted, block=1024)  # it lies across two blocks
        secret.strip(page, wanted)
        if not found or page.read_bytes() != b"x" * 1020 + b"[removed]" + b"y" * 1000:
            missed.append(name)
    page.write_text(plain.lower() + plain[:-1])
    s.check("echo_every_form", "A key with capitals comes back in six other ways of writing. Is each found, and no other word taken for it?",
            not missed and not secret.stands_in(page, wanted), f"missed: {missed or 'none'}")  # fmt: skip


def packed_rules(s: Suite) -> None:
    s.group = "how far"
    before = len(s.replay.log)
    reason, words = s.told(lambda: s.runner("rules").run(s.plan("edges", "packed-rules"), "one"))
    s.check("rules_packed", "A robots.txt comes packed, although plain was asked for. Is the page asked for all the same?",
            reason == "robots_unreadable" and not s.replay.asked(before), words)  # fmt: skip


class Slow:
    """A store that takes `takes` seconds for a change, on a clock that runs only when somebody waits."""

    def __init__(self, state: Any, takes: float) -> None:
        self.state, self.takes, self.now = state, takes, 1_800_000_000.0
        self.turns_s, self.turns, self.taken = 30.0, 30, []  # type: ignore[var-annotated]

    def __getattr__(self, name: str) -> Any:
        return getattr(self.state, name)

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds
        for name in self.state.names("job/"):
            job = self.state.read(name)
            assert job["state"] != "running" or job["until"] > self.now, "a run that waits is taken for dead"

    def change(self, keys: list[str], decide: Any, **more: Any) -> Any:
        wrote = self.state.change(keys, decide, **more)
        self.now += 0 if more.get("soon") else self.takes
        return wrote


def turns(s: Suite) -> None:
    """What slow publishers and a slow store do to the turns, on a clock of our own."""
    s.group = "jobs"
    from spikes.factory.work import Runner

    def slow(disk: str, takes: float, rate: float, **more: Any) -> tuple[Slow, Callable[[], Any]]:
        home = s.runner(disk)
        state = Slow(home.state, takes)
        choices = {
            name: {"id": "1", "limits": {"requests_per_second": rate}} for name in ("long", "other", "priced")
        }
        return state, lambda: Runner(state, home.objects, s.work / disk, choices=choices, clock=state.clock, sleep=state.sleep, **more)  # type: ignore[arg-type]  # fmt: skip

    state, runner = slow("slow-publisher", 1, 1 / 12)
    ends = [s.told(lambda n=name: runner().run(s.plan("trials", n), "one"))[0] for name in ("long", "other")]  # type: ignore[misc]
    s.check("turns_slow_publisher", "One request in 12 seconds, and turns are taken ahead. Does the next run get its turn in time?",
            ends == ["accepted", "accepted"], " and ".join(ends))  # fmt: skip

    state, runner = slow("queue", 1, 5, lease_s=90)
    state.change(["quota/levels"], lambda _: {"quota/levels": {"next": state.now + 280, "by": "another"}})
    try:
        end = s.told(lambda: runner().run(s.plan("trials", "other"), "one"))[0]
    except AssertionError as exc:
        end = str(exc)
    s.check(
        "turns_lease",
        "A run waits 280 seconds for its turn, with a lease of 90. Does it stay alive?",
        end == "accepted",
        end,
    )

    state, runner = slow("slow-store", 9, 5)
    one, sent = runner(), []
    one.sent = lambda: sent.append((state.now, (state.state.read("quota/levels") or {})["next"]))
    end = s.told(lambda: one.run(s.plan("trials", "long"), "one"))[0]
    late = [round(at - until, 1) for at, until in sent if at > until]
    s.check("turns_slow_store", "The store takes 9 seconds for a change. Is anything sent after its turn has passed?",
            end == "accepted" and len(sent) == 5 and not late, f"{len(late)} of {len(sent)} requests were late")  # fmt: skip

    state, runner = slow("told-to-wait", 0, 5)
    one, two, sent = runner(), runner(), []
    one.sent = lambda: sent.append(state.now)

    def told() -> None:
        if len(sent) == 2:
            two._hold(s.plan("trials", "other"), "levels.example", 120)
            state.now += 1

    one.noted = told
    end = s.told(lambda: one.run(s.plan("trials", "long"), "one"))[0]
    s.check("turns_told_to_wait", "The publisher tells one machine to wait two minutes. Does another, that has turns already, wait too?",
            end == "accepted" and sent[2] - sent[1] >= 120, f"its next request came {sent[2] - sent[1]:.0f} s later")  # fmt: skip


def bought(s: Suite) -> None:
    s.group = "jobs"
    made, now = s.plan("trials", "priced", item="a"), [time.time()]

    class Killed(BaseException):
        pass

    def die() -> None:
        raise Killed

    def runner() -> Any:
        return s.runner("bought", clock=lambda: now[0])

    before, first = len(s.replay.log), runner()
    first.noted = die
    try:
        first.run(made, "one")
    except Killed:
        now[0] += 7200  # longer than the lease, and than a list may be continued
    receipt = runner().run(made, "one")
    again = runner().run(made, "another")
    spent = [c["price"] for c in first.state.read("spend/priced")["asked"].values()]
    s.check("bought_kept", "Killed with a paid answer saved and no receipt. Hours later, is it used, by this run and by another one?",
            len(s.replay.asked(before)) == 1 and spent == [5] and len({r["source_revision"] for r in (receipt, again)}) == 1,
            f"{len(s.replay.asked(before))} request, and {len(spent)} charge of 5")  # fmt: skip


def choice_bounds(s: Suite) -> None:
    s.group = "levels"
    from spikes.factory.cli import chosen, opened
    from spikes.factory.formats import Choices

    def can(limits: dict[str, Any]) -> bool:
        said = {"version": 1, "sources": {"long": {"id": "1", "limits": limits}}}
        try:
            Choices.model_validate(said)
        except ValueError:
            return False
        return True

    options = {"quota_group": "x", "retry_waits_s": [0, 0], "user_agent_env": "X", "time_limit_s": 1}
    let = [name for name, value in options.items() if can({name: value})]
    s.check("choice_no_option", "Can a control plane change anything but a limit?",
            not let and can({"max_requests": 2}), f"let through: {let or 'none'}")  # fmt: skip
    state, shared = opened("here", s.work / "shared-disk", s.work / "bucket")
    before = len(s.replay.log)
    from spikes.factory.work import Runner

    def private(**more: Any) -> str:
        made = s.plan(
            "trials", "long", None if more else lambda p: p["sources"]["long"].update(stays="machine")
        )
        return s.told(lambda: Runner(state, shared, s.work / "shared-disk", **more).run(made, "one"))[0]

    ends = [private(), private(choices={"long": {"id": "1", "limits": {"stays": "machine"}}})]
    s.check("stays_shared_folder", "May a source that stays on its machine go to a folder that machines share? By the project's word, and by a person's choice",
            ends == ["configuration", "configuration"] and len(s.replay.log) == before, " and ".join(ends))  # fmt: skip
    state.change([], lambda _: {"choices": {"version": 1, "sources": {"long": {"id": "1", "paused": True}}}})
    bad = s.work / "bad.json"
    bad.write_text("{")
    ends = []
    for days in (6, 8):
        state.change(
            [],
            lambda _, d=days: {"choices": {"version": 1, "sources": {}, "read_at": time.time() - d * 86_400}},
        )  # type: ignore[misc]
        ends.append(s.told(lambda: chosen(bad, state))[0])
    state.change([], lambda _: {"choices": {"version": 1, "sources": {"long": {"id": "1", "paused": True}}}})
    s.check("choices_grow_old", "The choices can't be read. Do the last good ones stand after six days, and not after eight?",
            ends == ["accepted", "choices_unreadable"], " and then ".join(ends))  # fmt: skip
    s.check("pause_outlives_argument", "Somebody paused a source, and the next start names no file of choices. Is it still paused?",
            chosen(None, state)["long"]["paused"] is True, "yes, until a file says otherwise")  # fmt: skip


def newest(s: Suite) -> None:
    s.group = "how far"
    from spikes.factory.parts import PARTS, Page

    made = PARTS["incremental", "newest"].made(parameter="since", items="rows", field="at", start="0")

    def after(rows: list[Any], mark: Any = None) -> Any:
        page = s.work / "rows.json"
        page.write_text(json.dumps({"rows": [{"at": at} for at in rows]}))
        return made.mark(Page("https://x.example", page, {}), mark)

    got = [after(["2027-01-01", None]), after([9, 10]), after(["9", "10"]), after([], 10), after([3], "12")]
    s.check("mark_in_order", "Is the newest still the newest where a row has no date, and among numbers?",
            got == ["2027-01-01", 10, "10", 10, "12"], ", ".join(map(str, got)))  # fmt: skip


def not_kept(s: Suite) -> None:
    s.group = "no copy"
    words, runner, during = b"words that nobody may keep", s.runner("fleeting"), []
    runner.sent = lambda: None
    runner.noted = lambda: during.extend(s.holds("fleeting", words))
    receipt = runner.run(s.plan("edges", "fleeting"), "one")
    part = receipt["parts"][0]
    after = s.holds("fleeting", words)
    s.check("fingerprint", "Where the terms allow no copy, what is left?",
            len(during) == 1 and during[0].startswith("staging/") and not after and part["object_ref"] is None and bool(part["sha256"]),
            f"while it's read, {len(during)} file in this run's own folder; afterwards {len(after)}, and a receipt with checksum and size")  # fmt: skip
    script = ("import os,sys;from spikes.factory.child import at;at('noted',1,False);from spikes.factory import cli;"
              f"sys.exit(cli.main(['run','fleeting','--project',{str(PROJECTS / 'edges')!r},'--disk',{str(s.work / 'fleeting')!r},'--run','two','--lease','0.1']))")  # fmt: skip
    subprocess.run([sys.executable, "-c", script], check=False, capture_output=True)  # noqa: S603
    dead = s.holds("fleeting", words)
    time.sleep(0.2)  # its lease was a tenth of a second
    s.runner("fleeting").run(s.plan("edges", "fleeting"), "three")
    s.check("fingerprint_killed", "And when the process is killed while it holds one?",
            len(dead) == 1 and not s.holds("fleeting", words), "1 file until the next run on that disk, which deletes it first")  # fmt: skip


def private_import(s: Suite) -> None:
    """A file that a person picked. Its name, its words and the names inside it are nobody's business."""
    s.group = "private import"
    from spikes.factory.unpack import unpacked

    picked = s.work / "Dear Anna - private.zip"
    with zipfile.ZipFile(picked, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("letters/to-anna.json", json.dumps({"text": "nobody else should read this"}))
    now = [1_800_000_000.0]
    runner = s.runner("import", handles={"export": picked}, clock=lambda: now[0])
    made = s.plan("edges", "import")
    receipt = runner.run(made, "one")
    path = runner.objects.path(receipt["parts"][0]["object_ref"])
    with unpacked(path, at_most=10**6, within=s.work / "import") as files:
        read = [json.loads(f.read_bytes())["text"] for f in files]
    left = s.holds("import", b"nobody else should read this")
    noted = [
        f for f in s.holds("import", b"Dear Anna", b"to-anna", b"nobody else") if not f.startswith("objects/")
    ]
    s.check("import_read", "Is a picked archive read, and nothing of it left unpacked?", read == ["nobody else should read this"] and not left,
            "1 file read from a folder that is gone afterwards")  # fmt: skip
    s.check(
        "import_redacted",
        "Do its name, the names inside or its words stand in the receipt or the state?",
        not noted,
        f"in {len(noted)} files",
    )

    class Shared:
        place = "store"

    from spikes.factory.work import Runner

    reason, words = s.told(
        lambda: Runner(runner.state, Shared(), s.work / "import", handles={"export": picked}).run(made, "two")
    )  # type: ignore[arg-type]
    s.check("import_stays", "Can it be sent to a shared store?", reason == "configuration", words)
    now[0] += 86_400
    wrote = runner.expire()
    reason, words = s.told(lambda: runner.run(made, "one"))
    s.check("import_expired", "When its day is over, is the file gone, its receipt still there, and a replay refused?",
            reason == "expired" and path is not None and not path.exists() and runner.state.read(f"receipt/{receipt['receipt_id']}") is not None and len(wrote) == 1,
            words)  # fmt: skip

    def archive_of(size: int, *, lie: int | None = None, name: str = "a") -> Path:
        target = s.work / "made.zip"
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as made_zip:
            made_zip.writestr(name, b"\0" * size)
        if lie is not None:
            whole, real = target.read_bytes(), zlib.crc32(b"\0" * size).to_bytes(4, "little")
            whole = whole.replace(size.to_bytes(4, "little"), lie.to_bytes(4, "little")).replace(
                real, zlib.crc32(b"\0" * lie).to_bytes(4, "little")
            )
            target.write_bytes(whole)
        return target

    for name, question, target, wanted in (
        ("zip_bomb", "An archive of 20 MB, where 1 MB is allowed?", lambda: archive_of(20_000_000), "archive_too_large"),
        ("zip_lies", "One that states 2 bytes, with a checksum to match, and holds 50,000?", lambda: archive_of(50_000, lie=2), "archive_lies"),
        ("zip_escapes", "One with a path that leads out of the folder?", lambda: archive_of(5, name="../../out"), "archive_unsafe_name"),
    ):  # fmt: skip

        def opened(target: Callable[[], Path] = target) -> None:
            with unpacked(target(), at_most=10**6, within=s.work / "import"):
                pass

        reason, _ = s.told(opened)
        s.check(name, question, reason == wanted, f"refused: {reason}")
    with zipfile.ZipFile(archive_of(50_000, lie=2)) as lying:
        short = len(lying.read("a"))
    s.check(
        "zip_lies_python",
        "What does Python's own reader make of that lie?",
        short == 2,
        f"{short} bytes, and no error",
    )


def places(s: Suite) -> None:
    s.group = "how far"
    runner = s.runner("changes")

    def day(number: int) -> Any:
        return s.plan("edges", "changes", as_of=f"2027-01-0{number}")

    def mark() -> Any:
        (name,) = runner.state.names("mark/changes/")
        return runner.state.read(name)["mark"]

    first = runner.run(day(1), "daily")
    after_one = mark()
    reason, words = s.told(lambda: runner.run(day(2), "daily"))
    after_two = mark()
    third = runner.run(day(3), "daily")
    s.check("mark_waits", "A read that isn't whole: does the mark stay, so that the next read asks for the same again?",
            (after_one, reason, after_two, mark()) == ("2026-12-09", "incomplete", "2026-12-09", "2026-12-11"),
            f"{after_one}, then {words!r} and still {after_two}, then {mark()}")  # fmt: skip
    s.check("range_in_receipt", "Does each receipt say which stretch it covers?",
            [r["range"] for r in (first, third)] == [{"since": None, "until": "2026-12-09"}, {"since": "2026-12-09", "until": "2026-12-11"}],
            f"{third['range']}")  # fmt: skip
    reason, words = s.told(lambda: runner.run(s.plan("edges", "short"), "one"))
    s.check("counted_short", "The publisher counts more rows than came. Is there a receipt?",
            reason == "incomplete" and not [n for n in runner.state.names("receipt/") if runner.state.read(n)["source"] == "short"], words)  # fmt: skip
    pages = [
        runner.objects.path(runner.state.read(n)["object_ref"])
        for n in runner.state.names("part/")
        if runner.state.read(n)["url"].split("?")[0].endswith("/short")
    ]
    runner.expire()
    s.check("failed_cleared", "A run ended without a receipt. Do the pages that it had saved go as well?",
            bool(pages) and not [p for p in pages if p and p.exists()], f"{len(pages)} saved, 0 left after `expire`")  # fmt: skip

    from spikes.factory.lists import targets
    from spikes.factory.model import load, plan

    root = PROJECTS / "edges"
    project = load(root)
    listed = runner.run(plan(root, project, "stations"), "weekly")
    given = targets(project, "station", listed["receipt_id"], runner.state, runner.objects)
    got = [runner.run(plan(root, project, "station", one), "weekly")["partition"] for one in given]
    s.check("list_from_receipt", "Does one source's receipt give the next its parameters, one job for each?",
            got == [{"id": "s1"}, {"id": "s2"}], f"{len(got)} jobs, each with its own receipt")  # fmt: skip


def main(check: bool) -> int:
    with tempfile.TemporaryDirectory() as held:
        suite = Suite(Path(held))
        for part in (
            sixth,
            extension,
            levels,
            illegal,
            rogues,
            keys,
            not_kept,
            private_import,
            places,
            lost_answers,
            every_form,
            packed_rules,
            turns,
            bought,
            choice_bounds,
            newest,
        ):
            part(suite)
        unknown = [a.url for a in suite.replay.log if not a.known]
    packages = {name: version(name) for name in ("httpcore2", "protego", "pydantic", "pyyaml")}
    found = {"packages": packages, "checks": suite.checks, **suite.said}
    print(
        f"{sum(c['verdict'] == 'pass' for c in suite.checks)} of {len(suite.checks)}; addresses without a fixture: {unknown}"
    )
    if check:
        committed = json.loads(RESULTS.read_text())
        here, there = ({c["name"]: c["verdict"] for c in f["checks"]} for f in (found, committed))
        same = here == there and found["plans"] == committed["plans"]
        print(
            f"on {os.environ.get('GITHUB_RUN_ID') and 'a GitHub runner' or 'this machine'}: the same verdicts and plan digests as committed: {same}"
        )
        return 0 if same else 1
    RESULTS.write_text(json.dumps(found, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main("--check" in sys.argv))
