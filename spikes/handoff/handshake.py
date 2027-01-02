"""The handshake between Preamble and any consumer. It names no consumer, and needs only the standard library.

Preamble's side is a folder: one receipt for each run, which is the manifest of its files, beside `objects/`. The
folder can be copied to another machine, because a receipt names its files by their place in it and their hash.

A consumer answers with records in a folder of its own, and never writes in Preamble's:

    intents/      written before anything is taken in, so a crash can be settled
    evaluations/  accepted or rejected, once for each receipt and revision of the consumer's rules
    unavailable/  the handoff itself failed, and may pass later
    expiries/     what became of the consumer's copy when the receipt ran out: forgotten, or kept
"""

import fcntl
import hashlib
import json
import os
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

Receipt = dict[str, Any]


class Unresolved(ValueError):
    """A receipt that must not reach a consumer. `code` is safe to record."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class Rejected(Exception):
    """The consumer's own rules refused the contents. Anything else that it raises is a fault, and is tried again."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Part:
    url: str
    content: bytes
    sha256: str
    retrieved_at: datetime


class Consumer(Protocol):
    """What a consumer has to answer. Covenant is one, and `device.py` is another."""

    media_types: list[str]
    max_bytes: int

    def key(self, receipt: Receipt) -> dict[str, str]:
        """Who is asking, and under which revision of its rules. A new revision is a new question."""

    def marks(self) -> list[str]:
        """What it holds before taking a receipt in, so that a crash can be settled."""

    def found(self, receipt: Receipt, marks: list[str]) -> tuple[str, str] | None:
        """What came of a receipt since those marks: (`accepted`, version) or (`rejected`, code), or None."""

    def take(self, receipt: Receipt, parts: list[Part]) -> str:
        """Take every part in and return its version, or raise Rejected."""

    def forget(self, receipt: Receipt) -> bool:
        """Delete its copy, or say that it can't."""


def digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def write(path: Path, said: dict[str, Any]) -> dict[str, Any]:
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_name(f".{uuid.uuid4().hex}")
    staged.write_text(json.dumps(said, indent=2), encoding="utf-8")
    os.replace(staged, path)
    return said


def read_receipt(folder: Path, receipt_id: str) -> Receipt:
    try:
        receipt = json.loads((folder / f"{receipt_id}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise Unresolved("receipt_unreadable") from None
    if not isinstance(receipt, dict) or receipt.get("schema_version") != 1:
        raise Unresolved("receipt_unsupported")
    if receipt.get("receipt_id") != receipt_id:
        raise Unresolved("receipt_unsupported")
    return receipt


def expired(receipt: Receipt) -> bool:
    return receipt["expires_at"] is not None and datetime.fromisoformat(
        receipt["expires_at"]
    ) <= datetime.now(UTC)


def resolve(folder: Path, receipt: Receipt, max_bytes: int) -> list[Part]:
    """Every part in order, whole and unchanged, or nothing."""
    if expired(receipt):
        raise Unresolved("receipt_expired")
    parts = sorted(receipt["parts"], key=lambda part: part["ordinal"])
    wanted = receipt["completion"]["part_count"]
    if not parts or [p["ordinal"] for p in parts] != list(range(1, wanted + 1)):
        raise Unresolved("part_missing")
    found = []
    for part in parts:
        path = (folder / part["object_ref"]).resolve()
        if not path.is_relative_to(folder.resolve()) or not path.is_file():
            raise Unresolved("part_missing")
        content = path.read_bytes()
        if len(content) != part["byte_length"]:
            raise Unresolved("part_length_mismatch")
        if hashlib.sha256(content).hexdigest() != part["sha256"]:
            raise Unresolved("part_hash_mismatch")
        if len(content) > max_bytes:
            raise Unresolved("part_too_large")
        found.append(Part(part["url"], content, part["sha256"], datetime.fromisoformat(part["retrieved_at"])))
    return found


@contextmanager
def _locked(path: Path) -> Iterator[None]:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def evaluate(consumer: Consumer, receipts: Path, state: Path, receipt: Receipt) -> dict[str, Any]:
    """One notification. Returns the evaluation record, written once for its key."""
    key = consumer.key(receipt)
    name = digest(key)
    record, intent = state / "evaluations" / f"{name}.json", state / "intents" / f"{name}.json"

    def finish(outcome: str, code: str | None = None, version: str | None = None) -> dict[str, Any]:
        said = {"evaluation_id": name, **key, "outcome": outcome, "reason_code": code}
        said |= {"accepted_version": version, "evaluated_at": datetime.now(UTC).isoformat()}
        # A refusal of the handoff itself may pass later, so it is not the key's last word.
        return write(record if outcome != "unavailable" else state / "unavailable" / record.name, said)

    with _locked(state / "locks" / name):
        if record.is_file():
            return dict(json.loads(record.read_text(encoding="utf-8")))
        try:
            parts = resolve(receipts, receipt, consumer.max_bytes)
            if any(p["media_type"] not in consumer.media_types for p in receipt["parts"]):
                raise Unresolved("media_type")
        except Unresolved as exc:
            return finish("unavailable", exc.code)
        if intent.is_file():
            marks = json.loads(intent.read_text(encoding="utf-8"))["marks"]
            if settled := consumer.found(receipt, marks):
                outcome, what = settled
                return finish(outcome, **{"version" if outcome == "accepted" else "code": what})
        else:
            write(intent, {**key, "marks": consumer.marks()})
        try:
            return finish("accepted", version=consumer.take(receipt, parts))
        except Rejected as exc:
            return finish("rejected", exc.code)


def expire(consumer: Consumer, state: Path, receipt: Receipt) -> dict[str, Any] | None:
    """Once a receipt has run out, ask the consumer to let go of its copy, and write down what it says."""
    if not expired(receipt):
        return None
    name = digest(consumer.key(receipt))
    outcome = "forgotten" if consumer.forget(receipt) else "kept"
    said = {
        "receipt_id": receipt["receipt_id"],
        "outcome": outcome,
        "answered_at": datetime.now(UTC).isoformat(),
    }
    return write(state / "expiries" / f"{name}.json", said)
