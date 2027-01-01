# /// script
# requires-python = "==3.13.*"
# dependencies = [
#     "odcs-covenant @ git+https://github.com/jtouley/covenant@424cf77d2555ac6da8a5a827bbcece094566783b",
# ]
# ///
"""Can Covenant, unchanged, take committed bytes and a receipt and keep the spec's promises?

Every scenario runs in a temporary copy of project/ with sockets refused and counted. Verdicts are
read from Covenant's files (manifests, landing, raw), not from what the bridge says.
"""

import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from importlib.metadata import version
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.dont_write_bytecode = True
os.environ.pop("COVENANT_LAKE", None)
CONNECTS = Path(os.environ.setdefault("SPIKE_CONNECTS", tempfile.mkstemp()[1]))


def _refuse(*what: Any, **_: Any) -> Any:
    with CONNECTS.open("a") as log:
        log.write(f"{what[-1]!r}\n")
    raise ConnectionRefusedError("offline")


socket.socket.connect = _refuse  # type: ignore[method-assign]
socket.socket.connect_ex = _refuse  # type: ignore[method-assign]
socket.getaddrinfo = _refuse

import httpx  # noqa: E402
from covenant.lake import ingest, store  # noqa: E402
from covenant.lake.landing import Landing, landings  # noqa: E402
from covenant.lake.sources import Asked  # noqa: E402

from spikes.handoff import bridge, handshake  # noqa: E402
from spikes.handoff.device import Device  # noqa: E402

ROUTES = ("load", "land", "proposed")
AT = datetime(2026, 2, 1, 6, 0, tzinfo=UTC)
SOURCE = "shop-orders"
GOOD = b"order_id,order_date,amount\nA1,2026-01-02,1.10\nA2,2026-01-03,2.20\n"
RENAMED = b"order_id,order_date,total\nA1,2026-01-02,1.10\nA2,2026-01-03,2.20\n"
BAD_VALUE = b"order_id,order_date,amount\nA1,2026-01-02,SECRETVALUE\nA2,2026-01-03,2.20\n"


class World:
    def __init__(self, folder: Path) -> None:
        self.root, self.receipts, self.state = folder / "p", folder / "r", folder / "s"
        shutil.copytree(HERE / "project", self.root)
        self.receipts.mkdir()
        self.lake = self.root / "lake"

    def receipt(
        self, name: str, *parts: bytes, at: datetime = AT, source: str = SOURCE,
        media: str = "text/csv", expires: datetime | None = None,
    ) -> str:  # fmt: skip
        listed = []
        for number, content in enumerate(parts, 1):
            ref = f"objects/{name}/{number}"
            (self.receipts / ref).parent.mkdir(parents=True, exist_ok=True)
            (self.receipts / ref).write_bytes(content)
            listed.append({
                "part_id": f"{name}-{number}", "ordinal": number, "object_ref": ref,
                "byte_length": len(content), "sha256": sha(content), "media_type": media,
                "url": f"https://shop.example/exports/{name}?page={number}",
                "retrieved_at": (at + timedelta(seconds=number - 1)).isoformat(),
                "origin_id": "shop",
            })  # fmt: skip
        doc = {
            "schema_version": 1, "receipt_id": name, "project": "handoff_spike", "source": source,
            "partition": {"as_of": "2026-01" if source == SOURCE else "snapshot"},
            "run_id": f"run-{name}", "job_id": f"job-{name}", "policy_version": "1",
            "plan_digest": "0" * 64, "adapter_version": "1", "acquired_at": at.isoformat(),
            "access_class": "public",
            "expires_at": None if expires is None else expires.isoformat(),
            "parts": listed,
            "completion": {"condition": "done", "part_count": len(parts), "attempt_log": "-"},
        }  # fmt: skip
        (self.receipts / f"{name}.json").write_text(json.dumps(doc))
        return name

    def evaluate(self, name: str, route: str = "load") -> dict[str, Any]:
        return bridge.evaluate(self.root, self.receipts, self.state, name, route)

    def manifests(self, source: str = SOURCE) -> list[dict[str, Any]]:
        return [json.loads(p.read_text()) for p in sorted(self.lake.glob(f"manifests/{source}/*"))]

    def raw(self) -> set[str]:
        return {p.name for p in self.lake.glob("raw/*")}

    def landed(self, source: str = SOURCE) -> list[tuple[str, dict[str, Any]]]:
        return list(landings(self.lake, source))

    def served(self, source: str = SOURCE) -> list[str]:
        """The hashes of what a build would read."""
        entries = store.newest_per_period(self.lake, source)
        return [p.raw_sha256 for e in entries for p in e.payloads]

    def edit(self, relative: str, old: str, new: str) -> None:
        path = self.root / relative
        text = path.read_text()
        assert old in text, f"{relative} does not hold {old!r}"
        path.write_text(text.replace(old, new))

    def correct_contract(self) -> None:
        self.edit(
            "contracts/orders.odcs.yaml", "description: Amount paid.}",
            "description: Amount paid.,\n     "
            "customProperties: [{property: sourceField, value: total}]}",
        )  # fmt: skip

    def given(self, source: str = SOURCE) -> Any:
        return bridge.open_context(self.root, source, self.receipts)


