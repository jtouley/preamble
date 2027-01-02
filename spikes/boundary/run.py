# /// script
# requires-python = "==3.13.*"
# dependencies = [
#     "httpcore2==2.18.4", "protego==0.7.0", "pydantic==2.14.4", "pyyaml==6.0.5", "jsonschema==4.26.0",
#     "odcs-covenant @ git+https://github.com/jtouley/covenant@424cf77d2555ac6da8a5a827bbcece094566783b",
# ]
# ///
"""One company, four quarters, and everything that can come between a file and a table:
`PYTHONPATH=. uv run --locked --script spikes/boundary/run.py`. Offline, under a minute.

Preamble (spikes/factory) fetches from recorded answers, the bridge (handover.py) hands over, and the consumer is the
real Covenant at the commit named above. What is claimed of each is read from its own files: the publisher's log,
Preamble's state, the bridge's state, and Covenant's manifests.
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from importlib.metadata import version
from pathlib import Path
from typing import Any

from spikes.common.replay import Replay

HERE = Path(__file__).parent
RESULTS = HERE.parent / "results" / "boundary.json"
CIK = "0000320193"
MIB = 2**20


class Kept:
    """Preamble's receipts, as the bridge sees them: four questions, and no way to change anything."""

    def __init__(self, state: Any, objects: Any) -> None:
        self.state, self.objects = state, objects

    def get(self, receipt: str) -> Any:
        return self.state.read(f"receipt/{receipt}")

    def all(self) -> list[str]:
        return [name.removeprefix("receipt/") for name in self.state.names("receipt/")]

    def gone(self, receipt: str) -> bool:
        return self.state.read(f"gone/{receipt}") is not None

    def path(self, ref: str) -> Any:
        return self.objects.path(ref)


class World:
    """One project on one machine: its files, Preamble's state, the bridge's state and Covenant's lake."""

    def __init__(self, folder: Path, replay: Replay) -> None:
        from spikes.factory.state import Folder, Sqlite

        self.root, self.replay, self.now = folder / "p", replay, datetime.now(UTC).timestamp()
        shutil.copytree(HERE / "project", self.root)
        self.disk = folder / "disk"
        self.disk.mkdir()
        self.state, self.objects = Sqlite(self.disk / "preamble.db"), Folder(self.disk / "objects")
        self.notes = Sqlite(self.disk / "bridge.db")
        self.steps: list[dict[str, Any]] = []
        self.names: dict[
            str, list[str]
        ] = {}  # the worked example: what each thing is called, before and after

    def clock(self) -> datetime:
        return datetime.fromtimestamp(self.now, UTC)

    def plan(self, source: str = "company-facts", **given: str) -> Any:
        from spikes.factory.model import load, plan

        return plan(self.root, load(self.root), source, given)

    def fetch(self, plan: Any, run: str, **more: Any) -> Any:
        from spikes.factory.work import Runner

        return Runner(self.state, self.objects, self.disk, clock=lambda: self.now).run(plan, run, **more)

    def bridge(self, **changed: Any) -> Any:
        """Opened anew each time, as a job would, with the contract and the binding as they stand now."""
        import yaml

        from spikes.boundary.covenant_side import Covenant
        from spikes.boundary.handover import Bridge

        binding = {**yaml.safe_load((self.root / "handoff.yaml").read_text())["bindings"][0], **changed}
        return Bridge(binding, Covenant(self.root, binding), Kept(self.state, self.objects), self.notes, self.disk / "handed", self.clock)  # fmt: skip

    def edit(self, relative: str, old: str, new: str) -> None:
        text = (self.root / relative).read_text()
        assert old in text, f"{relative} does not hold {old!r}"
        (self.root / relative).write_text(text.replace(old, new))

    def manifests(self) -> int:
        return len(list((self.root / "lake").glob("manifests/company-facts/*")))

    def step(self, what: str, asked: int, **said: Any) -> None:
        row = {"step": what, "requests": len(self.replay.asked(asked)), **said}
        row["loads"], row["gaps"] = (
            self.manifests(),
            [g["load_key"].partition(".")[2] for g in self.bridge().gaps()],
        )
        self.steps.append(row)


