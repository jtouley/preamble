"""The bridge between receipts and a consumer. It belongs to the project, and knows Preamble by its documents alone.

It imports nothing of Preamble's. Receipts come from anything with the four methods of `Receipts`, and are checked with
the published schema file. Its own notes (agreements, intents, evaluations) are in a state of its own.

    state of a load           who writes it          its key, so that a second try changes nothing
    job, receipt              Preamble               project, source, partition, run
    agreement                 the bridge, before     source, partition, binding_revision, contract_revision
    intent                    the bridge, before     evaluation_id
    accepted version          the consumer           its own. Found again through the intent after a crash
    evaluation                the bridge, after      consumer, receipt, binding_revision, contract_revision, load_key
    request to fetch again    the project            its own number, and the first job of the line
"""

import hashlib
import json
import os
import shutil
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Protocol

from jsonschema import Draft202012Validator

Doc = dict[str, Any]
SCHEMAS = Path(__file__).parents[1] / "factory" / "schemas"
AGAIN = ("part_missing", "part_corrupt")
CHUNK = 2**20


def _in_order(mark: Any) -> tuple[bool, Any]:
    """Marks as Preamble orders them: numbers as numbers, also where they're text, and the rest as text."""
    number = isinstance(mark, int | float) or str(mark).isdecimal()
    return not number, (float(mark) if isinstance(mark, float) else int(mark)) if number else str(mark)


class Receipts(Protocol):
    def get(self, receipt: str) -> Doc | None: ...
    def all(self) -> list[str]: ...
    def gone(self, receipt: str) -> bool: ...
    def path(self, ref: str) -> Path | None: ...


class Unresolved(Exception):
    """The handover itself failed, before the consumer saw anything."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class Rejected(Exception):
    """The consumer said no. `reason` is from its list, and its own words stay with it."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class Verified:
    """One part: counted, hashed, and on this disk. There is no content in it, so a large one costs no memory."""

    path: Path
    url: str
    sha256: str
    retrieved_at: datetime


class Consumer(Protocol):
    name: str
    stores: bool  # keeps a copy of its own
    deletes: bool  # can delete it again
    assurance: str  # the most that an `accepted` of this source means: received, loaded or validated
    max_bytes: int

    def contract_revision(self) -> str: ...
    def marks(self) -> list[str]: ...
    def found(self, receipt: Doc, load_key: str, marks: list[str]) -> tuple[str, str] | None: ...
    def take(self, receipt: Doc, load_key: str, parts: list[Verified]) -> str: ...
    def forget(self, receipt: Doc) -> bool: ...


def digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def checked(name: str, said: Any) -> Doc:
    """A document that its published schema accepts. A later version is refused, and a later field is passed over."""
    schema = json.loads((SCHEMAS / f"{name}.v1.json").read_text())
    if not isinstance(said, dict) or said.get("version") != 1:
        raise Unresolved(f"{name}_version")
    if not Draft202012Validator(schema).is_valid(said):
        raise Unresolved(f"{name}_malformed")
    if name == "receipt" and [p["ordinal"] for p in said["parts"]] != list(range(1, said["completion"]["part_count"] + 1)):  # fmt: skip
        raise Unresolved("receipt_malformed")  # the one rule that JSON Schema can't hold
    return said


@contextmanager
def staged(
    receipts: Receipts, receipt: Doc, *, each: int, together: int, within: Path
) -> Iterator[list[Verified]]:
    """Every part in order, each checked while it's copied, or nothing. A consumer never sees half a set."""
    parts = sorted(receipt["parts"], key=lambda part: part["ordinal"])
    if [p["ordinal"] for p in parts] != list(range(1, receipt["completion"]["part_count"] + 1)):
        raise Unresolved("part_missing")
    within.mkdir(parents=True, exist_ok=True)
    for left in within.glob(
        "*-*"
    ):  # a process that was killed couldn't tidy up. Its number stands in the name
        if not Path(f"/proc/{left.name.partition('-')[0]}").exists():
            shutil.rmtree(left, ignore_errors=True)
    with TemporaryDirectory(dir=within, prefix=f"{os.getpid()}-") as held:
        left, found = together, []
        for part in parts:
            target = Path(held) / str(part["ordinal"])
            left -= _copied(receipts, part, target, min(each, left))
            found.append(
                Verified(target, part["url"], part["sha256"], datetime.fromisoformat(part["retrieved_at"]))
            )
        yield found


def _copied(receipts: Receipts, part: Doc, target: Path, at_most: int) -> int:
    """The size of one part, once its copy is known to be what the receipt says. What is read counts towards the limit,
    and not what the receipt says of it."""
    source = receipts.path(part["object_ref"]) if part["object_ref"] else None
    if source is None:
        raise Unresolved("part_missing" if part["object_ref"] else "no_copy_was_kept")
    size, seen = 0, hashlib.sha256()
    with source.open("rb") as file, target.open("wb") as out:
        while chunk := file.read(CHUNK):
            size += len(chunk)
            if size > at_most:
                raise Unresolved("part_too_large")
            seen.update(chunk)
            out.write(chunk)
    if size != part["byte_length"] or seen.hexdigest() != part["sha256"]:
        raise Unresolved("part_corrupt")
    os.chmod(target, 0o400)
    return size


