"""The comparison: a receipt in about 30 lines of pydantic."""

import hashlib
from pathlib import Path

from pydantic import BaseModel, ConfigDict


class Source(BaseModel):
    title: str
    path: str


class Receipt(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str
    bytes: int
    sha256: str
    sources: list[Source]
    licenses: list[str]
    custom: dict[str, str] = {}


def sha256(path: Path) -> str:
    with path.open("rb") as held:
        return hashlib.file_digest(held, "sha256").hexdigest()


def write(payload: Path, sources: list[Source], licenses: list[str], custom: dict) -> Path:
    receipt = Receipt(path=payload.name, bytes=payload.stat().st_size, sha256=sha256(payload),
                      sources=sources, licenses=licenses, custom=custom)  # fmt: skip
    out = payload.with_name(payload.name + ".receipt.json")
    out.write_text(receipt.model_dump_json(indent=1))
    return out


def verify(receipt_path: Path) -> bool:
    receipt = Receipt.model_validate_json(receipt_path.read_bytes())
    payload = receipt_path.parent / receipt.path
    return payload.stat().st_size == receipt.bytes and sha256(payload) == receipt.sha256