Check = Callable[[str, str, bool, str], None]


def told(call: Callable[[], Any]) -> str:
    try:
        said = call()
    except Exception as exc:  # noqa: BLE001 - its reason is the answer
        return str(getattr(exc, "reason", None) or f"{type(exc).__name__}: {exc}")
    return "accepted" if said is None or not isinstance(said, dict) else str(said.get("outcome", "accepted"))


def agreed(w: World, check: Check) -> None:
    """Before a request: what would fail later is refused now."""
    before, plan = len(w.replay.log), w.plan(cik="320193", as_of="2026-09-30")
    said = json.loads(json.dumps({**plan.model_dump(mode="json"), "digest": plan.digest}, default=sorted))
    agreement = w.bridge().agree(said)
    check("agreed_before", "Is the binding checked against plan and contract before the first request?",
          agreement["load_key"] == f"{CIK}.2026-09-30" and len(w.replay.log) == before,
          f"load key {agreement['load_key']}, contract revision {agreement['contract_revision'][:8]}, {len(w.replay.log) - before} requests")  # fmt: skip
    once = w.plan("ratings", as_of="2026-12-31")
    fleeting = {**once.model_dump(mode="json"), "digest": once.digest}
    w.edit("catalog/company-facts.yaml", "judged: true", "judged: false")
    low = told(lambda: w.bridge().agree(said))
    w.edit("catalog/company-facts.yaml", "judged: false", "judged: true")
    answers = {
        "assurance_too_low": low,
        "partition_differs": told(lambda: w.bridge(partition_by=["as_of"]).agree(said)),
        "no_contract": told(lambda: w.bridge(contract_ref="nothing").agree(said)),
        "cannot_delete": told(lambda: w.bridge(outlives=None).agree(said)),
        "no_copy_may_be_kept": told(lambda: w.bridge(partition_by=["as_of"]).agree({**fleeting, "source": "company-facts"})),
        "must_be_deleted": told(lambda: w.bridge().agree({**said, "settings": {**said["settings"], "deletion": "every_copy"}})),
        "stays_on_this_machine": told(lambda: w.bridge().agree({**said, "settings": {**said["settings"], "stays": "machine"}})),
        "media_type": told(lambda: w.bridge(media_types=["text/csv"]).agree(said)),
    }  # fmt: skip
    wrong = {k: v for k, v in answers.items() if v != k and not (k == "no_contract" and "LookupError" in v)}
    check("refused_before", "Is a binding refused before the first request when the consumer can't keep its promise?",
          not wrong and len(w.replay.log) == before, f"{', '.join(answers)}; {wrong or 'each for its own reason'}")  # fmt: skip


def once(w: World, check: Check) -> Any:
    before, plan = len(w.replay.log), w.plan(cik="320193", as_of="2026-09-30")
    receipt = w.fetch(plan, "daily-1")
    first, again = (w.bridge().evaluate(receipt["receipt_id"]) for _ in range(2))
    w.step(
        "September is fetched, and its receipt delivered twice",
        before,
        outcome=first["outcome"],
        assurance=first["assurance"],
    )
    check("one_load", "1. Fetched once, delivered twice: one load?",
          w.manifests() == 1 and first == again and first["outcome"] == "accepted" and len(w.replay.asked(before)) == 1,
          f"{w.manifests()} load, {len(w.replay.asked(before))} request, one evaluation: {first['outcome']}, {first['assurance']}")  # fmt: skip
    return w.bridge().consumer.served()


