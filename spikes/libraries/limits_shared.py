# /// script
# requires-python = "==3.13.*"
# dependencies = ["limits==5.8.0", "pyrate-limiter==4.6.0", "filelock==4.7.0"]
# ///
"""Two processes pacing one host, 0.2 s apart, with no server: who holds the gap, who survives a kill."""

import multiprocessing
import tempfile
import time
from pathlib import Path
from typing import Any

from limits.storage import SCHEMES

from spikes.libraries._pacers import GAP, with_filelock, with_limits, with_pyrate, with_sqlite
from spikes.libraries._report import Report

EACH, TRIALS = 5, 3
FORK = multiprocessing.get_context("fork")


def worker(make: Any, folder: Path, barrier: Any, times: Any) -> None:
    turn = make(folder)[0]
    barrier.wait()
    for _ in range(EACH):
        turn()
        times.put(time.monotonic())


def holder(make: Any, folder: Path, ready: Any) -> None:
    make(folder)[1]()
    ready.set()
    time.sleep(60)


def pace(make: Any) -> tuple[float, float]:
    """(shortest gap between any two turns, longest time for the ten), over the trials."""
    gaps, spans = [], []
    for _ in range(TRIALS):
        folder = Path(tempfile.mkdtemp())
        barrier, times = FORK.Barrier(2), FORK.Queue()
        pair = [FORK.Process(target=worker, args=(make, folder, barrier, times)) for _ in "ab"]
        for p in pair:
            p.start()
        seen = sorted(times.get(timeout=30) for _ in range(2 * EACH))
        for p in pair:
            p.join()
        gaps.append(min(b - a for a, b in zip(seen, seen[1:], strict=False)))
        spans.append(seen[-1] - seen[0])
    return min(gaps), max(spans)


def after_kill(make: Any) -> float | None:
    """Seconds the next process waits for a turn after the holder was killed; None past 5 s."""
    folder = Path(tempfile.mkdtemp())
    ready = FORK.Event()
    first = FORK.Process(target=holder, args=(make, folder, ready))
    first.start()
    ready.wait(10)
    first.kill()
    first.join()
    start = time.monotonic()
    second = FORK.Process(target=lambda: make(folder)[0]())
    second.start()
    second.join(5)
    if second.is_alive():
        second.kill()
        return None
    return time.monotonic() - start if second.exitcode == 0 else None


def main() -> None:
    report = Report("limits_shared", "limits", "pyrate-limiter", "filelock")
    shared = sorted(s for s in SCHEMES if s != "memory")
    report.add("limits", "cross_process_storage_without_server", False,
               f"only memory:// needs no server; the others are {shared}")  # fmt: skip
    for library, make in (
        ("limits memory://", with_limits),
        ("pyrate-limiter SQLiteBucket, use_file_lock=True", lambda f: with_pyrate(f, True)),
        ("pyrate-limiter SQLiteBucket, use_file_lock=False", lambda f: with_pyrate(f, False)),
        ("filelock + timestamp file", with_filelock),
        ("sqlite3 BEGIN IMMEDIATE", with_sqlite),
    ):
        gap, span = pace(make)
        report.add(library, "two_process_gap", gap >= GAP - 0.005,
                   f"shortest gap over {TRIALS} trials, asked {GAP} s; ten turns took up to "
                   f"{span:.2f} s (ideal {GAP * 9:.1f})", round(gap, 4))  # fmt: skip
        if library.startswith("limits"):
            report.add(library, "killed_holder_does_not_block", None, "nothing is shared to hold")
            continue
        waited = after_kill(make)
        report.add(library, "killed_holder_does_not_block", waited is not None and waited < 1,
                   "next process got no turn in 5 s" if waited is None else "seconds to a turn",
                   None if waited is None else round(waited, 3))  # fmt: skip
    report.save()


main()
