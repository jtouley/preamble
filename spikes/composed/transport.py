"""One GET over HTTPS to a vetted public address. The guard sits on httpcore2's public `network_backend`."""

import ipaddress
import socket
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from urllib.parse import urlsplit

import httpcore2

CHUNK = 65536


class Refused(Exception):
    """A request was refused or failed. The message holds a host and a path, and never a query."""

    def __init__(self, why: str, *, again: bool = False, wait: float | None = None) -> None:
        super().__init__(why)
        self.again, self.wait = again, wait


CARRIES_IPV4 = [ipaddress.ip_network(n) for n in ("64:ff9b::/96", "64:ff9b:1::/48", "::ffff:0:0/96", "::/96")]


def public(address: str) -> bool:
    """Whether an address is on the public internet. Python calls 64:ff9b::a00:5 global, and a translator takes it
    to 10.0.0.5, so the IPv4 address inside one of those counts too. Coffee's netguard knows more such forms."""
    ip = ipaddress.ip_address(address)
    if ip.version == 6 and any(ip in network for network in CARRIES_IPV4):
        return public(str(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)))
    return ip.is_global and not ip.is_multicast


def vetted(host: str, port: int) -> list[str]:
    """Every address of a name, where all of them are public."""
    try:
        found = [str(info[4][0]) for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]
    except OSError:
        raise Refused(f"{host} could not be looked up", again=True) from None
    if not found or not all(map(public, found)):
        raise Refused(f"{host} leads to an address that is not public")
    return found


class Guarded(httpcore2.NetworkBackend):
    """Connects to the address that was checked, and never looks the name up again."""

    def __init__(self) -> None:
        self._inner = httpcore2.SyncBackend()

    def connect_tcp(self, host: str, port: int, *args: Any, **kwargs: Any) -> httpcore2.NetworkStream:
        return self._inner.connect_tcp(vetted(host, port)[0], port, *args, **kwargs)

    def sleep(self, seconds: float) -> None:
        self._inner.sleep(seconds)


@contextmanager
def opened() -> Iterator[httpcore2.ConnectionPool]:
    with httpcore2.ConnectionPool(
        ssl_context=httpcore2.default_ssl_context(), network_backend=Guarded()
    ) as pool:
        yield pool


@contextmanager
def answer(
    pool: httpcore2.ConnectionPool,
    url: str,
    headers: dict[str, str],
    method: str = "GET",
    body: bytes | None = None,
) -> Iterator[tuple[int, dict[str, str], Iterator[bytes]]]:
    """Status, headers and the body as it was sent. No redirect, cookie, proxy or decoding happens here."""
    parts = urlsplit(url)
    where = f"{parts.hostname}{parts.path}"
    if parts.scheme != "https" or parts.port not in (None, 443):
        raise Refused(f"{where} is not plain HTTPS")
    limits = dict.fromkeys(("connect", "read", "write", "pool"), 30.0)
    sent = {**headers, "Accept-Encoding": "identity", "Host": str(parts.hostname)}
    try:
        with pool.stream(method, url, headers=sent, content=body, extensions={"timeout": limits}) as got:
            said = {name.decode().lower(): value.decode("latin-1") for name, value in got.headers}
            yield got.status, said, got.iter_stream()
    except (httpcore2.NetworkError, httpcore2.ProtocolError, httpcore2.TimeoutException) as exc:
        raise Refused(f"{where}: {type(exc).__name__}", again=True) from None
