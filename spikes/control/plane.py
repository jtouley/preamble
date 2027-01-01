"""A control plane as a program of its own. It imports nothing of Preamble's and knows it by three documents.

The shape is Coffee's: rows that are only added to, the row that a change was based on, a key for each request, a
snapshot with a digest. It is in SQLite and holds two kinds of choice. None of Coffee's code is used.
"""

import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

TABLES = """
create table if not exists choice (
    seq integer primary key, source text not null, paused integer not null, policy text not null,
    who text not null, reason text not null check (length(reason) > 2), key text not null unique);
create trigger if not exists choice_kept before update on choice begin select raise(abort, 'append-only'); end;
create trigger if not exists choice_stays before delete on choice begin select raise(abort, 'append-only'); end;
"""


class Conflict(Exception):
    """The change was made from a page that is out of date, or names what isn't there."""


class Plane:
    def __init__(self, path: Path, offer: dict[str, Any]) -> None:
        self.path, self.offer = path, offer
        with closing(self._open()) as db:
            db.executescript(TABLES)

    def _open(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=10, isolation_level=None)

    def change(
        self, source: str, based_on: int | None, key: str, reason: str, *, paused: bool = False,
        policy: dict[str, Any] | None = None,
    ) -> int:  # fmt: skip
        if source not in self.offer["sources"]:
            raise Conflict(f"there is no {source}")
        with closing(self._open()) as db:
            db.execute("begin immediate")
            if done := db.execute("select seq from choice where key = ?", [key]).fetchone():
                return int(done[0])
            last = db.execute("select max(seq) from choice where source = ?", [source]).fetchone()[0]
            if last != based_on:
                raise Conflict(f"{source} was changed by choice {last}, and the page showed {based_on}")
            row = [source, paused, json.dumps(policy or {}), "owner", reason, key]
            add = "insert into choice (source, paused, policy, who, reason, key) values (?, ?, ?, ?, ?, ?)"
            seq = db.execute(add, row).lastrowid
            db.execute("commit")
            return int(seq or 0)

    def snapshot(self) -> tuple[bytes, str]:
        """The choices in effect, and their digest. Who made them, and why, stays in the table."""
        latest = "select source, seq, paused, policy from choice where seq in (select max(seq) from choice group by source)"
        with closing(self._open()) as db:
            rows = db.execute(latest).fetchall()
        chosen = {
            source: {"id": str(s), "paused": bool(p), "policy": json.loads(j)} for source, s, p, j in rows
        }
        body = json.dumps({"version": 1, "sources": chosen}, sort_keys=True).encode()
        return body, hashlib.sha256(body).hexdigest()


def ended(runs: Path) -> dict[str, str]:
    """How each run ended, from Preamble's lines alone."""
    return {line["run"]: line["outcome"] for line in map(json.loads, runs.read_text().splitlines())}
