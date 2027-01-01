"""Covenant as a consumer of Preamble's receipts: what the handshake (handshake.py) asks, answered from Covenant's files.

Covenant is not changed. The adapter type `preamble_receipt` resolves a receipt and never calls the network getter.
Three ways into the lake are measured:

    load      Covenant's ingest.load, which calls `pages` and then the check
    land      save the parts with Landing.keep, then check them with ingest.reparse
    proposed  the one function that Covenant would gain (proposed.py)
"""

import hashlib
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
from covenant.lake.store import RawFetch
from covenant.project import Project

from spikes.handoff import handshake
from spikes.handoff.handshake import Part, Receipt, Rejected, Unresolved, digest, read_receipt
from spikes.handoff.proposed import load_fetches

RECEIPTS_ENV = "PREAMBLE_RECEIPTS"  # a folder of <receipt_id>.json beside an objects/ folder


def fetches_of(parts: list[Part]) -> list[RawFetch]:
    return [RawFetch(p.url, p.content, p.sha256, p.retrieved_at) for p in parts]


class ReceiptConfig(Format):
    """The source's `source:` block: only how its files are read."""


def _pages(given: Context, scope: Scope, _get: Get) -> list[RawFetch]:
    folder = Path(given.env[RECEIPTS_ENV])
    return fetches_of(
        handshake.resolve(folder, read_receipt(folder, scope["receipt"]), given.source.max_bytes)
    )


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
    if route == "proposed":
        return load_fetches(given, scope, fetches).dataset_version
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
        # reparse leaves the landing file as it was when the check fails. Covenant refuses with a ValueError, and
        # anything else, such as a full disk, says nothing about the data.
        why = str(exc) if isinstance(exc, ValueError) else f"interrupted: {exc}"
        Landing.reopen(given.lake, given.source, landing.load).save(problem=why)
        raise


def open_context(root: Path, source_id: str, receipts: Path) -> Context:
    project = Project.load(root)
    source = load_catalog(project)[source_id]
    made = context(project, source, load_tables(project))
    env = {RECEIPTS_ENV: str(receipts)}
    return Context(made.lake, made.source, made.tables, made.ingest, env)


class Covenant:
    """One source of one project, as a consumer."""

    def __init__(self, root: Path, receipts: Path, source_id: str, route: str) -> None:
        self.given, self.route = open_context(root, source_id, receipts), route
        self.binding = binding_for(root, source_id)
        self.media_types: list[str] = self.binding["media_types"]
        self.max_bytes: int = self.given.source.max_bytes

    def key(self, receipt: Receipt) -> dict[str, str]:
        return {
            "consumer": self.binding["consumer"],
            "receipt_id": receipt["receipt_id"],
            "binding_revision": digest(self.binding),
            "contract_revision": contract_revision(self.given),
            "load_key": f"{receipt['source']}/{receipt['partition']['as_of']}",
        }

    def marks(self) -> list[str]:
        return [load for load, _ in landings(self.given.lake, self.given.source.id)]

    def found(self, receipt: Receipt, marks: list[str]) -> tuple[str, str] | None:
        return history(self.given, receipt, marks)

    def take(self, receipt: Receipt, parts: list[Part]) -> str:
        scope = {"period": receipt["partition"]["as_of"], "receipt": receipt["receipt_id"]}
        try:
            return _ingest(self.given, scope, fetches_of(parts), self.route)
        except ValueError as exc:
            raise Rejected(reason_code(str(exc))) from exc

    def forget(self, receipt: Receipt) -> bool:
        return False  # Covenant has no way to delete an accepted file


def evaluate(root: Path, receipts: Path, state: Path, receipt_id: str, route: str = "load") -> dict[str, Any]:
    receipt = read_receipt(receipts, receipt_id)
    return handshake.evaluate(Covenant(root, receipts, receipt["source"], route), receipts, state, receipt)


def drain(root: Path, receipts: Path, state: Path, route: str = "load") -> list[dict[str, Any]]:
    """Every committed receipt in the folder, evaluated if it has not been. One that can't be read stops no other."""
    said = []
    for name in sorted(path.stem for path in receipts.glob("*.json")):
        try:
            said.append(evaluate(root, receipts, state, name, route))
        except (Unresolved, KeyError) as exc:
            code = exc.code if isinstance(exc, Unresolved) else "no_such_source"
            at = datetime.now(UTC).isoformat()
            failed = {"receipt_id": name, "outcome": "unavailable", "reason_code": code, "evaluated_at": at}
            said.append(handshake.write(state / "unavailable" / f"receipt-{name}.json", failed))
    return said
