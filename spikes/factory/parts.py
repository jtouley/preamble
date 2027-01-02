"""The six places where a source can differ by code, and the parts that come with Preamble.

A part is a small class whose fields are its settings. It is given what was configured and what has arrived, and answers
with data. **It is never given a connection or the value of a secret.** What to ask next is a proposal (`Ask`), and the
engine alone decides whether it's sent. So a part can be wrong, and can't be a way round the rules.

A project's own part is registered by its package, with an ID and a version. YAML picks it by ID and can't name a module.
"""

import json
import re
import sys
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, ClassVar, Literal, Protocol
from urllib.parse import quote, urlencode, urljoin, urlsplit

from pydantic import BaseModel, ConfigDict, Field


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


@dataclass(frozen=True)
class Ask:
    """What a part would like to have sent. `keep` is False for a step on the way, such as asking if a file is ready."""

    url: str
    method: Literal["GET", "POST"] = "GET"
    body: Any = None  # sent as JSON
    wait_s: float = 0
    keep: bool = True


@dataclass(frozen=True)
class Page:
    """An answer that has arrived whole. Only these headers are passed on, since a cookie is a secret too."""

    HEADERS: ClassVar = ("content-type", "etag", "last-modified", "link")
    url: str
    path: Path
    headers: Mapping[str, str] = field(default_factory=dict)

    def json(self) -> Any:
        return json.loads(self.path.read_bytes())


class Request(Protocol):
    """Builds the first request of a partition, from the parameters and from how far the last read got."""

    def first(self, parameters: Mapping[str, str], since: Mapping[str, str]) -> Ask: ...


class Pages(Protocol):
    """Says what comes after a page, or None after the last. `place` is its own note, kept in the checkpoint."""

    def after(self, page: Page, first: Ask, place: Any) -> tuple[Ask, Any] | None: ...


class Discovery(Protocol):
    """Reads the parameters of many partitions from the kept pages of another source's receipt."""

    source: str

    def targets(self, pages: Sequence[Page]) -> list[dict[str, str]]: ...


class Incremental(Protocol):
    """Keeps how far a source has been read. The engine saves the mark in the same step as the receipt."""

    def since(self, mark: Any) -> dict[str, str]: ...
    def mark(self, page: Page, mark: Any) -> Any: ...


class Completion(Protocol):
    """Says what is missing after the last page, or None. Without its consent there is no receipt."""

    def missing(self, pages: Sequence[Page]) -> str | None: ...


class Storage(Protocol):
    """Keeps whole files by their hash. `place` says whether they leave this machine."""

    place: Literal["machine", "store"]

    def put(self, staged: Path, sha256: str) -> str: ...
    def path(self, ref: str) -> Path | None: ...
    def drop(self, refs: set[str]) -> str: ...


# --- The register ---

KINDS = ("request", "pages", "discovery", "incremental", "completion")


@dataclass(frozen=True)
class Registered:
    kind: str
    name: str
    version: int
    made: type[Strict]
    gives: frozenset[str]
    needs: frozenset[str]
    by: str


PARTS: dict[tuple[str, str], Registered] = {}


def part(
    kind: str, name: str, version: int = 1, *, gives: tuple[str, ...] = (), needs: tuple[str, ...] = ()
) -> Callable[[type[Any]], type[Any]]:
    def add(made: type[Any]) -> type[Any]:
        if kind not in KINDS:
            raise ValueError(f"there is no place called {kind}")
        if held := PARTS.get((kind, name)):
            raise ValueError(f"{kind}.{name} is registered by {held.by} already")
        PARTS[kind, name] = Registered(
            kind, name, version, made, frozenset(gives), frozenset(needs), made.__module__
        )
        return made

    return add


_shut: ContextVar[bool] = ContextVar("shut", default=False)
WATCHED = ("socket.", "subprocess.", "os.system", "os.exec", "os.posix_spawn", "os.fork", "urllib.")


def _watch(event: str, _: tuple[Any, ...]) -> None:
    if event.startswith(WATCHED) and _shut.get():
        raise PermissionError(f"a part tried {event}. It proposes a request, and the engine sends it")


sys.addaudithook(_watch)


@contextmanager
def shut() -> Iterator[None]:
    """While a part runs, its thread opens no connection and starts no program. This catches a mistake and not an
    attacker: a part is code that the project installed, and it was reviewed like the rest."""
    token = _shut.set(True)
    try:
        yield
    finally:
        _shut.reset(token)


# --- What comes with Preamble ---


def at(said: Any, path: str) -> Any:
    """What stands at a dotted path, or None. `.` is the whole answer."""
    for name in [] if path == "." else path.split("."):
        said = said.get(name) if isinstance(said, Mapping) else None
    return said


def with_query(url: str, asked: Mapping[str, Any]) -> str:
    if not asked:
        return url
    return f"{url}{'&' if urlsplit(url).query else '?'}{urlencode(asked, safe='$*:')}"