def rejected(w: World, check: Check, served: dict[str, str]) -> tuple[Any, Any]:
    before = len(w.replay.log)
    revision = w.fetch(w.plan(cik="320193", as_of="2026-09-30"), "daily-2")
    no = w.bridge().evaluate(revision["receipt_id"])
    w.step("September comes again with a field renamed", before, outcome=no["outcome"], reason=no["reason"])
    after, before = w.bridge().consumer.served(), len(w.replay.log)
    plan = w.plan(cik="320193", as_of="2026-12-31")
    december = w.fetch(plan, "daily-2")
    second = w.bridge().evaluate(december["receipt_id"])
    w.step("December comes with the new name", before, outcome=second["outcome"], reason=second["reason"])
    before = len(w.replay.log)
    march = w.fetch(w.plan(cik="320193", as_of="2027-03-31"), "daily-3")
    good = w.bridge().evaluate(march["receipt_id"])
    w.step("March comes with both names", before, outcome=good["outcome"])
    gaps = {g["load_key"]: g for g in w.bridge().gaps()}
    september, missing = gaps.get(f"{CIK}.2026-09-30"), gaps.get(f"{CIK}.2026-12-31")
    check("rejected_keeps_served", "2. A load is rejected: is the version before it still served?",
          no["outcome"] == "rejected" and after == served and september is not None and september["still_served"] == served[f"{CIK}.2026-09-30"],
          f"{no['reason']}; September {'is' if after == served else 'ISN\'T'} served as it was, and {'is' if september else 'ISN\'T'} listed as behind")  # fmt: skip
    check("gap_stays", "2. And does its period stay a gap after the next one went well?",
          good["outcome"] == "accepted" and missing is not None and missing["why"] == "missing_field" and len(gaps) == 2,
          f"December: {missing and missing['why']}, can be replayed until {missing and missing['until'][:10]}")  # fmt: skip
    return plan, december


def corrected(w: World, check: Check, plan: Any, december: Any) -> None:
    before, old = len(w.replay.log), w.bridge().evaluate(december["receipt_id"])
    w.edit(
        "contracts/facts.odcs.yaml",
        "description: The number.}",
        "description: The number.,\n     customProperties: [{property: sourceField, value: value}]}",
    )
    new = w.bridge().evaluate(december["receipt_id"])
    digest = w.plan(cik="320193", as_of="2026-12-31").digest
    w.names = {
        "Issuer": [december["partition"]["cik"]] * 2, "Logical period": [december["partition"]["as_of"]] * 2,
        "Load key": [old["load_key"], new["load_key"]], "Receipt": [december["receipt_id"]] * 2,
        "Source revision": [december["source_revision"]] * 2, "Plan digest": [plan.digest, digest],
        "Binding revision": [old["binding_revision"], new["binding_revision"]],
        "Contract revision": [old["contract_revision"], new["contract_revision"]],
        "Evaluation": [old["evaluation_id"], new["evaluation_id"]], "Outcome": [old["outcome"], new["outcome"]],
    }  # fmt: skip
    w.step(
        "The contract is corrected, and December's same bytes evaluated",
        before,
        outcome=new["outcome"],
        assurance=new["assurance"],
    )
    check("replayed", "3. The contract is corrected: are the same bytes taken under a new evaluation, and nobody asked?",
          (old["outcome"], new["outcome"]) == ("rejected", "accepted") and old["evaluation_id"] != new["evaluation_id"] and len(w.replay.log) == before,
          f"evaluation {old['evaluation_id'][:8]} {old['outcome']}, then {new['evaluation_id'][:8]} {new['outcome']}; {len(w.replay.log) - before} requests")  # fmt: skip
    check(
        "plan_unchanged",
        "3. Is the plan still the same?",
        digest == plan.digest == december["plan_digest"],
        digest[:12],
    )
    again = w.bridge().evaluate(
        next(
            r for r in w.bridge()._ours() if r["run"] == "daily-2" and r["partition"]["as_of"] == "2026-09-30"
        )["receipt_id"]
    )
    w.step("September's second copy, under the corrected contract", before, outcome=again["outcome"])
    check(
        "gaps_closed",
        "3. Are both gaps closed then?",
        not w.bridge().gaps(),
        f"{len(w.bridge().gaps())} gaps, {w.manifests()} loads",
    )


