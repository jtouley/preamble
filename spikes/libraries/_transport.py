"""The shared half of the transport spikes: a local publisher, a resolver that can lie, and one guard.

The guard resolves a name once, refuses it unless every address is global, and connects to that address. Only the
synchronous clients are measured.
"""

import ipaddress
import json
import logging
import os
import socket
import ssl
import tempfile
from pathlib import Path
from typing import Any

from spikes.common import offline
from spikes.common.publisher import KEY, Publishers, State, make_certificates

__all__ = [
    "KEY",
    "MIB",
    "PRIVATE",
    "Captured",
    "Refused",
    "Rig",
    "attempt",
    "names",
    "peak_mib",
    "reset_peak",
    "vet",
]
PRIVATE = "10.0.0.5"
MIB = 1024 * 1024


class Refused(Exception):
    pass


def vet(host: str, port: int) -> str:
    found = [i[4][0] for i in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]
    if not found or not all(ipaddress.ip_address(a).is_global for a in found):
        raise Refused(f"{host} does not resolve to global addresses only")
    return str(found[0])


class Rig:
    def __init__(self) -> None:
        for name in [n for n in os.environ if n.lower().endswith("_proxy")]:
            del os.environ[name]
        folder = Path(tempfile.mkdtemp())
        ca, leaf = make_certificates(folder)
        self.state = State()
        server = Publishers(self.state, leaf)
        self.sni: list[str] = []
        server.context.sni_callback = lambda _s, name, _c: self.sni.append(name)  # type: ignore
        server.start()
        os.environ["SPIKE_TLS_PORT"] = str(server.server_port)
        os.environ["SPIKE_CONNECTS"] = str(folder / "connects")
        self.connects_file = folder / "connects"
        self.trusted = ssl.create_default_context(cafile=str(ca))
        self.answers: dict[str, list[str]] = {}  # name -> address per lookup, the last repeats
        shim = socket.getaddrinfo

        def lookup(host: Any, port: Any, *a: Any, **k: Any) -> Any:
            name = host.decode() if isinstance(host, bytes) else host
            if name in self.answers:
                given = self.answers[name]
                host = given.pop(0) if len(given) > 1 else given[0]
            return shim(host, port, *a, **k)

        socket.getaddrinfo = lookup

    def reset(self) -> None:
        self.answers.clear()
        self.sni.clear()
        self.state.log.clear()
        self.connects_file.write_text("")

    def private_connects(self) -> int:
        lines = self.connects_file.read_text().splitlines()
        return sum(json.loads(x)["address"] == PRIVATE for x in lines)


def attempt(call: Any) -> tuple[bool, str]:
    """(did it succeed, the exception's type name)."""
    try:
        call()
    except Exception as exc:  # noqa: BLE001 - the type is the finding
        return False, f"{type(exc).__module__}.{type(exc).__name__}"
    return True, "no error"


def reset_peak() -> None:
    Path("/proc/self/clear_refs").write_text("5")  # ru_maxrss would carry the parent's peak


def peak_mib() -> float:
    status = Path("/proc/self/status").read_text()
    return int(status.split("VmHWM:")[1].split()[0]) / 1024


class Captured(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.lines: list[str] = []
        root = logging.getLogger()
        root.addHandler(self)
        root.setLevel(logging.DEBUG)

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(f"{record.name}: {record.getMessage()}")


def names() -> dict[str, str]:
    return offline.NAMES
