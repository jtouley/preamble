"""Four ways to take a turn at one host. Each factory returns (wait for a turn, take the lock and keep it)."""

import sqlite3
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from filelock import FileLock
from limits import RateLimitItemPerSecond, storage, strategies
from pyrate_limiter import Limiter, Rate, SQLiteBucket

GAP = 0.2


def with_limits(folder: Path) -> tuple[Callable[[], Any], Callable[[], Any] | None]:
    window = strategies.MovingWindowRateLimiter(storage.storage_from_string("memory://"))
    item = RateLimitItemPerSecond(5, 1)  # the finest it can say: whole seconds

    def turn() -> None:
        while not window.hit(item, "host"):
            time.sleep(0.01)

    return turn, None


def with_pyrate(folder: Path, file_lock: bool) -> tuple[Callable[[], Any], Callable[[], Any]]:
    bucket = SQLiteBucket.init_from_file(
        [Rate(1, int(GAP * 1000))], db_path=str(folder / "bucket.db"), use_file_lock=file_lock
    )
    limiter = Limiter(bucket)

    def hold() -> None:
        bucket.lock.acquire()
        bucket.conn.execute("BEGIN IMMEDIATE")

    return lambda: limiter.try_acquire("host"), hold


def with_filelock(folder: Path) -> tuple[Callable[[], Any], Callable[[], Any]]:
    lock, stamp = FileLock(folder / "pace.lock"), folder / "stamp"

    def turn() -> None:
        with lock:
            last = float(stamp.read_text() or 0) if stamp.exists() else 0.0
            time.sleep(max(0.0, last + GAP - time.time()))
            stamp.write_text(str(time.time()))

    return turn, lock.acquire


def with_sqlite(folder: Path) -> tuple[Callable[[], Any], Callable[[], Any]]:
    db = sqlite3.connect(folder / "pace.db", timeout=30, isolation_level=None)
    db.execute("CREATE TABLE IF NOT EXISTS pace (host TEXT PRIMARY KEY, at REAL)")

    def turn() -> None:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT at FROM pace WHERE host = 'host'").fetchone()
        time.sleep(max(0.0, (row[0] if row else 0.0) + GAP - time.time()))
        db.execute("INSERT OR REPLACE INTO pace VALUES ('host', ?)", (time.time(),))
        db.execute("COMMIT")

    return turn, lambda: db.execute("BEGIN IMMEDIATE")
