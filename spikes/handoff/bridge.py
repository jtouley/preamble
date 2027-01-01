"""Preamble receipts handed to Covenant: a registered adapter type and the loop around it.

Covenant is not changed. The adapter type `preamble_receipt` resolves a receipt and never calls
the network getter. Two routes into the lake are measured:

    load   Covenant's ingest.load, which calls `pages` and then the check
    land   save the parts with Landing.keep, then check them with ingest.reparse
"""

import fcntl
import hashlib
import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import yaml
from covenant.contracts import load_tables
from covenant.lake import ingest, store
from covenant.lake.accept import accept_load
from covenant.lake.formats import Format
from covenant.lake.landing import Landing, landings
from covenant.lake.sources import (
    AdapterType,
    Asked,
    Context,
    Get,
    Request,
    Scope,
    context,
    load_catalog,
    refuse_barred,
    register,
)
from covenant.lake.store import RawFetch, atomic_write
from covenant.project import Project

RECEIPTS_ENV = "PREAMBLE_RECEIPTS"  # a folder of <receipt_id>.json beside an objects/ folder


class Unresolved(ValueError):
    """A receipt that must not reach Covenant. `code` is safe to record."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def read_receipt(folder: Path, receipt_id: str) -> dict[str, Any]:
    try:
        receipt = json.loads((folder / f"{receipt_id}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise Unresolved("receipt_unreadable") from None
    if receipt.get("schema_version") != 1 or receipt.get("receipt_id") != receipt_id:
        raise Unresolved("receipt_unsupported")
    return receipt


def resolve(folder: Path, receipt: dict[str, Any], max_bytes: int) -> list[RawFetch]:
    """Every part in order, whole and unchanged, or nothing."""
    expires = receipt["expires_at"]
    if expires is not None and datetime.fromisoformat(expires) <= datetime.now(UTC):
        raise Unresolved("receipt_expired")
    parts = sorted(receipt["parts"], key=lambda part: part["ordinal"])
    wanted = receipt["completion"]["part_count"]
    if not parts or [p["ordinal"] for p in parts] != list(range(1, wanted + 1)):
        raise Unresolved("part_missing")
    fetches = []
    for part in parts:
        path = (folder / part["object_ref"]).resolve()
        if not path.is_relative_to(folder.resolve()) or not path.is_file():
            raise Unresolved("part_missing")
        content = path.read_bytes()
        if len(content) != part["byte_length"]:
            raise Unresolved("part_length_mismatch")
        if hashlib.sha256(content).hexdigest() != part["sha256"]:
            raise Unresolved("part_hash_mismatch")
        # ingest.load does not apply the source's max_bytes to what `pages` returns.
        if len(content) > max_bytes:
            raise Unresolved("part_too_large")
        at = datetime.fromisoformat(part["retrieved_at"])
        fetches.append(RawFetch(part["url"], content, part["sha256"], at))
    return fetches


class ReceiptConfig(Format):
    """The source's `source:` block: only how its files are read."""


def _pages(given: Context, scope: Scope, _get: Get) -> list[RawFetch]:
    folder = Path(given.env[RECEIPTS_ENV])
    return resolve(folder, read_receipt(folder, scope["receipt"]), given.source.max_bytes)


def _jobs(given: Context, asked: Asked) -> list[Scope]:
    folder = Path(given.env[RECEIPTS_ENV])
    return [
        {"period": read_receipt(folder, name)["partition"]["as_of"], "receipt": name} for name in asked.items
    ]


register(
    AdapterType(
        name="preamble_receipt",
        config_model=ReceiptConfig,
        jobs=_jobs,
        pages=_pages,
        accept=lambda given, scope, fetches: accept_load(given, scope, fetches, given.config),
        request=lambda given: Request(headers=given.headers()),
    )
)


def digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def binding_for(root: Path, source_id: str) -> dict[str, Any]:
    bindings = yaml.safe_load((root / "handoff.yaml").read_text(encoding="utf-8"))["bindings"]
    found = [b for b in bindings if b["source"] == source_id]
    if len(found) != 1:
        raise Unresolved("no_binding")
    return found[0]


def plan_digest(root: Path, source_id: str) -> str:
    """Over what acquisition needs: no contract, no contract revision."""
    entry = yaml.safe_load((root / "catalog" / f"{source_id}.yaml").read_text(encoding="utf-8"))
    binding = binding_for(root, source_id)
    acquisition = {k: entry.get(k) for k in ("id", "endpoint_template", "terms", "max_bytes")}
    return digest(acquisition | {k: binding[k] for k in ("partition_by", "media_types")})


def contract_revision(given: Context) -> str:
    return digest([hashlib.sha256(t.path.read_bytes()).hexdigest() for t in given.tables])


def reason_code(why: str) -> str:
    """Covenant refuses in free text only, so the code is matched out of its wording."""
    for text, code in (
        ("no record has", "missing_field"),
        ("lacks the field", "missing_field"),
        ("holds no rows", "no_rows"),
        ("rows may be missing", "row_drop"),
        ("it breaks its contract", "rule_failed"),
        ("ends before", "older_than_held"),
        ("set aside", "set_aside"),
        ("do not allow a stored", "storage_barred"),
    ):
        if text in why:
            return code
    return "refused_other"