def missing(w: World, check: Check) -> None:
    """A file is lost after the receipt. That is no fault of the data, and has another way out."""
    plan = w.plan(cik="320193", as_of="2027-09-30")
    receipt = w.fetch(plan, "daily-4")
    (w.objects.folder / receipt["parts"][0]["sha256"]).unlink()
    before, lost = len(w.replay.log), w.bridge().evaluate(receipt["receipt_id"])
    w.step(
        "The quarter to September 2027: its file is lost before it was handed over",
        before,
        outcome=lost["outcome"],
        reason=lost["reason"],
    )
    asked = len(w.replay.asked(before))
    rejected_one = {**lost, "outcome": "rejected", "reason": "missing_field"}
    no_reason = told(lambda: w.bridge().request_again(rejected_one, "x", "rule"))
    forged = told(
        lambda: w.fetch(
            plan,
            "x",
            follows={
                "request": "x",
                "receipt": receipt["receipt_id"],
                "reason": "contract_rejected",
                "authorized_by": "x",
            },
        )
    )
    check("no_loop_from_a_no", "4. Can a rejection be turned into a request to the publisher?",
          asked == 0 and no_reason == "no_reason_to_ask_again" and "no reason to ask" in forged, "no: the bridge won't write it, and Preamble won't take it")  # fmt: skip
    wanted = w.bridge().request_again(lost, "again-1", "rule: one try for a lost part")
    before = len(w.replay.log)
    second = w.fetch(plan, "daily-4-again", follows=wanted)
    good = w.bridge().evaluate(second["receipt_id"])
    w.step(
        "The project asks once more for the lost part",
        before,
        outcome=good["outcome"],
        follows=second["follows"]["request"],
    )
    check("asked_again_once", "4. Is a lost part fetched again when the project says so, tied to the first receipt?",
          good["outcome"] == "accepted" and second["follows"]["receipt"] == receipt["receipt_id"] and len(w.replay.asked(before)) == 1 and not w.bridge().gaps(),
          f"1 request, and {len(w.bridge().gaps())} gaps left; the new receipt names the old one and \"{second['follows']['authorized_by']}\"")  # fmt: skip
    before = len(w.replay.log)
    (w.objects.folder / second["parts"][0]["sha256"]).unlink()
    third = told(
        lambda: w.fetch(
            plan, "daily-4-more", follows={**wanted, "request": "again-2", "receipt": second["receipt_id"]}
        )
    )
    same = told(lambda: w.fetch(plan, "daily-4-again", follows=wanted))
    check("no_loop", "4. And when the new one is lost as well?", third == "asked_again_enough" and len(w.replay.log) == before,
          f"{third}, counted from the first job of the line; the same request once more: {same}; {len(w.replay.log) - before} requests")  # fmt: skip


def expired(w: World, check: Check) -> None:
    """The bridge is down until the files are gone."""
    from spikes.factory.work import Runner

    plan = w.plan(cik="320193", as_of="2027-06-30")
    receipt = w.fetch(plan, "daily-5")
    no = w.bridge().evaluate(receipt["receipt_id"])
    check("judged", "Is a value that is no number refused by a source that is judged?", no["outcome"] == "rejected" and no["reason"] == "rule_failed", no["reason"])  # fmt: skip
    w.now += timedelta(days=91).total_seconds()
    before, wrote = len(w.replay.log), Runner(w.state, w.objects, w.disk, clock=lambda: w.now).expire()
    w.edit(
        "contracts/facts.odcs.yaml",
        "physicalType: 'DECIMAL(18, 2)', logicalType: number",
        "physicalType: VARCHAR, logicalType: string",
    )
    late = w.bridge().evaluate(receipt["receipt_id"])
    replay = told(lambda: w.fetch(plan, "daily-5"))
    w.step(
        "Ninety-one days later, with the contract corrected too late",
        before,
        outcome=late["outcome"],
        reason=late["reason"],
    )
    gap = next(g for g in w.bridge().gaps() if g["receipt"] == receipt["receipt_id"])
    left = list(w.objects.folder.iterdir())
    check("expired_refused", "5. The files ran out while nobody could take them. Is every way to replay them shut?",
          late["reason"] == "receipt_expired" and replay == "expired" and not left and len(w.replay.log) == before,
          f"bridge: {late['reason']}; Preamble: {replay}; {len(left)} files left; {len(w.replay.log) - before} requests")  # fmt: skip
    check("expired_gap", "5. What is left of it, and is the gap still told?",
          gap["can_be_replayed"] is False and gap["why"] == "receipt_expired" and w.state.read(f"receipt/{receipt['receipt_id']}") is not None and len(wrote) >= 5,
          f"receipt, evaluations and a note of the deletion; the gap says it can't be replayed, for {gap['load_key'].partition('.')[2]}")  # fmt: skip
    kept = [w.bridge().expire(name)["outcome"] for name in w.bridge().receipts.all()]
    raw = len(list((w.root / "lake" / "raw").glob("*")))
    check("deletion_answered", "Covenant is asked to delete its copies. Is its answer written down, also when it's no?",
          set(kept) == {"kept"} and raw > 0, f"{len(kept)} times `kept`, and {raw} files still in its lake")  # fmt: skip


