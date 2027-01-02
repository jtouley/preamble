"""Keeps a project's own keys out of what is saved, written down or sent elsewhere."""

import base64
import html
import json
from collections.abc import Iterable
from pathlib import Path
from urllib.parse import quote, quote_plus, unquote, unquote_plus, urlsplit

from .model import Refused

SHORTEST = 8  # a shorter piece can't be told from ordinary text when a publisher repeats it
REMOVED = b"[removed]"


def pieces(value: str) -> set[str]:
    """`Bearer abc...` is a secret, and so is `abc...` alone, which is what publishers repeat."""
    words = value.split()
    return {value, words[-1]} if words else set()


def checked(name: str, value: str | None) -> str:
    if not value or not value.strip():
        raise Refused(f"{name} is not set")
    if value != value.strip() or any(ord(c) < 32 for c in value):
        raise Refused(f"{name} has a space or line end round it")
    if min(map(len, pieces(value))) < SHORTEST:
        raise Refused(
            f"{name} holds a key under {SHORTEST} characters, which couldn't be found again in an answer"
        )
    return value


def forms(values: Iterable[str]) -> list[bytes]:
    """Every way a publisher may write one: as it is, in an address, in JSON, in HTML, and for Basic login."""
    found = set()
    for value in values:
        for piece in pieces(value):
            inner = json.dumps(piece)[1:-1]
            found |= {
                piece,
                quote(piece, safe=""),
                quote(piece, safe="").lower(),
                quote(piece),
                quote_plus(piece),
            }
            found |= {
                inner,
                inner.replace("/", "\\/"),
                html.escape(piece),
                base64.b64encode(piece.encode()).decode(),
            }
    return sorted((form.encode() for form in found), key=len, reverse=True)


def stands_in(path: Path, wanted: list[bytes], block: int = 2**20) -> bool:
    """Whether a file holds any of them, read in blocks that overlap by the longest."""
    if not wanted:
        return False
    tail, keep = b"", max(map(len, wanted)) - 1
    with path.open("rb") as file:
        while chunk := file.read(block):
            window = tail + chunk
            if any(form in window for form in wanted):
                return True
            tail = window[-keep:] if keep else b""
    return False


def strip(path: Path, wanted: list[bytes]) -> None:
    """Writes [removed] over each. In one piece, and so only for an answer that fits in memory: the engine checks."""
    said = path.read_bytes()
    for form in wanted:
        said = said.replace(form, REMOVED)
    path.write_bytes(said)


def clean(url: str, values: Iterable[str], own: Iterable[str], *, home: bool) -> str:
    """An address that a publisher gave, without our key. `own` are the parameters that carry it, and they go only from
    an address of the publisher's own host: on another host the same name can be a part of a signature."""
    wanted = [piece for value in values for piece in pieces(value)]
    bare, _, query = url.partition("#")[0].partition("?")

    def holds(text: str) -> bool:
        return any(piece in read for piece in wanted for read in (text, unquote(text), unquote_plus(text)))

    def ours(pair: str) -> bool:
        return holds(pair) or (home and unquote_plus(pair.partition("=")[0]) in set(own))

    kept = "&".join(pair for pair in query.split("&") if not ours(pair))
    if holds(bare):
        raise Refused(f"{urlsplit(url).hostname} gave an address with our key in its path")
    return f"{bare}?{kept}" if kept else bare