@contextmanager
def _locked(path: Path) -> Iterator[None]:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def history(given: Context, receipt: dict[str, Any], before: list[str]) -> tuple[str, str] | None:
    """What Covenant's own files say came of this receipt since the intent was written:
    (outcome, accepted version or reason code), or None when nothing came of it."""
    lake, source = given.lake, given.source.id
    refused = None
    for name, doc in landings(lake, source):
        if name in before or doc["scope"].get("receipt") != receipt["receipt_id"]:
            continue
        if doc["manifest"]:
            return "accepted", doc["manifest"]
        if doc["problem"] and not doc["problem"].startswith("interrupted"):
            refused = "rejected", reason_code(doc["problem"])
    # A crash between the manifest and the landing file's last write leaves only the manifest.
    shas = [p["sha256"] for p in sorted(receipt["parts"], key=lambda p: p["ordinal"])]
    times = {datetime.fromisoformat(p["retrieved_at"]) for p in receipt["parts"]}
    named = {doc["manifest"] for _, doc in landings(lake, source)}
    for entry in store.manifests(lake, source):
        same = [p.raw_sha256 for p in entry.payloads] == shas and entry.retrieved_at in times
        if same and entry.dataset_version not in named:
            return "accepted", entry.dataset_version
    return refused


def _ingest(given: Context, scope: Scope, fetches: list[RawFetch], route: str) -> str:
    """The accepted version, or the exception of Covenant's refusal."""
    refuse_barred([given.source])  # ingest.load and Landing do not ask; run and reparse do
    if route == "load":
        with httpx.Client() as client:
            return ingest.load(given, scope, client).dataset_version
    landing = Landing(given.lake, given.source, scope, len(fetches))
    for fetch in fetches:
        landing.keep(fetch)
    landing.save(fetched_all=True)
    try:
        return ingest.reparse(given, landing.load).dataset_version
    except Exception as exc:
        # reparse leaves the landing file as it was when the check fails.
        Landing.reopen(given.lake, given.source, landing.load).save(problem=str(exc))
        raise


def open_context(root: Path, source_id: str, receipts: Path) -> Context:
    project = Project.load(root)
    source = load_catalog(project)[source_id]
    made = context(project, source, load_tables(project))
    env = {RECEIPTS_ENV: str(receipts)}
    return Context(made.lake, made.source, made.tables, made.ingest, env)


def evaluate(root: Path, receipts: Path, state: Path, receipt_id: str, route: str = "load") -> dict[str, Any]:
    """One notification. Returns the evaluation record, written once for its key."""
    receipt = read_receipt(receipts, receipt_id)
    given = open_context(root, receipt["source"], receipts)
    binding = binding_for(root, receipt["source"])
    key = {
        "consumer": binding["consumer"],
        "receipt_id": receipt_id,
        "binding_revision": digest(binding),
        "contract_revision": contract_revision(given),
        "load_key": f"{receipt['source']}/{receipt['partition']['as_of']}",
    }
    name = digest(key)
    record = state / "evaluations" / f"{name}.json"
    intent = state / "intents" / f"{name}.json"

    def finish(outcome: str, code: str | None = None, version: str | None = None) -> dict[str, Any]:
        said = {"evaluation_id": name, **key, "outcome": outcome, "reason_code": code}
        said |= {"accepted_version": version, "evaluated_at": datetime.now(UTC).isoformat()}
        # A refusal of the handoff itself may pass later, so it is not the key's last word.
        path = record if outcome != "unavailable" else state / "unavailable" / f"{name}.json"
        atomic_write(path, json.dumps(said, indent=2))
        return said

    with _locked(state / "locks" / name):
        if record.is_file():
            return json.loads(record.read_text(encoding="utf-8"))
        try:
            fetches = resolve(receipts, receipt, given.source.max_bytes)
            if any(p["media_type"] not in binding["media_types"] for p in receipt["parts"]):
                raise Unresolved("media_type")
        except Unresolved as exc:
            return finish("unavailable", exc.code)
        if intent.is_file():
            before = json.loads(intent.read_text(encoding="utf-8"))["landings_before"]
            if found := history(given, receipt, before):
                outcome, what = found
                if outcome == "accepted":
                    return finish(outcome, version=what)
                return finish(outcome, code=what)
        else:
            before = [load for load, _ in landings(given.lake, given.source.id)]
            atomic_write(intent, json.dumps({**key, "landings_before": before}))
        scope = {"period": receipt["partition"]["as_of"], "receipt": receipt_id}
        try:
            version = _ingest(given, scope, fetches, route)
        except ValueError as exc:
            return finish("rejected", reason_code(str(exc)))
        return finish("accepted", version=version)


def drain(root: Path, receipts: Path, state: Path, route: str = "load") -> list[dict[str, Any]]:
    """Every committed receipt in the folder, evaluated if it has not been."""
    names = sorted(path.stem for path in receipts.glob("*.json"))
    return [evaluate(root, receipts, state, name, route) for name in names]
