"""A second consumer: another device that has a copy of the folder, and neither Covenant nor Preamble.

It keeps files in a folder of its own and refuses an empty one. What matters is that it speaks the same handshake.
"""

import json
from pathlib import Path

from .handshake import Part, Receipt, Rejected, write


class Device:
    def __init__(self, folder: Path, media_types: list[str], max_bytes: int = 10**8) -> None:
        self.folder, self.media_types, self.max_bytes = folder, media_types, max_bytes

    def _index(self, receipt: Receipt) -> Path:
        return self.folder / f"{receipt['receipt_id']}.index.json"

    def key(self, receipt: Receipt) -> dict[str, str]:
        return {"consumer": "device", "receipt_id": receipt["receipt_id"], "contract_revision": "not-empty-1"}

    def marks(self) -> list[str]:
        return []

    def found(self, receipt: Receipt, marks: list[str]) -> tuple[str, str] | None:
        return ("accepted", receipt["receipt_id"]) if self._index(receipt).is_file() else None

    def take(self, receipt: Receipt, parts: list[Part]) -> str:
        if not all(part.content.strip() for part in parts):
            raise Rejected("empty_file")
        if "/" in str(receipt["source"]):  # it becomes part of a file's name
            raise Rejected("unsafe_name")
        self.folder.mkdir(parents=True, exist_ok=True)
        names = [f"{receipt['source']}-{receipt['receipt_id']}-{n}" for n, _ in enumerate(parts, 1)]
        for name, part in zip(names, parts, strict=True):
            (self.folder / name).write_bytes(part.content)
        write(self._index(receipt), {"files": names})  # last, so that a crash leaves nothing that counts
        return str(receipt["receipt_id"])

    def forget(self, receipt: Receipt) -> bool:
        if self._index(receipt).is_file():
            for name in json.loads(self._index(receipt).read_text())["files"]:
                (self.folder / name).unlink(missing_ok=True)
            self._index(receipt).unlink()
        return True
