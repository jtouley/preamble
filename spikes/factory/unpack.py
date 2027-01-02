"""Opens an archive with limits. What a ZIP says about itself is never believed: its sizes are what really comes out."""

import io
import zipfile
import zlib
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from typing import IO

from .work import Stopped

MEMBERS, CHUNK = 1000, 64 * 1024


@contextmanager
def unpacked(archive: Path, *, at_most: int, within: Path) -> Iterator[list[Path]]:
    """The files in an archive, in a folder that is gone afterwards. All of them, or none."""
    with TemporaryDirectory(dir=within) as held:
        yield list(_written(archive, Path(held), at_most))


def _written(archive: Path, folder: Path, at_most: int) -> Iterator[Path]:
    total = 0
    with zipfile.ZipFile(archive) as opened:
        entries = [e for e in opened.infolist() if not e.is_dir()]
        if len(entries) > MEMBERS:
            raise Stopped("failed", "archive_too_many")
        if any(_unsafe(entry.filename) for entry in entries):
            raise Stopped("failed", "archive_unsafe_name")
        for number, entry in enumerate(entries):
            path = folder / str(number)  # its own name is never used for a path, nor written down
            with path.open("wb") as out:
                for chunk in _inflated(archive, entry):
                    total += len(chunk)
                    if total > at_most:
                        raise Stopped("failed", "archive_too_large")
                    out.write(chunk)
            yield path


def _unsafe(name: str) -> bool:
    name = name.replace("\\", "/")
    return name.startswith("/") or ":" in name.partition("/")[0] or ".." in PurePosixPath(name).parts


def _inflated(archive: Path, entry: zipfile.ZipInfo) -> Iterator[bytes]:
    """The member from its compressed bytes. Python's own reader stops at the size that the archive states, without a
    word, and a member that states too little comes out short. This one reads to the end, and then compares."""
    size = crc = 0
    with archive.open("rb") as file:
        packed = _packed(file, entry)
        for plain in packed if entry.compress_type == zipfile.ZIP_STORED else _deflated(packed):
            size, crc = size + len(plain), zlib.crc32(plain, crc)
            yield plain
    if size != entry.file_size or crc != entry.CRC:
        raise Stopped("failed", "archive_lies", "a file in the archive isn't what the archive says it is")


def _packed(file: IO[bytes], entry: zipfile.ZipInfo) -> Iterator[bytes]:
    file.seek(entry.header_offset)
    head = file.read(30)
    known = entry.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
    if head[:4] != b"PK\x03\x04" or entry.flag_bits & 1 or not known:
        raise Stopped("failed", "archive_unreadable")
    file.seek(int.from_bytes(head[26:28], "little") + int.from_bytes(head[28:30], "little"), io.SEEK_CUR)
    left = entry.compress_size
    while left and (chunk := file.read(min(CHUNK, left))):
        left -= len(chunk)
        yield chunk
    if left:
        raise Stopped("failed", "archive_unreadable")


def _deflated(packed: Iterator[bytes]) -> Iterator[bytes]:
    """At most CHUNK at a time, however much a small piece holds."""
    inflate = zlib.decompressobj(-15)
    try:
        for chunk in packed:
            yield inflate.decompress(chunk, CHUNK)
            while inflate.unconsumed_tail:
                yield inflate.decompress(inflate.unconsumed_tail, CHUNK)
        while plain := inflate.decompress(b"", CHUNK):
            yield plain
    except zlib.error:
        raise Stopped("failed", "archive_unreadable") from None
    if not inflate.eof:
        raise Stopped("failed", "archive_unreadable")
