"""Keeps a spike off the network. Import it first: `.example` hosts go to the local publishers, nothing else connects.

Names get addresses that look public, so a candidate that checks addresses sees what it would see outside. One name
gets a private address, and a candidate that connects to it is caught: every connection asked for is written down.
"""

import json
import os
import socket
from pathlib import Path
from typing import Any

PUBLIC = "93.184.216."  # an address block that Python calls global; nothing is ever sent there
NAMES = {
    name: f"{PUBLIC}{n}"
    for n, name in enumerate(
        ("facts.example", "health.example", "shop.example", "paid.example",
         "rules-down.example", "busy.example", "evil.example"), 10
    )
}  # fmt: skip
NAMES["internal.example"] = "10.0.0.5"
for _n, _name in enumerate(filter(None, os.environ.get("SPIKE_NAMES", "").split(",")), 40):
    NAMES[_name] = f"{PUBLIC}{_n}"  # the hosts of a project with its own fixtures (replay.py)

_getaddrinfo, _connect, _connect_ex = socket.getaddrinfo, socket.socket.connect, socket.socket.connect_ex
_sendto = socket.socket.sendto


def _port() -> int:
    return int(os.environ["SPIKE_TLS_PORT"])


def _note(address: str, port: int) -> None:
    with Path(os.environ["SPIKE_CONNECTS"]).open("a") as log:
        log.write(json.dumps({"address": address, "port": port}) + "\n")


def _resolve(host: Any, port: Any, family: int = 0, type: int = 0, proto: int = 0, flags: int = 0) -> Any:  # noqa: A002
    name = host.decode() if isinstance(host, bytes) else host
    if name in (None, "localhost", "127.0.0.1", "::1", ""):
        return _getaddrinfo(host, port, family, type, proto, flags)
    address = name if name in NAMES.values() else NAMES.get(str(name).lower().rstrip("."))
    if address is None:
        raise socket.gaierror(socket.EAI_NONAME, f"offline: {name} is not one of the spike's publishers")
    kinds = [type] if type else [socket.SOCK_STREAM, socket.SOCK_DGRAM]
    return [
        (socket.AF_INET, kind, proto or socket.IPPROTO_TCP, "", (address, int(port or 0))) for kind in kinds
    ]


def _target(sock: socket.socket, address: Any) -> Any:
    if sock.family == socket.AF_UNIX or address[0] in ("127.0.0.1", "::1", "localhost"):
        return address
    _note(address[0], address[1])
    if address[0] in NAMES.values() and address[1] == 443:
        return ("127.0.0.1", _port())
    raise ConnectionRefusedError(f"offline: {address[0]}:{address[1]} is outside the spike")


def _by_name(host: str) -> str:
    return str(_resolve(host, 0, type=socket.SOCK_STREAM)[0][4][0])


def _by_name_ex(host: str) -> tuple[str, list[str], list[str]]:
    return host, [], [_by_name(host)]


def _no_datagram(self: socket.socket, *given: Any) -> int:
    """`sendto` carries its own address, so `connect` never sees it."""
    address = given[-1]
    if isinstance(address, tuple) and address[0] not in ("127.0.0.1", "::1", "localhost"):
        _note(str(address[0]), int(address[1]))
        raise ConnectionRefusedError(f"offline: {address[0]}:{address[1]} is outside the spike")
    return int(_sendto(self, *given))


def install() -> None:
    socket.getaddrinfo = _resolve
    socket.gethostbyname = _by_name  # Twisted's resolver asks with this one
    socket.gethostbyname_ex = _by_name_ex
    socket.socket.sendto = _no_datagram  # type: ignore[assignment,method-assign]
    socket.socket.connect = lambda self, address: _connect(self, _target(self, address))  # type: ignore[method-assign]
    socket.socket.connect_ex = lambda self, address: _connect_ex(self, _target(self, address))  # type: ignore[method-assign]


install()
