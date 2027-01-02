"""obstore behind the same small interface."""

from collections.abc import Iterator
from pathlib import Path

import obstore
from obstore.store import LocalStore, MemoryStore


class Obstore:
    def __init__(self, root: Path, memory: bool = False) -> None:
        self.store = MemoryStore() if memory else LocalStore(root)

    def put(self, key: str, chunks: Iterator[bytes], create: bool = False) -> None:
        obstore.put(self.store, key, chunks, mode="create" if create else "overwrite")

    def size(self, key: str) -> int | None:
        try:
            return obstore.head(self.store, key)["size"]
        except FileNotFoundError:
            return None

    def keys(self) -> list[str]:
        return sorted(m["path"] for page in obstore.list(self.store) for m in page)
