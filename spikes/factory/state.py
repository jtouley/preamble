"""Where a project keeps what must survive: jobs, turns, budgets, checkpoints, receipts.

Everything rests on one operation, `change`: read some documents, decide, and write all of it or none of it, as if
nobody else had been there. A store that can do that can carry Preamble. Three can, each measured:

    SQLite     one machine, or several processes on it. A transaction
    Postgres   several machines. A transaction and a lock
    Hub        several machines. A commit that names its parent (hub.py)

`decide` may be called more than once, so it has no other effect, and a second call finds its own first one and agrees.
"""

import fcntl
import json
import re
import sqlite3
from collections.abc import Callable, Mapping
from contextlib import closing
from pathlib import Path
from typing import Any, Protocol

Doc = dict[str, Any]
Decide = Callable[[Mapping[str, Doc | None]], Mapping[str, Doc | None]]


NAMED = re.compile(
    "objects/[0-9a-f]{64}"
)  # how a file is named. Nothing else is opened, whatever a note says


class Unavailable(Exception):
    """The store didn't answer. Nothing may be asked of a publisher, since nobody would know."""


class State(Protocol):
    turns_s: float  # for how long ahead to take turns of a publisher at once: none where a change is quick

    def change(self, keys: list[str], decide: Decide, *, soon: bool = False) -> Mapping[str, Doc | None]:
        """Returns what was written. `soon` may wait for the next change or `flush`, if it's slow here."""

    def read(self, key: str) -> Doc | None: ...
    def names(self, prefix: str) -> list[str]: ...
    def flush(self) -> None: ...


class Sqlite:
    turns_s = 0.0

    def __init__(self, path: Path) -> None:
        self.path = path
        # Changing a new file to WAL doesn't wait its turn, so two that start together take a lock first.
        with path.with_suffix(".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            with closing(self._open()) as db:
                db.executescript(
                    "PRAGMA journal_mode=WAL; CREATE TABLE IF NOT EXISTS doc (key TEXT PRIMARY KEY, said TEXT);"
                )

    def _open(self) -> sqlite3.Connection:
        try:
            return sqlite3.connect(self.path, isolation_level=None, timeout=30)
        except sqlite3.Error as exc:
            raise Unavailable(f"SQLite: {exc}") from None

    def change(self, keys: list[str], decide: Decide, *, soon: bool = False) -> Mapping[str, Doc | None]:
        try:
            with closing(self._open()) as db:
                db.execute("PRAGMA synchronous=FULL")
                db.execute("BEGIN IMMEDIATE")
                wrote = decide({key: _one(db, key) for key in keys})
                for key, said in wrote.items():
                    if said is None:
                        db.execute("DELETE FROM doc WHERE key = ?", (key,))
                    else:
                        db.execute("REPLACE INTO doc VALUES (?, ?)", (key, json.dumps(said, sort_keys=True)))
                db.execute("COMMIT")
                return wrote
        except sqlite3.Error as exc:
            raise Unavailable(f"SQLite: {exc}") from None

    def read(self, key: str) -> Doc | None:
        try:
            with closing(self._open()) as db:
                return _one(db, key)
        except sqlite3.Error as exc:
            raise Unavailable(f"SQLite: {exc}") from None

    def names(self, prefix: str) -> list[str]:
        with closing(self._open()) as db:
            rows = db.execute(
                "SELECT key FROM doc WHERE substr(key, 1, ?) = ? ORDER BY key", (len(prefix), prefix)
            )
            return [key for (key,) in rows]

    def flush(self) -> None:
        return None


def _one(db: sqlite3.Connection, key: str) -> Doc | None:
    row = db.execute("SELECT said FROM doc WHERE key = ?", (key,)).fetchone()
    return json.loads(row[0]) if row else None


class Postgres:
    """Coffee has one already. A lock for the whole transaction stands for a row that isn't there yet."""

    turns_s = 0.0

    def __init__(self, address: str) -> None:
        import psycopg

        self.psycopg, self.address = psycopg, address
        with self._open() as db:
            db.execute("SELECT pg_advisory_xact_lock(7201)")
            db.execute("CREATE TABLE IF NOT EXISTS preamble_doc (key text PRIMARY KEY, said jsonb NOT NULL)")

    def _open(self) -> Any:
        try:
            return self.psycopg.connect(self.address, connect_timeout=5)
        except self.psycopg.Error:
            raise Unavailable("Postgres: no connection") from None

    def change(self, keys: list[str], decide: Decide, *, soon: bool = False) -> Mapping[str, Doc | None]:
        try:
            with self._open() as db:
                db.execute("SELECT pg_advisory_xact_lock(7201)")
                wrote = decide({key: self._one(db, key) for key in keys})
                for key, said in wrote.items():
                    if said is None:
                        db.execute("DELETE FROM preamble_doc WHERE key = %s", (key,))
                    else:
                        db.execute(
                            "INSERT INTO preamble_doc VALUES (%s, %s) ON CONFLICT (key) DO UPDATE SET said = excluded.said",
                            (key, json.dumps(said)),
                        )
                return wrote
        except self.psycopg.Error as exc:
            raise Unavailable(f"Postgres: {type(exc).__name__}") from None

    def _one(self, db: Any, key: str) -> Doc | None:
        row = db.execute("SELECT said FROM preamble_doc WHERE key = %s", (key,)).fetchone()
        return dict(row[0]) if row else None

    def read(self, key: str) -> Doc | None:
        with self._open() as db:
            return self._one(db, key)

    def names(self, prefix: str) -> list[str]:
        with self._open() as db:
            rows = db.execute(
                "SELECT key FROM preamble_doc WHERE starts_with(key, %s) ORDER BY key", (prefix,)
            )
            return [key for (key,) in rows]

    def flush(self) -> None:
        return None


class Folder:
    """Files by their hash, in a folder of this machine, or in one that several machines share."""

    def __init__(self, folder: Path, *, shared: bool = False) -> None:
        self.folder, self.place = folder, "store" if shared else "machine"
        folder.mkdir(parents=True, exist_ok=True)

    def put(self, staged: Path, sha256: str) -> str:
        staged.replace(self.folder / sha256)
        return f"objects/{sha256}"

    def path(self, ref: str) -> Path | None:
        file = self.folder / ref.removeprefix("objects/")
        return file if NAMED.fullmatch(ref) and file.is_file() else None

    def drop(self, refs: set[str]) -> str:
        for ref in refs:
            (self.folder / ref.removeprefix("objects/")).unlink(missing_ok=True)
        return "deleted"
