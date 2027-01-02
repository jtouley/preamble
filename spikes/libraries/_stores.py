"""One small interface over each storage choice: put from an iterator, size, and keys."""

import os
from collections.abc import Iterator
from pathlib import Path

import fsspec

from spikes.libraries._obstore import Obstore


class Plain:
    """pathlib and os.replace, with the fsyncs; `create` publishes with os.link."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def put(self, key: str, chunks: Iterator[bytes], create: bool = False) -> None:
        final = self.root / key
        final.parent.mkdir(parents=True, exist_ok=True)
        part = final.parent / f".{final.name}.{os.getpid()}.{id(chunks)}.part"
        try:
            with part.open("xb") as out:
                for chunk in chunks:
                    out.write(chunk)
                out.flush()
                os.fsync(out.fileno())
            if create:
                os.link(part, final)
            else:
                os.replace(part, final)
            folder = os.open(final.parent, os.O_RDONLY)
            os.fsync(folder)
            os.close(folder)
        finally:
            part.unlink(missing_ok=True)

    def size(self, key: str) -> int | None:
        path = self.root / key
        return path.stat().st_size if path.is_file() else None

    def keys(self) -> list[str]:
        return sorted(str(p.relative_to(self.root)) for p in self.root.rglob("*") if p.is_file())


class Naive(Plain):
    def put(self, key: str, chunks: Iterator[bytes], create: bool = False) -> None:
        with (self.root / key).open("wb") as out:
            for chunk in chunks:
                out.write(chunk)


class Fsspec:
    def __init__(self, root: Path, protocol: str = "file", transaction: bool = False) -> None:
        options = {"auto_mkdir": True} if protocol == "file" else {}
        self.fs = fsspec.filesystem(protocol, **options)
        self.root = str(root) if protocol == "file" else "/spike"
        self.transaction = transaction

    def put(self, key: str, chunks: Iterator[bytes], create: bool = False) -> None:
        path = f"{self.root}/{key}"
        if create:
            return self.fs.pipe_file(path, b"".join(chunks), mode="create")
        if self.transaction:
            with self.fs.transaction:
                return self._write(path, chunks)
        return self._write(path, chunks)

    def _write(self, path: str, chunks: Iterator[bytes]) -> None:
        with self.fs.open(path, "wb") as out:
            for chunk in chunks:
                out.write(chunk)

    def size(self, key: str) -> int | None:
        path = f"{self.root}/{key}"
        return self.fs.size(path) if self.fs.exists(path) else None

    def keys(self) -> list[str]:
        return sorted(p.split(self.root, 1)[1].lstrip("/") for p in self.fs.find(self.root))


class FsspecExclusive(Fsspec):
    """Put if absent through open(mode="xb") instead of pipe_file."""

    def put(self, key: str, chunks: Iterator[bytes], create: bool = False) -> None:
        path = f"{self.root}/{key}"
        self.fs.makedirs(path.rsplit("/", 1)[0], exist_ok=True)
        with self.fs.open(path, "xb" if create else "wb") as out:
            for chunk in chunks:
                out.write(chunk)


LOCAL = {
    "open() in place (control)": Naive,
    "pathlib + os.replace": Plain,
    "fsspec local": Fsspec,
    "fsspec local, open('xb')": FsspecExclusive,
    "fsspec local, in a transaction": lambda root: Fsspec(root, transaction=True),
    "obstore LocalStore": Obstore,
}
MEMORY = {
    "fsspec memory": lambda root: Fsspec(root, "memory"),
    "obstore MemoryStore": lambda root: Obstore(root, memory=True),
}
EVERY = {**LOCAL, **MEMORY}
