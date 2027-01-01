"""The process that publishes, so that it can be killed, traced and measured alone."""

import contextlib
import json
import os
import signal
import sys
from collections.abc import Iterator
from pathlib import Path

from spikes.libraries._stores import EVERY

MIB = 1024 * 1024


def chunks(count: int, fault: str = "none") -> Iterator[bytes]:
    for n in range(count):
        if n == count // 2 and fault == "kill":
            os.kill(os.getpid(), signal.SIGKILL)
        if n == count // 2 and fault == "raise":
            raise RuntimeError("the source broke")
        yield bytes([n % 251]) * MIB


def child(name: str, what: str, folder: str, count: str) -> None:
    store = EVERY[name](Path(folder))
    if what in ("kill", "raise"):
        with contextlib.suppress(Exception):  # what is left behind is the question
            store.put("object", chunks(int(count), what))
        print(json.dumps({"size": store.size("object")}))
        return
    Path("/proc/self/clear_refs").write_text("5")
    before = peak_mib()
    store.put("object", chunks(int(count)), create=what == "create")
    print(json.dumps({"size": store.size("object"), "grew": round(peak_mib() - before, 1)}))


def peak_mib() -> float:
    return int(Path("/proc/self/status").read_text().split("VmHWM:")[1].split()[0]) / 1024


if __name__ == "__main__":
    child(*sys.argv[1:])
