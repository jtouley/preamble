# /// script
# requires-python = "==3.13.*"
# dependencies = ["aiohttp==3.14.5", "urllib3==2.8.1"]
# ///
"""The first two transport questions of aiohttp (`resolver=`) and urllib3 (public pool arguments)."""

import asyncio
import socket
from typing import Any

import aiohttp
import urllib3

from spikes.libraries._report import Report
from spikes.libraries._transport import PRIVATE, Rig, attempt, names, vet


class Resolver(aiohttp.abc.AbstractResolver):
    async def resolve(self, host: str, port: int = 0, family: Any = socket.AF_INET) -> list[Any]:
        return [{"hostname": host, "host": vet(host, port), "port": port,
                 "family": socket.AF_INET, "proto": 0, "flags": 0}]  # fmt: skip

    async def close(self) -> None:
        pass


def main() -> None:
    rig, report = Rig(), Report("transport_others", "aiohttp", "urllib3")
    public = names()["facts.example"]

    def aio(url: str) -> None:
        async def go() -> None:
            connector = aiohttp.TCPConnector(resolver=Resolver(), ssl=rig.trusted)
            async with aiohttp.ClientSession(connector=connector) as s, s.get(url) as r:
                await r.read()

        asyncio.run(go())

    def ul3(url: str) -> None:  # the caller resolves, then names the host for SNI and the certificate
        u = urllib3.util.parse_url(url)
        pool = urllib3.HTTPSConnectionPool(
            vet(u.host.strip("[]"), 443), 443, ssl_context=rig.trusted,
            server_hostname=u.host, assert_hostname=u.host)  # fmt: skip
        pool.request("GET", u.path, headers={"Host": u.host}, redirect=False, retries=False)

    for lib, get, how in (
        ("aiohttp resolver", aio, "TCPConnector(resolver=)"),
        ("urllib3 pool by address", ul3, "server_hostname= and assert_hostname=; per request"),
    ):
        report.add(lib, "public_seam", True, how)
        rig.reset()
        name = attempt(lambda: get("https://internal.example/"))  # noqa: B023
        name_connects = rig.private_connects()
        rig.reset()
        literal = attempt(lambda: get(f"https://{PRIVATE}/"))  # noqa: B023
        literal_connects = rig.private_connects()
        report.add(lib, "private_refused", not name[0] and not name_connects + literal_connects,
                   f"name: {name_connects} connects; literal IP: {literal_connects} connects",
                   literal[1])  # fmt: skip
        rig.reset()
        rig.answers["facts.example"] = [public, PRIVATE]
        got = attempt(lambda: get("https://facts.example/x"))  # noqa: B023
        report.add(lib, "dns_rebinding", got[0] and not rig.private_connects(),
                   f"{rig.private_connects()} private connects, request ok={got[0]}")  # fmt: skip
    report.save()


main()
