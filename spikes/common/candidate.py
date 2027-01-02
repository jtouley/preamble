"""What every candidate script is given, and how it says what happened.

A candidate reads one task, does it the way the tool itself offers, and leaves files in `out`. Its exit code says
what the tool reported: 0 for success, 4 for "this tool has no such operation", and anything else for failure. A
candidate never repairs or checks a result on the tool's behalf: what is missing should show. With several `urls`, one
that is refused does not stop the others, and the run still fails.
"""

import json
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from . import offline as offline  # noqa: PLC0414 - importing it is what keeps the process off the network

UNSUPPORTED = 4


class Unsupported(Exception):
    """The tool has no operation for this task, in its own code or its documented configuration."""


@dataclass
class Task:
    op: str  # get: each of `urls`. link: follow `link` from urls[0]. number: count `param` up from 1 until `items` is empty
    urls: list[str]
    out: Path  # where responses go
    state: Path  # kept between two runs of one probe
    hosts: list[str]  # the only hosts the source may use
    user_agent: str = "spike admin@example.com"
    secret_headers: dict[str, str] = field(default_factory=dict)  # header -> environment variable
    headers: dict[str, str] = field(default_factory=dict)
    link: str = "@odata.nextLink"
    records: str = "value"  # the list on a page
    param: str = "page"
    items: str = "products"
    sha256: str | None = None
    max_bytes: int = 200 * 1024 * 1024
    interval_s: float = 0.0  # the least time between two requests to a host
    robots: bool = False

    @property
    def sent_headers(self) -> dict[str, str]:
        secret = {name: os.environ[env] for name, env in self.secret_headers.items()}
        return {"User-Agent": self.user_agent, **self.headers, **secret}

    def file_for(self, url: str) -> Path:
        """A name for a response, for tools that leave naming to the caller."""
        parts = urlsplit(url)
        name = f"{parts.path}_{parts.query}".strip("/_").replace("/", "_").replace("=", "-") or "index"
        return self.out / name


def each(urls: list[str], get: Callable[[str], Any]) -> None:
    """Ask for every address, then raise what the first failure raised."""
    failed: Exception | None = None
    for url in urls:
        try:
            get(url)
        except Exception as exc:  # noqa: BLE001 - a tool may raise anything
            failed = failed or exc
    if failed:
        raise failed


def run(handler: Callable[[Task], Any]) -> None:
    raw = json.loads(Path(sys.argv[1]).read_text())
    task = Task(**{**raw, "out": Path(raw["out"]), "state": Path(raw["state"])})
    try:
        handler(task)
    except Unsupported as why:
        print(f"unsupported: {why}", file=sys.stderr)
        sys.exit(UNSUPPORTED)