def sha(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def attempt(act: Callable[[], Any]) -> str:
    """'ok', or the exception Covenant raised, in one line."""
    try:
        act()
    except Exception as exc:
        return f"{type(exc).__name__}: {str(exc).splitlines()[0][:170]}"
    return "ok"


Row = tuple[str, str, bool, str]


def accept(world: World, route: str) -> list[Row]:
    world.evaluate(world.receipt("r1", GOOD), route)
    (m,) = world.manifests()
    ok = m["raw_sha256"] == sha(GOOD) and datetime.fromisoformat(m["retrieved_at"]) == AT
    why = f"manifest raw_sha256 {m['raw_sha256'][:8]}, retrieved_at {m['retrieved_at']}, "
    why += f"source_url {m['source_url']}, accepted_at {m.get('accepted_at', 'absent')}; "
    why += f"crawl_state files: {len(list(world.lake.glob('crawl_state/units/*/*')))}"
    return [("1_accept", "Manifest carries the receipt's hash and time", ok, why)]


def duplicate(world: World, route: str) -> list[Row]:
    name = world.receipt("r1", GOOD)
    world.evaluate(name, route)
    bridge.drain(world.root, world.receipts, world.state, route)
    ok = len(world.manifests()) == 1
    why = f"{len(world.manifests())} manifest after two notifications (bridge's evaluation key)"
    return [("3_duplicate", "Same notification twice gives one load", ok, why)]


def crash(world: World, route: str) -> list[Row]:
    rows = []
    points = {
        "4a_after_intent": "after the pending intent, before ingest",
        "4b_after_ingest": "after ingest, before the evaluation record",
        "4c_mid_publish": "after the manifest is published, before the landing file names it",
    }
    for number, (point, said) in enumerate(points.items()):
        one = World(world.root.parent / str(number))
        one.receipt("r1", GOOD)
        code = child(one, route, point)
        before = len(one.manifests())
        one.evaluate("r1", route)
        after = len(one.manifests())
        ok = code == 9 and after == 1
        why = f"child exit {code}; manifests before recovery {before}, after {after}"
        rows.append((point, f"Killed {said}: reconciles to one load", ok, why))
    return rows


def concurrent(world: World, route: str) -> list[Row]:
    world.receipt("r1", GOOD)
    runs = [start(world, route, "none") for _ in range(2)]
    codes = [run.wait(120) for run in runs]
    ok = codes == [0, 0] and len(world.manifests()) == 1
    why = f"exit codes {codes}, {len(world.manifests())} manifest (bridge's file lock)"
    return [("3b_concurrent", "Two deliveries at once give one load", ok, why)]


def reject(world: World, route: str) -> list[Row]:
    world.evaluate(world.receipt("r1", GOOD), route)
    said = world.evaluate(world.receipt("r2", RENAMED, at=AT + timedelta(days=1)), route)
    ok = world.served() == [sha(GOOD)] and len(world.manifests()) == 1
    why = f"served stays r1; outcome {said['outcome']}, reason {said['reason_code']}"
    rows = [("5a_missing_field", "A revision lacking a field is rejected", ok, why)]
    kept = sha(RENAMED) in world.raw()
    listed = [len(d["fetches"]) for _, d in world.landed() if d["manifest"] is None]
    why = f"rejected bytes in raw/: {kept}; parts in its landing file: {listed}"
    rows.append(("5d_rejected_kept", "Covenant keeps a rejected load's bytes", kept, why))
    return rows


def bad_value(world: World, route: str) -> list[Row]:
    rows = []
    for number, judged in enumerate((False, True)):
        one = World(world.root.parent / str(number))
        if not judged:
            one.edit("catalog/shop-orders.yaml", "judged: true", "judged: false")
        one.evaluate(one.receipt("r1", GOOD), route)
        said = one.evaluate(one.receipt("r2", BAD_VALUE, at=AT + timedelta(days=1)), route)
        ok = one.served() == [sha(GOOD)]
        recorded = json.dumps(said)
        problems = " ".join(str(d["problem"]) for _, d in one.landed())
        why = f"outcome {said['outcome']} {said['reason_code']}; served is "
        why += "r1" if ok else "the bad r2"
        why += f"; bad value in evaluation: {'SECRETVALUE' in recorded}, "
        why += f"in landing problem: {'SECRETVALUE' in problems}"
        label = "judged" if judged else "default"
        rows.append((f"5b_bad_value_{label}", f"A bad value is rejected ({label} source)", ok, why))
    return rows


def again(world: World, route: str) -> list[Row]:
    """Rejected, the contract corrected, the same bytes evaluated again."""
    first = world.evaluate(world.receipt("r1", RENAMED), route)
    assert first["outcome"] == "rejected", first
    ((load, doc),) = world.landed()
    world.correct_contract()
    told = attempt(lambda: ingest.reparse(world.given(), load))
    ok = told == "ok" and world.served() == [sha(RENAMED)]
    why = f"rejected load has {len(doc['fetches'])} listed parts, raw/ holds {len(world.raw())} "
    why += f"objects before correction; reparse -> {told}"
    return [("6a_reparse", "reparse takes the same bytes after the correction", ok, why)]


def fresh(world: World, route: str) -> list[Row]:
    first = world.evaluate(world.receipt("r1", RENAMED), route)
    rejected_by = datetime.now(UTC)
    world.correct_contract()
    second = world.evaluate("r1", route)
    ok = second["outcome"] == "accepted" and world.served() == [sha(RENAMED)]
    m = world.manifests()[-1]
    why = f"{first['outcome']} then {second['outcome']}; new evaluation key: "
    why += f"{first['evaluation_id'] != second['evaluation_id']}; bytes re-read from the "
    why += f"receipt store; manifest accepted_at {m.get('accepted_at', 'absent')}"
    rows = [("6b_evaluate_again", "Evaluating the receipt again accepts the same bytes", ok, why)]
    held = store.held_at(world.lake, SOURCE, rejected_by)
    why = f"held_at(moment when it was still rejected) returns {held and held.dataset_version[:14]}"
    ok = held is None
    rows.append(("6c_history_honest", "History does not show it accepted earlier", ok, why))
    return rows


def plan_digest(world: World, route: str) -> list[Row]:
    first = world.evaluate(world.receipt("r1", RENAMED), route)
    before = bridge.plan_digest(world.root, SOURCE)
    world.correct_contract()
    second = world.evaluate("r1", route)
    same = before == bridge.plan_digest(world.root, SOURCE)
    ok = same and first["contract_revision"] != second["contract_revision"]
    why = f"plan digest same: {same}; contract revision and evaluation id changed: {ok}. True by "
    why += "construction: the bridge computes both, Covenant has no acquisition plan"
    return [("7_plan_digest", "A contract change leaves the plan digest alone", ok, why)]


def parts(world: World, route: str) -> list[Row]:
    pages = [f"order_id,order_date,amount\nB{n},2026-01-0{n},{n}.00\n".encode() for n in (1, 2, 3)]
    world.evaluate(world.receipt("r3", *pages), route)
    got = [[p["raw_sha256"] for p in m.get("pages", [])] for m in world.manifests()]
    ok = got == [[sha(p) for p in pages]]
    why = f"{len(got)} manifest with {len(got[0]) if got else 0} payloads, in order: {ok}"
    rows = [("8a_three_parts", "Three parts become one load, in order", ok, why)]
    for number, damage in enumerate(("missing", "altered")):
        one = World(world.root.parent / str(number))
        one.receipt("r4", *pages)
        target = one.receipts / "objects/r4/2"
        if damage == "missing":
            target.unlink()
        else:
            target.write_bytes(target.read_bytes().replace(b"2.00", b"9.00"))
        said = one.evaluate("r4", route)
        clean = not one.raw() and not one.landed() and not one.manifests()
        why = f"{said['outcome']} {said['reason_code']}; lake untouched: {clean}"
        rows.append((f"8b_{damage}", f"A part {damage}: refused before Covenant", clean, why))
    return rows


def expired(world: World, route: str) -> list[Row]:
    soon = datetime.now(UTC) + timedelta(days=1)
    world.evaluate(world.receipt("r1", RENAMED, expires=soon), route)
    path = world.receipts / "r1.json"
    doc = json.loads(path.read_text())
    doc["expires_at"] = (datetime.now(UTC) - timedelta(days=1)).isoformat()
    path.write_text(json.dumps(doc))
    world.correct_contract()
    said = world.evaluate("r1", route)
    ok = said["reason_code"] == "receipt_expired" and not world.manifests()
    why = f"{said['outcome']} {said['reason_code']}; {len(world.manifests())} manifests; the "
    why += "bridge enforces this, Covenant has no expiry"
    rows = [("9a_expired", "An expired receipt cannot be evaluated", ok, why)]
    load = world.landed()[0][0]
    told = attempt(lambda: ingest.reparse(world.given(), load))
    ok = told != "ok"
    why = f"`ingest --reparse` of the landed load of the expired receipt -> {told}"
    if route == "load":
        why += " (only because this route listed no bytes to replay)"
    rows.append(("9b_expired_replay", "Covenant itself will not replay it", ok, why))
    one = World(world.root.parent / "accepted")
    one.evaluate(one.receipt("r1", GOOD, expires=datetime.now(UTC) + timedelta(seconds=1)), route)
    time.sleep(1.1)
    ok = sha(GOOD) not in one.raw() and not one.served()
    why = f"after expiry raw/ holds the bytes: {sha(GOOD) in one.raw()}; a build still reads "
    why += f"them: {one.served() == [sha(GOOD)]}; Covenant has no delete or expiry"
    rows.append(("9c_expired_copy", "Covenant's accepted copy goes at expiry", ok, why))
    return rows


def barred(world: World, route: str) -> list[Row]:
    world.edit(
        "catalog/shop-orders.yaml", "judged: true",
        "judged: true\nterms: {read_on: 2026-01-01, may_store: false, basis: [synthetic]}",
    )  # fmt: skip
    world.receipt("r1", GOOD)
    said = attempt(lambda: world.evaluate("r1", route))
    clean = not world.raw() and not world.manifests()
    codes = [json.loads(p.read_text())["reason_code"] for p in world.state.glob("evaluations/*")]
    why = f"bridge calls refuse_barred: {said}, reason {codes}; lake holds no copy: {clean}"
    rows = [("10a_barred_bridge", "may_store false: the bridge stores nothing", clean, why)]
    scope = {"period": "2026-01", "receipt": "r1"}
    direct = World(world.root.parent / "direct")
    shutil.copytree(world.root / "catalog", direct.root / "catalog", dirs_exist_ok=True)
    direct.receipt("r1", GOOD)
    told = attempt(lambda: ingest.load(direct.given(), scope, httpx.Client()))
    ok = told != "ok" and not direct.raw()
    why = f"ingest.load -> {told}; raw/ objects {len(direct.raw())}, manifests "
    why += f"{len(direct.manifests())}"
    rows.append(("10b_barred_ingest_load", "Covenant's ingest.load itself refuses", ok, why))
    other = World(world.root.parent / "run")
    shutil.copytree(world.root / "catalog", other.root / "catalog", dirs_exist_ok=True)
    other.receipt("r1", GOOD)
    asked = Asked(items=("r1",))
    told = attempt(lambda: ingest.run(other.given(), asked, httpx.Client()))
    ok = told != "ok" and not other.raw()
    rows.append(("10c_barred_ingest_run", "Covenant's ingest.run refuses", ok, f"run -> {told}"))
    return rows


def file_route(world: World, route: str) -> list[Row]:
    file = world.root.parent / "download.csv"
    file.write_bytes(GOOD)
    told = attempt(lambda: ingest.load_file(world.given(), "2026-01", file))
    why = f"load_file under by_hand: refuse -> {told}"
    rows = [("2a_file_route_refused", "load_file takes it under by_hand: refuse",
             told == "ok", why)]  # fmt: skip
    world.edit("covenant.yaml", "by_hand: refuse", "by_hand: allow")
    ingest.load_file(world.given(), "2026-01", file)
    (m,) = world.manifests()
    ok = datetime.fromisoformat(m["retrieved_at"]) == AT
    why = f"retrieved_at {m['retrieved_at']} (receipt: {AT.isoformat()}), source_url "
    why += f"{m['source_url']}, by_hand {m.get('by_hand')}"
    rows.append(("2b_file_route_provenance", "load_file keeps the receipt's time and url",
                 ok, why))  # fmt: skip
    many = World(world.root.parent / "many")
    many.edit("covenant.yaml", "by_hand: refuse", "by_hand: allow")
    pages = [f"order_id,order_date,amount\nC{n},2026-01-0{n},{n}.00\n".encode() for n in (1, 2, 3)]
    for number, page in enumerate(pages, 1):
        (part := many.root.parent / f"{number}.csv").write_bytes(page)
        attempt(lambda: ingest.load_file(many.given(), "2026-01", part))
    ok = many.served() == [sha(p) for p in pages]
    why = f"{len(many.manifests())} manifests for one receipt; a build reads "
    why += f"{len(many.served())} of 3 parts"
    rows.append(("2c_file_route_parts", "load_file serves all three parts as one", ok, why))
    return rows


def second_source(world: World, route: str) -> list[Row]:
    added = HERE / "second_source"
    for folder in ("catalog", "contracts"):
        shutil.copytree(added / folder, world.root / folder, dirs_exist_ok=True)
    with (world.root / "handoff.yaml").open("a") as handle:
        handle.write((added / "binding.yaml").read_text())
    lines = b'{"station_id": "S1", "elevation_m": 12}\n{"station_id": "S2", "elevation_m": 340}\n'
    name = world.receipt("s1", lines, source="stations", media="application/x-ndjson")
    said = world.evaluate(name, route)
    got = world.manifests("stations")
    ok = said["outcome"] == "accepted" and len(got) == 1 and got[0]["raw_sha256"] == sha(lines)
    ok = ok and not list(added.rglob("*.py"))
    why = f"{len(got)} manifest, {got[0]['records'] if got else 0} records; added catalog, "
    why += "contract, binding; no Python"
    return [("11_second_source", "A second source needs files only", ok, why)]


def prototype(world: World, route: str) -> list[Row]:
    """The two halves joined: what the prototype fetched, with the receipt that it wrote."""
    uv = [
        "uv",
        "run",
        "--quiet",
        "--locked",
        "--script",
        str(HERE / "from_prototype.py"),
        str(world.receipts),
    ]
    env = {**os.environ, "PYTHONPATH": str(HERE.parents[1])}
    name = subprocess.run(uv, check=True, capture_output=True, text=True, env=env).stdout.strip()  # noqa: S603
    receipt = handshake.read_receipt(world.receipts, name)
    said = world.evaluate(name, route)
    (m,) = world.manifests() or [{}]
    part = receipt["parts"][0]
    ok = said["outcome"] == "accepted" and m["raw_sha256"] == part["sha256"] == sha(GOOD)
    ok = ok and m["source_url"] == part["url"]
    ok = ok and datetime.fromisoformat(m["retrieved_at"]) == datetime.fromisoformat(part["retrieved_at"])
    why = f"{said['outcome']}; the manifest has the receipt's hash, address and time: {ok}"
    return [("12_prototype", "A file that the prototype fetched is accepted, by its own receipt", ok, why)]


def passing_fault(world: World, route: str) -> list[Row]:
    """The disk is full when the manifest is written, and then it isn't."""
    world.receipt("r1", GOOD)
    real = store.save_manifest

    def full(*_: Any, **__: Any) -> Any:
        raise OSError(28, "No space left on device")

    store.save_manifest = full
    try:
        told = attempt(lambda: world.evaluate("r1", route))
    finally:
        store.save_manifest = real
    said = world.evaluate("r1", route)
    ok = told != "ok" and said["outcome"] == "accepted" and len(world.manifests()) == 1
    return [
        ("13_passing_fault", "A full disk is not taken for a bad file", ok, f"{told}; then {said['outcome']}")
    ]


def unreadable(world: World, route: str) -> list[Row]:
    (world.receipts / "a.json").write_text('{"schema_version": 1, "rec')
    world.receipt("b", GOOD)
    told = [s["outcome"] for s in bridge.drain(world.root, world.receipts, world.state, route)]
    ok = told == ["unavailable", "accepted"]
    return [("14_unreadable", "A receipt cut short stops no other", ok, ", then ".join(told))]


def other_device(world: World, route: str) -> list[Row]:
    """A second consumer with a copy of the folder, and no Covenant."""
    soon = datetime.now(UTC) + timedelta(seconds=1)
    pages = [GOOD, GOOD.replace(b"A", b"B")]
    world.receipt("r1", *pages, expires=soon)
    world.receipt("r2", b" ")
    copied = world.root.parent / "elsewhere"
    shutil.copytree(world.receipts, copied)
    device, state = Device(copied.parent / "device", ["text/csv"]), copied.parent / "device-state"
    receipts = [handshake.read_receipt(copied, name) for name in ("r1", "r2")]
    said = [handshake.evaluate(device, copied, state, receipt) for receipt in receipts]
    held = sorted(p.read_bytes() for p in device.folder.glob("shop-orders-*"))
    ok = [s["outcome"] for s in said] == ["accepted", "rejected"] and held == pages
    why = f"{said[0]['outcome']} 2 parts, {said[1]['outcome']} an empty one ({said[1]['reason_code']})"
    rows = [("15a_device", "A second consumer, on a copy of the folder, uses the same handshake", ok, why)]
    time.sleep(1.1)
    consumer = bridge.Covenant(world.root, world.receipts, SOURCE, "load")
    answers = [handshake.expire(c, state, receipts[0]) for c in (device, consumer)]
    told = [a["outcome"] for a in answers if a]
    ok = told == ["forgotten", "kept"] and not list(device.folder.glob("shop-orders-r1*"))
    why = f"the device: {told[0]}; Covenant: {told[1]}"
    rows.append(("15b_expiry", "At expiry, does each consumer say what became of its copy?", ok, why))
    return rows


def start(world: World, route: str, point: str) -> subprocess.Popen[bytes]:
    args = [sys.executable, __file__, "--child", str(world.root.parent), route, point]
    return subprocess.Popen(args)  # noqa: S603 - this script, again


def child(world: World, route: str, point: str) -> int:
    return start(world, route, point).wait(120)


def run_child(folder: str, route: str, point: str) -> None:
    base = Path(folder)
    if point == "4a_after_intent":
        bridge._ingest = lambda *_: os._exit(9)
    elif point == "4b_after_ingest":
        real = bridge._ingest
        bridge._ingest = lambda *a: (real(*a), os._exit(9))[1]
    elif point == "4c_mid_publish":
        save = Landing.save

        def dying(self: Landing, **changed: Any) -> None:
            if changed.get("manifest"):
                os._exit(9)
            save(self, **changed)

        Landing.save = dying  # type: ignore[method-assign]
    bridge.evaluate(base / "p", base / "r", base / "s", "r1", route)


BOTH = (accept, duplicate, concurrent, crash, reject, bad_value, again, fresh, parts, expired,
        barred, second_source, prototype, passing_fault, unreadable)  # fmt: skip
ONCE = (file_route, plan_digest, other_device)


def main() -> None:
    CONNECTS.write_text("")
    scenarios = []
    for check, route in [(c, r) for r in ROUTES for c in BOTH] + [(c, "load") for c in ONCE]:
        with tempfile.TemporaryDirectory(prefix="handoff-") as folder:
            for name, question, ok, why in check(World(Path(folder) / "w"), route):
                tag = f"[{route}]" if check in BOTH else ""
                verdict = "pass" if ok else "fail"
                scenarios.append({"name": name + tag, "question": question, "verdict": verdict, "why": why})
                print(f"{verdict}  {name}{tag}: {why}")
    connects = CONNECTS.read_text().splitlines()
    scenarios.append({
        "name": "0_offline", "question": "No connection was attempted by any scenario",
        "verdict": "pass" if not connects else "fail",
        "why": f"{len(connects)} connect or lookup attempts through Python's socket module",
    })  # fmt: skip
    print(scenarios[-1]["why"])
    packages = {n: version(n) for n in ("odcs-covenant", "duckdb", "httpx", "pydantic", "pyyaml")}
    out = HERE.parent / "results" / "handoff.json"
    out.write_text(json.dumps({"packages": packages, "scenarios": scenarios}, indent=2) + "\n")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--child"]:
        run_child(*sys.argv[2:5])
    else:
        main()