def assured(folder: Path, replay: Replay, check: Check) -> None:
    """The same wrong value, in a source that isn't judged."""
    w = World(folder, replay)
    w.edit("catalog/company-facts.yaml", "judged: true", "judged: false")
    receipt = w.fetch(w.plan(cik="320193", as_of="2027-06-30"), "daily-1")
    said = w.bridge(assurance="loaded").evaluate(receipt["receipt_id"])
    check("never_more_than_said", "A source that isn't judged takes a wrong value. Does the evaluation call it validated?",
          (said["outcome"], said["assurance"]) == ("accepted", "loaded"), "no: accepted, and no more than `loaded`")  # fmt: skip


def in_order(check: Check, folder: Path) -> None:
    """A source that is read on from where it stopped, and a consumer of a few lines that can also delete."""
    from spikes.boundary.handover import Bridge, Rejected
    from spikes.factory.state import Sqlite

    content, no = {}, {"b"}
    for name in "abc":
        (folder / f"objects-{hashlib.sha256(name.encode()).hexdigest()}").write_bytes(name.encode())

    def receipt(name: str, since: Any, until: str) -> dict[str, Any]:
        base = json.loads((HERE.parent / "factory/fixtures/receipt/valid/incremental.json").read_text())
        sha = hashlib.sha256(name.encode()).hexdigest()
        return {**base, "receipt_id": name, "range": {"since": since, "until": until}, "expires_at": None,
                "acquired_at": f"2027-01-0{'abc'.index(name) + 1}T00:00:00+00:00",
                "parts": [{**base["parts"][0], "sha256": sha, "byte_length": 1, "object_ref": f"objects/{sha}"}]}  # fmt: skip

    made = {"a": receipt("a", None, "8"), "b": receipt("b", "8", "9"), "c": receipt("c", "10", "11")}

    class Few:
        get, all, gone = made.get, lambda _: list(made), lambda *_: False

        def path(self, ref: str) -> Path:
            return folder / ref.replace("/", "-")

    class Small:
        name, stores, deletes, assurance, max_bytes = "small", True, True, "loaded", 10

        def contract_revision(self) -> str:
            return hashlib.sha256(str(sorted(no)).encode()).hexdigest()

        def marks(self) -> list[str]:
            return []

        def found(self, *_: Any) -> None:
            return None

        def take(self, receipt: Any, load_key: str, parts: Any) -> str:
            if receipt["receipt_id"] in no:
                raise Rejected("missing_field")
            content[receipt["receipt_id"]] = parts[0].path.read_bytes()
            return str(receipt["receipt_id"])

        def forget(self, receipt: Any) -> bool:
            return content.pop(receipt["receipt_id"], None) is not None

    binding = {"source": "company-facts", "consumer": "small", "partition_by": ["cik", "as_of"], "media_types": ["application/json"], "assurance": "loaded", "in_order": True}  # fmt: skip
    bridge = Bridge(binding, Small(), Few(), Sqlite(folder / "small.db"), folder / "handed")
    first = [bridge.evaluate(n)["reason"] or "accepted" for n in "abc"]
    no.clear()
    later = [bridge.evaluate(n)["reason"] or "accepted" for n in "bc"]
    check("stretches_in_order", "A stretch in the middle is rejected. Does the one after it wait, and follow once it's put right?",
          first == ["accepted", "missing_field", "waits_for_earlier"] and later == ["accepted", "accepted"], f"{first}, then {later}")  # fmt: skip
    answer = bridge.expire("a")
    check(
        "deletes_when_it_can",
        "Does a consumer that can delete say so?",
        answer["outcome"] == "deleted" and "a" not in content,
        answer["outcome"],
    )


