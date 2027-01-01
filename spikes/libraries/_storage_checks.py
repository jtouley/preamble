"""The checks, asked of one storage choice."""

import contextlib
import json
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from spikes.libraries import _storage_child
from spikes.libraries._report import Report
from spikes.libraries._stores import EVERY, LOCAL

MIB = 1024 * 1024


def spawn(name: str, what: str, count: int, trace: Path | None = None) -> tuple[Path, dict]:
    folder = Path(tempfile.mkdtemp(dir=Path.cwd() / "spikes"))  # the same disk as real output
    argv = [sys.executable, _storage_child.__file__, name, what, str(folder), str(count)]
    if trace:
        argv = ["strace", "-f", "-e", "trace=fsync,fdatasync", "-o", str(trace), *argv]
    done = subprocess.run(argv, capture_output=True, text=True, check=False)  # noqa: S603
    if done.returncode not in (0, -9, 137):
        raise RuntimeError(done.stderr)
    return folder, json.loads(done.stdout or "{}")


def partial(size: int | None, whole: int = 40 * MIB) -> str:
    return "nothing" if size is None else "the whole object" if size == whole else (
        f"a partial object of {size // MIB} of 40 MiB")  # fmt: skip


def winners(store: object, key: str) -> int:
    """How many of 8 threads that `create` the same key at once are told they did."""
    won, barrier = [], threading.Barrier(8)

    def create() -> None:
        barrier.wait()
        with contextlib.suppress(Exception):  # losing is an exception
            store.put(key, iter([b"x" * 65536]), create=True)
            won.append(1)

    threads = [threading.Thread(target=create) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return len(won)


def race(name: str, root: Path) -> tuple[int, int]:
    """(rounds with more than one winner, rounds)."""
    store, rounds = EVERY[name](root), 100
    return sum(winners(store, f"race/{n}") > 1 for n in range(rounds)), rounds


def faults(report: Report, name: str, scratch: list[Path]) -> None:
    for fault in ("kill", "raise") if name in LOCAL else ("raise",):
        folder, said = spawn(name, fault, 40)
        scratch.append(folder)
        size = EVERY[name](folder).size("object") if fault == "kill" else said["size"]
        left = sum(1 for p in folder.rglob("*") if p.is_file() and p.name != "object")
        report.add(name, f"atomic_when_writer_{'killed' if fault == 'kill' else 'raises'}",
                   size in (None, 40 * MIB), f"reader sees {partial(size)}; {left} other files left")  # fmt: skip
        if fault == "kill":
            seen = EVERY[name](folder).keys()
            report.add(name, "listing_after_kill_shows_only_objects",
                       all(k == "object" and size == 40 * MIB for k in seen), f"lists {seen}" + (
                           "; hiding its own staging name is the caller's job" if any(
                               k.endswith(".part") for k in seen) else ""))  # fmt: skip


def only_once(report: Report, name: str, folder: Path) -> None:
    store = EVERY[name](folder)
    store.put("once/a", iter([b"first"]), create=True)
    try:
        store.put("once/a", iter([b"second!"]), create=True)
        refused = False
    except Exception:  # noqa: BLE001
        refused = True
    report.add(name, "put_if_absent_refuses_an_existing_key",
               refused and store.size("once/a") == 5, "one after the other")  # fmt: skip
    doubled, rounds = race(name, folder)
    report.add(name, "put_if_absent_under_8_threads", doubled == 0,
               f"{doubled} of {rounds} rounds let two writers both succeed", doubled)  # fmt: skip


def on_disk(report: Report, name: str, scratch: list[Path], folder: Path) -> None:
    if name == "fsspec local, in a transaction":
        report.add(name, "staging_on_the_target_filesystem", False, "read, not measured "
                   "(implementations/local.py): the staging file is mkstemp() in the system temp "
                   "folder, so to another filesystem the final move is a copy")  # fmt: skip
    trace = folder / "trace"
    scratch.append(spawn(name, "write", 2, trace)[0])
    synced = sum("sync(" in line for line in trace.read_text().splitlines())
    report.add(name, "fsync_before_success", synced >= 2,
               f"{synced} fsync calls seen by strace (a file and its folder are 2)", synced)  # fmt: skip
    for what, check in (("write", "stream_100MiB"), ("create", "stream_100MiB_put_if_absent")):
        if what == "create" and name == "fsspec local, in a transaction":
            continue
        folder_, said = spawn(name, what, 100)
        scratch.append(folder_)
        report.add(name, check, said["size"] == 100 * MIB and said["grew"] < 80,
                   f"peak RSS grew {said['grew']} MiB", said["grew"])  # fmt: skip


def measure(report: Report, name: str, scratch: list[Path]) -> None:
    faults(report, name, scratch)
    if name.startswith("open()"):
        return
    folder = Path(tempfile.mkdtemp(dir=Path.cwd() / "spikes"))
    scratch.append(folder)
    if name != "fsspec local, in a transaction":
        only_once(report, name, folder)
    if name in LOCAL:
        on_disk(report, name, scratch, folder)
