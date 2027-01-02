"""Covenant as the consumer, as it is today. Only `proposed.load_fetches` isn't in it: the one function it would gain."""

from pathlib import Path
from typing import Any

from covenant.lake import store
from covenant.lake.landing import landings
from covenant.lake.sources import refuse_barred
from covenant.lake.store import RawFetch

from spikes.handoff import bridge
from spikes.handoff.proposed import load_fetches

from .handover import Doc, Rejected, Verified


class Covenant:
    name = "covenant"
    stores = True
    deletes = False  # it has no way to delete an accepted or a landed file

    def __init__(self, root: Path, binding: Doc) -> None:
        self.given = bridge.open_context(root, binding["source"], root)
        if binding["contract_ref"] not in {str(t.contract["id"]) for t in self.given.tables}:
            raise LookupError(f"{binding['contract_ref']} is no contract of {binding['source']}")
        refuse_barred([self.given.source])
        # `judged: true` checks every rule of the contract before it accepts. Without it only the form is checked.
        self.assurance = "validated" if self.given.source.judged else "loaded"
        self.max_bytes = self.given.source.max_bytes

    def contract_revision(self) -> str:
        return bridge.contract_revision(self.given)

    def marks(self) -> list[str]:
        return [load for load, _ in landings(self.given.lake, self.given.source.id)]

    def found(self, receipt: Doc, load_key: str, marks: list[str]) -> tuple[str, str] | None:
        return bridge.history(self.given, receipt, marks)

    def take(self, receipt: Doc, load_key: str, parts: list[Verified]) -> str:
        # Covenant's RawFetch holds the bytes themselves, so here the whole set is in memory, as with its own fetcher.
        fetches = [RawFetch(p.url, p.path.read_bytes(), p.sha256, p.retrieved_at) for p in parts]
        try:
            scope: dict[str, Any] = {"period": load_key, "receipt": receipt["receipt_id"]}
            return str(load_fetches(self.given, scope, fetches).dataset_version)
        except ValueError as exc:
            raise Rejected(bridge.reason_code(str(exc))) from None

    def forget(self, receipt: Doc) -> bool:
        return False

    def served(self) -> dict[str, str]:
        """What a build reads: period -> version."""
        return {
            e.period: e.dataset_version
            for e in store.newest_per_period(self.given.lake, self.given.source.id)
        }
