"""Keeps a project's own keys out of what is saved, written down or sent elsewhere."""

import base64
import html.entities
import re
from collections.abc import Iterable
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, unquote_plus, urlsplit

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


@dataclass(frozen=True)
class Sought:
    """Our keys in every way that a publisher may write them, and how long one of those can be."""

    pattern: re.Pattern[bytes]
    longest: int

    def in_text(self, text: str) -> bool:
        return self.pattern.search(text.encode()) is not None


def _either_case(digits: str) -> bytes:
    return "".join(f"[{d}{d.upper()}]" if d.isalpha() else d for d in digits).encode()


def _written(char: str) -> tuple[bytes, int]:
    """One character as it is, in an address, in JSON or in HTML, with its letters as they are and hex in either case."""
    plain, units = char.encode(), char.encode("utf-16-be").hex()
    named = [name for name, means in html.entities.html5.items() if means == char and name.endswith(";")]
    ways = [
        re.escape(plain),
        b"".join(rb"%(?:25)?(?:25)?" + _either_case(f"{byte:02x}") for byte in plain),
        b"".join(rb"\\\\?u" + _either_case(units[n : n + 4]) for n in range(0, len(units), 4)),
        rb"&#0{0,4}%d;" % ord(char),
        rb"&#[xX]0{0,4}" + _either_case(f"{ord(char):x}") + b";",
        *(b"&" + re.escape(name.encode()) for name in named),
    ]
    ways += [rb"\\\\?\\?" + re.escape(plain)] if char in '"\\/' else []
    ways += [rb"\+"] if char == " " else []
    return b"(?:" + b"|".join(ways) + b")", max(7 * len(plain), 14, *(len(name) + 1 for name in named))


def sought(values: Iterable[str]) -> Sought | None:
    """What to look for in an answer. Of a login in Base64 the words inside are looked for as well."""
    found: set[str] = set()
    for value in values:
        for piece in pieces(value):
            found |= {piece, base64.b64encode(piece.encode()).decode()}
        if value.startswith("Basic "):
            with suppress(ValueError):
                login = base64.b64decode(value.split()[-1], validate=True).decode()
                found |= {word for word in (login, login.partition(":")[2]) if len(word) >= SHORTEST}
    if not found:
        return None
    ways = [[_written(char) for char in one] for one in sorted(found, key=len, reverse=True)]
    return Sought(
        re.compile(b"|".join(b"".join(way for way, _ in one) for one in ways)),
        max(sum(size for _, size in one) for one in ways),
    )


def stands_in(path: Path, wanted: Sought | None, block: int = 2**20) -> bool:
    """Whether a file holds any of them, read in blocks that overlap by the longest."""
    tail = b""
    with path.open("rb") as file:
        while wanted and (chunk := file.read(block)):
            window = tail + chunk
            if wanted.pattern.search(window):
                return True
            tail = window[-wanted.longest :]
    return False


def strip(path: Path, wanted: Sought | None) -> None:
    """Writes [removed] over each. In one piece, and so only for an answer that fits in memory: the engine checks."""
    if wanted:
        path.write_bytes(wanted.pattern.sub(REMOVED, path.read_bytes()))


def clean(url: str, values: Iterable[str], own: Iterable[str], *, home: bool) -> str:
    """An address that a publisher gave, without our key. `own` are the parameters that carry it, and they go only from
    an address of the publisher's own host: on another host the same name can be a part of a signature."""
    values = list(values)
    wanted, any_way = [piece for value in values for piece in pieces(value)], sought(values)
    bare, _, query = url.partition("#")[0].partition("?")

    def holds(text: str) -> bool:
        read = (text, unquote(text), unquote_plus(text))
        return any(piece in one for piece in wanted for one in read) or bool(
            any_way and any_way.in_text(text)
        )

    def ours(pair: str) -> bool:
        return holds(pair) or (home and unquote_plus(pair.partition("=")[0]) in set(own))

    kept = "&".join(pair for pair in query.split("&") if not ours(pair))
    if holds(bare):
        raise Refused(f"{urlsplit(url).hostname} gave an address with our key in its path")
    return f"{bare}?{kept}" if kept else bare
