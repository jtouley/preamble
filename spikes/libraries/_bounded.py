"""A user-picked ZIP read with limits: names checked first, decoded bytes counted as they come."""

import zipfile
from collections.abc import Iterator
from pathlib import PurePosixPath

MEMBERS, TOTAL, CHUNK = 100, 16 * 1024 * 1024, 64 * 1024


class Refused(Exception):
    pass


def members(source: str) -> Iterator[tuple[str, bytes]]:
    """(name, chunk) for every member. Nothing is written to disk."""
    total = 0
    with zipfile.ZipFile(source) as archive:
        entries = archive.infolist()
        if len(entries) > MEMBERS:
            raise Refused(f"{len(entries)} members")
        for entry in entries:
            name = entry.filename.replace("\\", "/")
            if name.startswith("/") or ".." in PurePosixPath(name).parts:
                raise Refused(f"unsafe name {name!r}")
        for entry in entries:
            with archive.open(entry) as held:
                while chunk := held.read(CHUNK):
                    total += len(chunk)
                    if total > TOTAL:
                        raise Refused(f"more than {TOTAL} bytes once unpacked")
                    yield entry.filename, chunk
