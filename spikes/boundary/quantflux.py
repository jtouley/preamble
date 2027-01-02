# /// script
# requires-python = "==3.13.*"
# dependencies = [
#     "httpcore2==2.18.4", "protego==0.7.0", "pydantic==2.14.4", "pyyaml==6.0.5", "httpx==0.28.1",
#     "odcs-covenant @ git+https://github.com/jtouley/covenant@424cf77d2555ac6da8a5a827bbcece094566783b",
# ]
# ///
"""What becomes of QuantFlux's own settings: `SPIKE_PROJECTS=<clones> PYTHONPATH=. uv run --locked --script spikes/boundary/quantflux.py`.

Its covenant.yaml and its catalog are read as they are, and not changed. Every word in them is given a place. For those
that Preamble takes over, Covenant's own fetcher and Preamble's get the same answers from the same pretend publisher on
the same pretend clock, and the moments at which each of them asks are compared. Nothing is sent.
"""

import json
import os
import sys
import tempfile
import types
from collections.abc import Callable, Iterator
from contextlib import contextmanager, redirect_stderr
from datetime import UTC, datetime
from importlib.metadata import version
from io import StringIO
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import yaml

from spikes.factory import work
from spikes.factory.model import Refused, load, plan
from spikes.factory.state import Folder, Sqlite

RESULTS = Path(__file__).parents[1] / "results" / "quantflux.json"
PROJECT = Path(os.environ.get("SPIKE_PROJECTS", "..")) / "quantflux"
SHARED, MOVES, RENAMED, STAYS = "shared", "moves to Preamble", "renamed", "stays in Covenant"

# Every word of covenant.yaml, where it goes, and what Preamble calls it.
CONFIG = {
    "version": (SHARED, "each file has its own"), "name": (SHARED, "name"), "catalog": (SHARED, "catalog"), "lake_env": (SHARED, "lake_env"),
    "ingest.crawl.time_limit_s": (MOVES, "ingest.crawl.time_limit_s"),
    "ingest.crawl.retry_waits_s": (MOVES, "ingest.crawl.retry_waits_s"),
    "ingest.crawl.resume_within_s": (MOVES, "ingest.crawl.resume_within_s"),
    "ingest.row_drop_refuse_fraction": (STAYS, "it compares rows, and Preamble reads none"),
    "ingest.by_hand": (STAYS, "about files that a person loads into the lake"),
    "adapters": (RENAMED, "extensions, for what fetches. What reads rows stays"),
    "source_model": (STAYS, ""), "contracts": (STAYS, ""), "products": (STAYS, ""), "uncontracted_sources": (STAYS, ""),
    "layers": (STAYS, ""), "layer_exceptions": (STAYS, ""), "references": (STAYS, ""), "one_table_per_contract": (STAYS, ""),
    "required": (STAYS, ""), "build": (STAYS, ""), "remote": (STAYS, "where the lake is backed up"),
}  # fmt: skip

# Every word of a catalog entry. The file stays one file, which both read.
CATALOG = {
    "id": (SHARED, "the source's name"), "endpoint_template": (SHARED, "request.template"), "host": (SHARED, "hosts"),
    "max_bytes": (SHARED, "max_bytes"), "max_seconds": (SHARED, "max_seconds"),
    "requests_per_second": (SHARED, "requests_per_second"),
    "min_interval_seconds": (RENAMED, "requests_per_second, as one in so many seconds"),
    "terms": (SHARED, "may_store"), "user_agent_required": (SHARED, "always so: user_agent_env"),
    "rate_limit_scope": (RENAMED, "quota_group, since this one is a sentence"),
    "adapter": (RENAMED, "pages and request, for what fetches. Covenant's becomes the one that takes receipts"),
    "source": (STAYS, "how the files are read"), "judged": (STAYS, ""), "raw_to_model": (STAYS, ""),
    "title": (STAYS, ""), "source_url": (STAYS, ""), "license_url": (STAYS, ""), "access": (STAYS, ""),
    "refresh": (STAYS, "who runs it decides when"), "row_grain": (STAYS, ""), "caveats": (STAYS, ""), "meta": (STAYS, ""),
}  # fmt: skip


def words(said: dict[str, Any]) -> list[str]:
    """Every word of a covenant.yaml, one level down in `ingest`, where the two meet."""
    found = [k for k in said if k != "ingest"]
    for key, value in (said.get("ingest") or {}).items():
        found += [f"ingest.crawl.{k}" for k in value] if key == "crawl" else [f"ingest.{key}"]
    return found