def newer_formats(w: World, check: Check) -> None:
    """The bridge reads with the published schemas, and with no code of Preamble's."""
    from spikes.boundary.handover import checked

    name = w.bridge().receipts.all()[0]
    receipt = w.state.read(f"receipt/{name}")
    answers = [told(lambda r=r: checked("receipt", r)) for r in (  # type: ignore[misc]
        {**receipt, "colour": "blue"}, {**receipt, "version": 2}, {k: v for k, v in receipt.items() if k != "plan_digest"})]  # fmt: skip
    code = (HERE / "handover.py").read_text()
    every = [n for place in ("evaluation/", "unavailable/") for n in w.notes.names(place)]
    right = [
        told(lambda n=n: checked("evaluation", w.notes.read(n))) != "evaluation_malformed" for n in every
    ]  # type: ignore[misc]
    check("formats_kept", "A later field is passed over, a later version and a missing field are refused?",
          answers[1:] == ["receipt_version", "receipt_malformed"] and answers[0] not in ("receipt_version", "receipt_malformed"), ", ".join(answers[1:]))  # fmt: skip
    check("apart", "Does the bridge know Preamble by its documents alone?", "spikes.factory" not in code and "covenant.lake" not in code and all(right),
          f"it imports neither Preamble nor Covenant; all {len(every)} evaluations fit their schema")  # fmt: skip


SIZE, PARTS = 32 * MIB, 6