@part("request", "template")
class Template(Strict):
    """An address with {names} in it, and a declared body."""

    url: str
    method: Literal["GET", "POST"] = "GET"
    body: dict[str, Any] | None = None
    kept: bool = True  # False where the first answer only says where to look

    def first(self, parameters: Mapping[str, str], since: Mapping[str, str]) -> Ask:
        filled = re.sub(r"\{(\w+)\}", lambda m: quote(parameters[m[1]], safe=""), self.url)
        return Ask(with_query(filled, since), self.method, self.body, keep=self.kept)


@part("request", "handle")
class Handle(Strict):
    """A file that a person picked. Whoever starts the run opens it, and its name is never written down."""

    name: str

    def first(self, parameters: Mapping[str, str], since: Mapping[str, str]) -> Ask:
        return Ask(f"handle:{self.name}")


@part("pages", "single", gives=("one_file",))
class Single(Strict):
    def after(self, page: Page, first: Ask, place: Any) -> None:
        return None


@part("pages", "link", gives=("pages",), needs=("json",))
class Link(Strict):
    """The next page's address stands in a field of this one."""

    field: str

    def after(self, page: Page, first: Ask, place: Any) -> tuple[Ask, Any] | None:
        following = at(page.json(), self.field)
        return (Ask(urljoin(page.url, following)), None) if following else None


@part("pages", "number", gives=("pages",), needs=("json",))
class Number(Strict):
    """Pages are counted up, until one has no rows."""

    parameter: str
    items: str = "."
    start: int = 1

    def after(self, page: Page, first: Ask, place: Any) -> tuple[Ask, Any] | None:
        number = (place or self.start) + 1
        return (Ask(with_query(first.url, {self.parameter: number})), number) if at(page.json(), self.items) else None  # fmt: skip


@part("pages", "offset", gives=("pages",), needs=("json",))
class Offset(Strict):
    """Rows are counted up from 0, and a short page is the last."""

    parameter: str
    size: int = Field(gt=0)
    items: str = "."

    def after(self, page: Page, first: Ask, place: Any) -> tuple[Ask, Any] | None:
        start = (place or 0) + self.size
        full = len(at(page.json(), self.items) or ()) >= self.size
        return (Ask(with_query(first.url, {self.parameter: start})), start) if full else None


@part("pages", "cursor", gives=("pages",), needs=("json",))
class Cursor(Strict):
    """Each page names the next by a mark. The last has none, or has one and no rows."""

    parameter: str
    field: str
    items: str | None = None

    def after(self, page: Page, first: Ask, place: Any) -> tuple[Ask, Any] | None:
        said = page.json()
        mark = at(said, self.field)
        if not mark or (self.items and not at(said, self.items)):
            return None
        return Ask(with_query(first.url, {self.parameter: mark})), mark


@part("discovery", "from_receipt")
class FromReceipt(Strict):
    """One partition for each row of another source, such as one file for each station on a list."""

    source: str
    items: str = "."
    take: dict[str, str]  # parameter -> where its value stands in a row

    def targets(self, pages: Sequence[Page]) -> list[dict[str, str]]:
        rows = [row for page in pages for row in at(page.json(), self.items) or ()]
        return [{name: str(at(row, path)) for name, path in self.take.items()} for row in rows]


def in_order(value: Any) -> tuple[bool, Any]:
    """Numbers as numbers, also where they're sent as text, and the rest as text. Dates have to be written year first."""
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        raise TypeError("the field that says what is newest holds neither a number nor text")
    number = isinstance(value, int | float) or value.isdecimal()
    return not number, (float(value) if isinstance(value, float) else int(value)) if number else value


@part("incremental", "newest", needs=("json",))
class Newest(Strict):
    """Asks for rows from the newest value seen in a field. It starts there again and not after it, so rows that came
    late with the same value aren't missed."""

    parameter: str
    items: str = "."
    field: str
    start: str

    def since(self, mark: Any) -> dict[str, str]:
        return {self.parameter: str(self.start if mark is None else mark)}

    def mark(self, page: Page, mark: Any) -> Any:
        seen = [
            value for row in at(page.json(), self.items) or () if (value := at(row, self.field)) is not None
        ]
        return max([*seen, *([] if mark is None else [mark])], key=in_order, default=None)


@part("completion", "ended")
class Ended(Strict):
    """The publisher's own end is enough: the file was whole, or the last page said so."""

    def missing(self, pages: Sequence[Page]) -> str | None:
        return None


@part("completion", "counted", needs=("json",))
class Counted(Strict):
    """The rows must be as many as the publisher says there are."""

    total: str
    items: str

    def missing(self, pages: Sequence[Page]) -> str | None:
        said = [page.json() for page in pages]
        got, wanted = sum(len(at(one, self.items) or ()) for one in said), at(said[-1], self.total)
        counts = (
            wanted if isinstance(wanted, int) else "something that is no number"
        )  # never the publisher's words
        return None if got == wanted else f"{got} rows came, and the publisher counts {counts}"


@part("completion", "sha256", needs=("one_file",))
class Pinned(Strict):
    """One file, with the checksum that was written down for it."""

    is_: str = Field(alias="is", pattern="^[0-9a-f]{64}$")

    def missing(self, pages: Sequence[Page]) -> str | None:
        import hashlib

        with pages[0].path.open("rb") as file:
            found = hashlib.file_digest(file, "sha256").hexdigest()
        return None if found == self.is_ else "the file does not have the checksum that was written down"