class Clock:
    """A clock that only moves when somebody waits, or when an answer takes its time."""

    def __init__(self) -> None:
        self.now = self.began = 1_800_000_000.0

    def time(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += max(0.0, seconds)


class Publisher:
    """Answers by a list: (status, seconds to wait that it asks for). After its list it answers 200."""

    def __init__(self, clock: Clock, answers: list[tuple[int, int | None]], takes: float = 0) -> None:
        self.clock, self.answers, self.takes, self.asked = clock, list(answers), takes, []  # type: ignore[var-annotated]

    def __call__(self, url: str, pages: int) -> tuple[int, dict[str, str], bytes]:
        number = int(dict(parse_qsl(urlsplit(url).query)).get("page", 1))
        self.asked.append(round(self.clock.now - self.clock.began))
        status, wait = self.answers.pop(0) if self.answers else (200, None)
        self.clock.now += self.takes
        return (
            status,
            {} if wait is None else {"retry-after": str(wait)},
            json.dumps({"rows": [1] if number < pages else []}).encode(),
        )


PAGES = 400


def by_covenant(
    entry: dict[str, Any], crawl: dict[str, Any], clock: Clock, publisher: Publisher, lake: Path, pages: int
) -> str:
    """Covenant's checkpoint, fetcher and retries, put together as its `load` does."""
    import httpx
    from covenant.lake import fetch, ingest
    from covenant.lake.checkpoint import Crawl, TimeUp, fingerprint
    from covenant.lake.sources import Request, Source
    from covenant.lake.store import write_raw
    from covenant.project import Crawl as Config

    from spikes.handoff import bridge

    assert bridge  # it registers the adapter type that an entry names

    class Now(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> datetime:
            return datetime.fromtimestamp(clock.now, tz)

    known = {k: v for k, v in entry.items() if k in Source.model_fields and k not in ("source", "adapter")}
    source = Source(**known, adapter="preamble_receipt", source={"format": "json"})  # type: ignore[arg-type]
    fetch.time = types.SimpleNamespace(monotonic=clock.time, sleep=clock.sleep)  # type: ignore[assignment]
    fetch.datetime = Now  # type: ignore[misc]

    def answered(asked: httpx.Request) -> httpx.Response:
        status, headers, body = publisher(str(asked.url), pages)
        return httpx.Response(status, headers=headers, stream=httpx.ByteStream(body))

    started = clock.now
    with httpx.Client(transport=httpx.MockTransport(answered)) as client:

        def one() -> Any:
            saved = Crawl(lake, source.id, "{}", fingerprint(entry), keep=lambda got: write_raw(lake, got),
                          time_limit_s=crawl["time_limit_s"], resume_within_s=crawl["resume_within_s"],
                          clock=clock.time, now=lambda: datetime.fromtimestamp(clock.now, UTC), started=started)  # fmt: skip
            get = saved.wrap(lambda url: fetch.get(lake, source, url, client, Request()))
            for number in range(1, pages + 1):
                get(f"https://{source.host}/list?page={number}")
            saved.complete()

        try:
            with redirect_stderr(StringIO()):
                ingest.with_retries(Config(**crawl), one, clock.sleep)
        except TimeUp:
            return "waits"
        except fetch.FetchRefused as exc:
            return "waits" if exc.retry else "failed"
    return "done"


def by_preamble(root: Path, name: str, clock: Clock, publisher: Publisher, disk: Path, pages: int) -> str:
    @contextmanager
    def answer(_: Any, url: str, *__: Any) -> Iterator[tuple[int, dict[str, str], Iterator[bytes]]]:
        status, headers, body = publisher(url, pages)
        yield status, headers, iter([body])

    work.answer = answer
    disk.mkdir(exist_ok=True)
    made = plan(root, load(root), name, {})
    runner = work.Runner(
        Sqlite(disk / "state.db"), Folder(disk / "objects"), disk, clock=clock.time, sleep=clock.sleep
    )
    try:
        runner.run(made, "one")
    except work.Stopped as exc:
        return "waits" if exc.state == "waiting" else exc.state
    return "done"


def moved(folder: Path, config: dict[str, Any], entry: dict[str, Any]) -> Path:
    """The preamble.yaml that follows from QuantFlux's two files. The catalog entry is copied as it is."""
    root = folder / "moved"
    (root / "catalog").mkdir(parents=True, exist_ok=True)
    (root / "catalog" / f"{entry['id']}.yaml").write_text(yaml.safe_dump(entry, sort_keys=False))
    said = {
        "version": 1, "name": config["name"], "catalog": "catalog", "lake_env": config["lake_env"],
        "ingest": {"crawl": config["ingest"]["crawl"]},
        "defaults": {"user_agent_env": "RIVERS_CONTACT", "robots": "ignore"},
        "sources": {entry["id"]: {
            "format": "json",
            "request": {"type": "template", "url": f"https://{entry['host']}/list"},
            "pages": {"type": "number", "parameter": "page", "items": "rows"},
        }},
    }  # fmt: skip
    (root / "preamble.yaml").write_text(yaml.safe_dump(said, sort_keys=False))
    return root


def differs(config: dict[str, Any], ours: dict[str, Any]) -> list[str]:
    """Settings that stand in both files while a project moves, and don't say the same."""
    both = [k for k, (where, _) in CONFIG.items() if where in (SHARED, MOVES) and k != "version"]

    def at(said: Any, key: str) -> Any:
        for word in key.split("."):
            said = said.get(word) if isinstance(said, dict) else None
        return said

    return [f"{k}: covenant.yaml says {at(config, k)}, and preamble.yaml {at(ours, k)}" for k in both
            if at(config, k) is not None and at(ours, k) is not None and at(config, k) != at(ours, k)]  # fmt: skip


Check = Callable[[str, str, bool, str], None]
Both = Callable[..., tuple[Any, Any]]


def compared(folder: Path, config: dict[str, Any], entry: dict[str, Any]) -> Both:
    """Runs the same source against the same answers with Covenant's fetcher and with the engine, each on its own clock."""
    crawl = config["ingest"]["crawl"]

    def once(
        who: str, at: Path, root: Path, source: dict[str, Any], clock: Clock, publisher: Publisher, pages: int
    ) -> str:
        if who == "covenant":
            return by_covenant(source, crawl, clock, publisher, at / "lake", pages)
        return by_preamble(root, source["id"], clock, publisher, at / "disk", pages)

    def both(name: str, answers: list[tuple[int, int | None]], *, pages: int = 3, takes: float = 0,
             source: dict[str, Any] = entry, again: float | None = None) -> tuple[Any, Any]:  # fmt: skip
        said = []
        for who in ("covenant", "preamble"):
            clock = Clock()
            publisher = Publisher(clock, answers, takes)
            at = folder / f"{name}-{who}"
            at.mkdir()
            given = (who, at, moved(at, config, source), source, clock, publisher, pages)
            ends = [once(*given)]
            if again is not None:
                clock.now += again
                ends.append(once(*given))
            said.append((ends, publisher.asked))
        return said[0], said[1]

    return both


def timing(check: Check, both: Both) -> None:
    cut = [(200, None), (200, None), *[(503, None)] * 3]
    cases: list[tuple[str, str, list[tuple[int, int | None]], dict[str, Any]]] = [
        ("retry_waits", "An answer 503 twice: the same waits of 300 and 900 s?", [(503, None)] * 2, {}),
        ("retry_spent", "Three times: both give up for now?", [(503, None)] * 3, {}),
        ("retry_whole_run", "A failure on each of two pages: are the waits counted over the whole run?",
         [(503, None), (200, None), (503, None), (200, None), (503, None)], {}),
        ("busy", "429, and 30 s asked for?", [(429, 30)], {}),
        ("busy_often", "429 five times, then an answer?", [(429, None)] * 5, {}),
        ("asked_longer", "429, and 600 s asked for, so that the wait of 300 is passed over?", [(429, 600)], {}),
        ("asked_too_long", "429, and an hour asked for?", [(429, 3600)], {}),
        ("refused", "404?", [(404, None)], {}),
        ("time_limit", "400 pages of 50 s each: both stop at 18,000 s?", [], {"pages": PAGES, "takes": 50}),
        ("resume_in_time", "Cut off at page 3, and run again within the hour: both go on from there?", cut, {"again": 2399}),
        ("resume_too_late", "And after it: both start again?", cut, {"again": 2402}),
    ]  # fmt: skip
    for name, question, answers, more in cases:
        theirs, ours = both(name, answers, **more)
        near = len(theirs[1]) == len(ours[1]) and all(
            abs(a - b) <= 1 for a, b in zip(theirs[1], ours[1], strict=True)
        )
        same = near and theirs[0] == ours[0]
        shown = [f"{at[:6]}{'…' if len(at) > 6 else ''} ({len(at)}), {ends}" for ends, at in (theirs, ours)]
        check(
            name,
            question,
            same,
            f"both asked at {shown[0]}" if same else f"Covenant asked at {shown[0]}; Preamble at {shown[1]}",
        )


def paces(check: Check, both: Both, entries: dict[str, Any]) -> None:
    slow = {name: one for name, one in entries.items() if one.get("min_interval_seconds")}
    paced = [
        both(f"pace-{name}", [], source={k: v for k, v in one.items() if k != "terms"})
        for name, one in slow.items()
    ]
    check("paced_entries", "Entries with `min_interval_seconds`: does each ask as slowly as before?", bool(paced) and all(t == o for t, o in paced),
          f"{len(paced)} entries: " + "; ".join(f"{t[1]} and {o[1]}" for t, o in paced[:1]))  # fmt: skip


def unequal(root: Path, name: str, one: dict[str, Any]) -> str | None:
    """What one catalog entry means in Covenant and here, if that isn't the same."""
    from covenant.lake.sources import Source

    known = {k: v for k, v in one.items() if k in Source.model_fields and k not in ("source", "adapter")}
    theirs: Any = Source(**known, adapter="preamble_receipt", source={"format": "json"})
    barred = theirs.terms is not None and not theirs.terms.may_store
    try:
        ours = plan(root, load(root), name, {}).settings
    except Refused as exc:
        return None if barred else f"{name}: {exc}"
    pace = min(theirs.requests_per_second, 1 / (theirs.min_interval_seconds or 0.001))
    here = (
        ours.max_bytes,
        ours.max_seconds,
        round(ours.requests_per_second or 0, 6),
        sorted(ours.hosts or ()),
    )
    there = (theirs.max_bytes, theirs.max_seconds, round(pace, 6), [theirs.host])
    return None if here == there else f"{name}: {there} became {here}"


def main() -> int:
    checks: list[dict[str, str]] = []

    def check(name: str, question: str, ok: bool, why: str) -> None:
        checks.append({"name": name, "question": question, "verdict": "pass" if ok else "fail", "why": why})
        print(f"{name:20} {checks[-1]['verdict']:5} {why}"[:330], flush=True)

    os.environ["RIVERS_CONTACT"] = "rivers admin@example.com"
    config = yaml.safe_load((PROJECT / "covenant.yaml").read_text())
    entries = {p.stem: yaml.safe_load(p.read_text()) for p in sorted((PROJECT / "catalog").glob("*.yaml"))}
    used = {"covenant.yaml": words(config), "catalog": sorted({k for e in entries.values() for k in e})}
    places = {"covenant.yaml": CONFIG, "catalog": CATALOG}
    lost = [w for file, found in used.items() for w in found if w not in places[file]]
    check("every_word", "Has every word of covenant.yaml and the catalog a place?", not lost,
          f"{len(used['covenant.yaml'])} words and {len(used['catalog'])}; without one: {lost}")  # fmt: skip
    entry = entries["sec-companyfacts"]
    from spikes.handoff import bridge  # registers the adapter type that the sources name

    assert bridge
    with tempfile.TemporaryDirectory() as held:
        folder = Path(held)
        both = compared(folder, config, entry)
        timing(check, both)
        paces(check, both, entries)
        wrong = [
            said
            for name, one in entries.items()
            if (said := unequal(moved(folder / "entries", config, one), name, one))
        ]
        check("every_entry", "Has each catalog entry the same limits in both, also where it says nothing?", not wrong, f"{len(entries)} entries; {wrong or 'all the same, and the barred ones refused by both'}")  # fmt: skip

        ours_file = yaml.safe_load((moved(folder / "drift", config, entry) / "preamble.yaml").read_text())
        same = differs(config, ours_file)
        ours_file["ingest"]["crawl"]["retry_waits_s"] = [300, 600]
        check("drift_caught", "One duplicate is changed in one file. Is it caught?", not same and len(differs(config, ours_file)) == 1,
              f"before: {len(same)}; after: {differs(config, ours_file)}")  # fmt: skip

    table = [{"word": w, "where": place[0], "here": place[1], "file": file}
             for file, all_ in places.items() for w, place in all_.items() if w in used[file]]  # fmt: skip
    packages = {name: version(name) for name in ("odcs-covenant", "httpx")}
    RESULTS.write_text(json.dumps({"packages": packages, "checks": checks, "words": table}, indent=1) + "\n")
    print(f"{sum(c['verdict'] == 'pass' for c in checks)} of {len(checks)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