def memory(folder: Path, check: Check) -> None:
    """Six parts of 32 MiB, handed over as the first bridge did it and as this one does, each in its own process."""
    block = b"\0" * MIB
    sha = hashlib.sha256(block * (SIZE // MIB)).hexdigest()
    (folder / "big").mkdir()
    for n in range(1, PARTS + 1):
        with (folder / "big" / str(n)).open("wb") as file:
            for _ in range(SIZE // MIB):
                file.write(block)
    (folder / "sha").write_text(sha)
    grew = {}
    for way in ("first", "now", "covenant"):
        done = subprocess.run(  # noqa: S603
            [sys.executable, __file__, "memory", way, str(folder)], capture_output=True, text=True, check=True
        )
        grew[way] = float(done.stdout.split()[-1])
    check("memory", f"{PARTS} parts of {SIZE // MIB} MiB are handed over. How much memory does it take?", grew["now"] < 16 < grew["first"],
          f"{grew['now']:.0f} MiB, where the first bridge took {grew['first']:.0f}")  # fmt: skip
    check("memory_covenant", "And in the form that Covenant takes them?", grew["covenant"] < 16,
          f"{grew['covenant']:.0f} MiB: its RawFetch holds the bytes. Work for a pull request there")  # fmt: skip
    (folder / "big" / str(PARTS)).open("ab").write(b"one more")
    done = subprocess.run(  # noqa: S603
        [sys.executable, __file__, "memory", "large", str(folder)], capture_output=True, text=True, check=True
    )
    left = list((folder / "handed").iterdir())
    check("last_too_large", "The last part is larger than its receipt says and than is allowed. Does the consumer see any?",
          "part_too_large 0" in done.stdout and not left, f"{done.stdout.split()[0]}: 0 parts handed over, {len(left)} left behind")  # fmt: skip
    (folder / "big" / str(PARTS)).open("r+b").truncate(SIZE)
    killed = subprocess.run(  # noqa: S603
        [sys.executable, __file__, "memory", "killed", str(folder)], check=False
    ).returncode
    there = len(list((folder / "handed").iterdir()))
    subprocess.run([sys.executable, __file__, "memory", "now", str(folder)], capture_output=True, check=True)  # noqa: S603
    left = list((folder / "handed").iterdir())
    check("handover_killed", "Killed in the middle of a handover. Is its copy gone after the next one?",
          (killed, there, len(left)) == (9, 1, 0), f"{there} folder until then, {len(left)} afterwards")  # fmt: skip


def measure(way: str, folder: Path) -> None:
    sha, at = (folder / "sha").read_text(), "2027-01-02T00:00:00+00:00"
    parts = [
        {
            "ordinal": n,
            "object_ref": f"big/{n}",
            "byte_length": SIZE,
            "sha256": sha,
            "url": "x",
            "retrieved_at": at,
        }
        for n in range(1, PARTS + 1)
    ]
    receipt = {"parts": parts, "completion": {"part_count": PARTS}, "expires_at": None}
    from spikes.boundary.handover import Unresolved, staged
    from spikes.handoff import handshake

    class Here:
        get = all = gone = None

        def path(self, ref: str) -> Path:
            return folder / ref

    def peak() -> int:
        return int(Path("/proc/self/status").read_text().split("VmHWM:")[1].split()[0]) // 1024

    Path("/proc/self/clear_refs").write_text("5")
    before = peak()
    if way == "first":
        handshake.resolve(folder, receipt, SIZE)
    elif way == "large":
        seen = []
        try:
            with staged(Here(), receipt, each=SIZE, together=8 * SIZE, within=folder / "handed") as given:  # type: ignore[arg-type]
                seen = given
        except Unresolved as exc:
            print(exc.reason, len(seen))
    else:
        with staged(Here(), receipt, each=SIZE, together=8 * SIZE, within=folder / "handed") as given:  # type: ignore[arg-type]
            if way == "killed":
                os._exit(9)
            held = [p.path.read_bytes() for p in given] if way == "covenant" else given
            assert len(held) == PARTS
    print(peak() - before)


def main() -> int:
    checks: list[dict[str, str]] = []

    def check(name: str, question: str, ok: bool, why: str) -> None:
        checks.append({"name": name, "question": question, "verdict": "pass" if ok else "fail", "why": why})
        print(f"{name:24} {checks[-1]['verdict']:5} {why}"[:260], flush=True)

    os.environ |= {"RIVERS_CONTACT": "rivers admin@example.com"}
    os.environ.pop("FILINGS_LAKE", None)
    with tempfile.TemporaryDirectory() as held:
        work = Path(held)
        replay = Replay(work).add(HERE / "project" / "fixtures").start(work)
        from spikes.common import offline

        assert offline
        for name in ("one", "two", "three", "four"):
            (work / name).mkdir()
        w = World(work / "one", replay)
        agreed(w, check)
        plan, december = rejected(w, check, once(w, check))
        corrected(w, check, plan, december)
        missing(w, check)
        expired(w, check)
        newer_formats(w, check)
        assured(work / "two", replay, check)
        in_order(check, work / "three")
        memory(work / "four", check)
        unknown = [a.url for a in replay.log if not a.known]
    assert not unknown, unknown
    packages = {name: version(name) for name in ("odcs-covenant", "jsonschema", "pydantic")}
    if "--check" in sys.argv:
        held_to = {c["name"]: c["verdict"] for c in json.loads(RESULTS.read_text())["checks"]}
        return int(held_to != {c["name"]: c["verdict"] for c in checks})
    RESULTS.write_text(
        json.dumps({"packages": packages, "checks": checks, "trace": w.steps, "names": w.names}, indent=1)
        + "\n"
    )
    print(f"{sum(c['verdict'] == 'pass' for c in checks)} of {len(checks)}")
    return 0


if __name__ == "__main__":
    if sys.argv[1:2] == ["memory"]:
        measure(sys.argv[2], Path(sys.argv[3]))
        sys.exit()
    sys.exit(main())