RANK = ("received", "loaded", "validated")


class Bridge:
    def __init__(self, binding: Doc, consumer: Consumer, receipts: Receipts, state: Any, disk: Path, now: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:  # fmt: skip
        self.binding, self.consumer, self.receipts, self.state = binding, consumer, receipts, state
        self.disk, self.now = disk, now
        self.revision = digest(binding)

    # --- before anything is fetched ---

    def agree(self, plan: Doc) -> Doc:
        """Whether this consumer can take what this plan will bring. Raises before a request or a payment."""
        said, settings = self.binding, plan["settings"]
        problems = {
            "another_source": plan["source"] != said["source"],
            "stays_on_this_machine": settings["stays"] == "machine" and not said.get("same_machine"),
            "partition_differs": sorted(said["partition_by"]) != sorted(plan["partition"]),
            "media_type": plan["format"] == "json" and "application/json" not in said["media_types"],
            "assurance_too_low": RANK.index(self.consumer.assurance) < RANK.index(said["assurance"]),
            "no_copy_may_be_kept": settings["keep"] == "fingerprint" and self.consumer.stores,
            "cannot_delete": bool(settings["keep_days"]) and self.consumer.stores and not self.consumer.deletes and not said.get("outlives"),
            "must_be_deleted": self._would_outlive(settings),  # whatever `outlives` says
            "larger_than_it_takes": settings["max_bytes"] > self.consumer.max_bytes,
        }  # fmt: skip
        try:
            contract = self.consumer.contract_revision()
        except (LookupError, ValueError, OSError):
            contract, problems["no_contract"] = "", True
        if found := [name for name, is_so in problems.items() if is_so]:
            raise Unresolved(found[0])
        agreed = {"plan_digest": plan["digest"], "binding_revision": self.revision, "contract_revision": contract,
                  "load_key": self.load_key(plan["partition"])}  # fmt: skip
        self.state.change([], lambda _: {f"agreement/{digest(agreed)}": agreed})
        return agreed

    def _would_outlive(self, said: Mapping[str, Any]) -> bool:
        return said["deletion"] == "every_copy" and self.consumer.stores and not self.consumer.deletes

    def load_key(self, partition: Mapping[str, str]) -> str:
        return ".".join(partition[name] for name in self.binding["partition_by"])

    # --- after ---

    def evaluate(self, name: str) -> Doc:
        """The consumer's answer to one receipt. Asked for again, it's the same answer and not a second load."""
        receipt = checked("receipt", self.receipts.get(name))
        load_key, contract = self.load_key(receipt["partition"]), self.consumer.contract_revision()
        key = {"consumer": self.consumer.name, "receipt": name, "binding_revision": self.revision,
               "contract_revision": contract, "load_key": load_key}  # fmt: skip
        ident = digest(key)
        if held := self.state.read(f"evaluation/{ident}"):
            return dict(held)

        def say(outcome: str, **more: Any) -> Doc:
            said = {"version": 1, "evaluation_id": ident, **key, "asked": "load", "outcome": outcome, "assurance": None,
                    "reason": None, "accepted_version": None, "evaluated_at": self.now().isoformat(), **more}  # fmt: skip
            # What could not be handed over may be handed over later, so it isn't the last word for this key.
            place = "unavailable" if outcome == "unavailable" else "evaluation"
            return dict(self.state.change([f"{place}/{ident}"], lambda had: {f"{place}/{ident}": checked("evaluation", (had[f"{place}/{ident}"] if place == "evaluation" else None) or said)})[f"{place}/{ident}"])  # fmt: skip

        try:
            self._may(receipt)
            with staged(self.receipts, receipt, each=self.consumer.max_bytes, together=4 * self.consumer.max_bytes, within=self.disk) as parts:  # fmt: skip
                return self._asked(receipt, load_key, ident, parts, say)
        except Unresolved as exc:
            return say("unavailable", reason=exc.reason)

    def _asked(
        self, receipt: Doc, load_key: str, ident: str, parts: list[Verified], say: Callable[..., Doc]
    ) -> Doc:
        intent = self.state.read(f"intent/{ident}")
        settled = self.consumer.found(receipt, load_key, intent["marks"]) if intent else None
        if intent is None:
            marks = self.consumer.marks()
            self.state.change([], lambda _: {f"intent/{ident}": {"marks": marks}})
        try:
            outcome, what = settled or ("accepted", self.consumer.take(receipt, load_key, parts))
        except Rejected as exc:
            outcome, what = "rejected", exc.reason
        if outcome == "accepted":
            return say("accepted", accepted_version=what, assurance=self.consumer.assurance)
        return say("rejected", reason=what, assurance="received")

    def _may(self, receipt: Doc) -> None:
        over = receipt["expires_at"] and datetime.fromisoformat(receipt["expires_at"]) <= self.now()
        if over or self.receipts.gone(receipt["receipt_id"]):
            raise Unresolved("receipt_expired")
        if self._would_outlive(receipt):
            raise Unresolved("must_be_deleted")  # also where a person said so after the agreement
        if set(receipt["partition"]) != set(self.binding["partition_by"]):
            raise Unresolved("partition_differs")
        if any(part["media_type"] not in self.binding["media_types"] for part in receipt["parts"]):
            raise Unresolved("media_type")
        if self.binding.get("in_order") and self._before(receipt):
            raise Unresolved("waits_for_earlier")

    def _before(self, receipt: Doc) -> list[str]:
        """Receipts of an earlier stretch that nobody has accepted yet."""
        since = (receipt["range"] or {}).get("since")
        return [r["receipt_id"] for r in self._ours() if since is not None and r["range"] and _in_order(r["range"]["until"]) <= _in_order(since)
                and r["receipt_id"] != receipt["receipt_id"] and not self._accepted(r["receipt_id"])]  # fmt: skip

    def _ours(self) -> list[Doc]:
        every = [
            r
            for name in self.receipts.all()
            if (r := self.receipts.get(name)) and r["source"] == self.binding["source"]
        ]
        replaced = {r["follows"]["receipt"] for r in every if r["follows"]}  # fetched again, whole
        every = [r for r in every if r["receipt_id"] not in replaced]
        # Of two from the same moment the one that nobody accepted counts as the newer, so that it can't be overlooked.
        return sorted(every, key=lambda r: (r["acquired_at"], not self._accepted(r["receipt_id"])))

    def _accepted(self, receipt: str) -> Doc | None:
        for name in self.state.names("evaluation/"):
            said = self.state.read(name)
            if said["receipt"] == receipt and said["outcome"] == "accepted":
                return dict(said)
        return None

    def gaps(self) -> list[Doc]:
        """Each period whose newest files nobody has accepted, until somebody does. A later period that went well
        hides none of them, and neither does the end of the files."""
        newest: dict[str, Doc] = {}
        served: dict[str, str] = {}
        for receipt in self._ours():
            load_key = self.load_key(receipt["partition"])
            newest[load_key] = receipt
            if said := self._accepted(receipt["receipt_id"]):
                served[load_key] = said["accepted_version"]
        return [
            self._gap(k, r, served.get(k)) for k, r in newest.items() if not self._accepted(r["receipt_id"])
        ]

    def _gap(self, load_key: str, receipt: Doc, served: str | None) -> Doc:
        name, said = receipt["receipt_id"], None
        for place in ("unavailable/", "evaluation/"):
            for key in self.state.names(place):
                found = self.state.read(key)
                if found["receipt"] == name and found["asked"] == "load" and (said is None or found["evaluated_at"] > said["evaluated_at"]):  # fmt: skip
                    said = found
        over = self.receipts.gone(name) or (receipt["expires_at"] and datetime.fromisoformat(receipt["expires_at"]) <= self.now())  # fmt: skip
        return {"load_key": load_key, "receipt": name, "why": said["reason"] if said else "not_evaluated",
                "can_be_replayed": not over, "until": receipt["expires_at"], "still_served": served}  # fmt: skip

    def request_again(self, evaluation: Doc, number: str, authorized_by: str) -> Doc:
        """What the project gives to `run` to have a lost part fetched again. A consumer's no is no reason."""
        if evaluation["outcome"] != "unavailable" or evaluation["reason"] not in AGAIN:
            raise Unresolved("no_reason_to_ask_again")
        return {"request": number, "receipt": evaluation["receipt"], "evaluation": evaluation["evaluation_id"],
                "reason": evaluation["reason"], "authorized_by": authorized_by}  # fmt: skip

    def expire(self, name: str) -> Doc:
        """Asks the consumer to delete its copy, and writes down what it says. It may say that it can't."""
        receipt = checked("receipt", self.receipts.get(name))
        gone = self.consumer.forget(receipt)
        key = {"consumer": self.consumer.name, "receipt": name, "binding_revision": self.revision,
               "contract_revision": self.consumer.contract_revision(), "load_key": self.load_key(receipt["partition"])}  # fmt: skip
        said = {"version": 1, "evaluation_id": digest([key, "delete"]), **key, "asked": "delete", "assurance": None,
                "outcome": "deleted" if gone else "kept", "reason": None if gone else "consumer_cannot_delete",
                "accepted_version": None, "evaluated_at": self.now().isoformat()}  # fmt: skip
        self.state.change([], lambda _: {f"evaluation/{said['evaluation_id']}": checked("evaluation", said)})
        if not gone and receipt["deletion"] == "every_copy":
            raise Unresolved("not_deleted")  # it's written down, and somebody has to look
        return said
