"""Three ways to put the guard under an httpx-shaped client (httpx or httpx2)."""

from collections.abc import Callable
from typing import Any

from spikes.libraries._transport import Rig, vet


def seams(hx: Any, core: Any, rig: Rig) -> dict[str, tuple[bool, str, Callable[..., Any]]]:
    class Guard(core.NetworkBackend):
        inner = core.SyncBackend()

        def connect_tcp(self, host: str, port: int, *a: Any, **k: Any) -> Any:
            return self.inner.connect_tcp(vet(host, port), port, *a, **k)

    def private_attr(**client: Any) -> Any:
        transport = hx.HTTPTransport(verify=rig.trusted)
        transport._pool._network_backend = Guard()
        return hx.Client(transport=transport, **client)

    class Body(hx.SyncByteStream):
        def __init__(self, stream: Any) -> None:
            self.stream = stream

        def __iter__(self) -> Any:
            yield from self.stream

        def close(self) -> None:
            self.stream.close()

    class Pooled(hx.BaseTransport):  # the whole custom transport; it does not map exceptions
        pool = None

        def handle_request(self, request: Any) -> Any:
            self.pool = self.pool or core.ConnectionPool(
                ssl_context=rig.trusted, network_backend=Guard())  # fmt: skip
            url = request.url
            sent = core.Request(
                request.method, core.URL(scheme=url.raw_scheme, host=url.raw_host, port=url.port,
                target=url.raw_path), headers=request.headers.raw, content=request.stream,
                extensions=request.extensions)  # fmt: skip
            got = self.pool.handle_request(sent)
            return hx.Response(got.status, headers=got.headers, stream=Body(got.stream),
                               extensions=got.extensions)  # fmt: skip

    class Rewrite(hx.HTTPTransport):  # connect to the address, say the name in SNI and Host
        def handle_request(self, request: Any) -> Any:
            name = request.url.host
            address = vet(name, request.url.port or 443)
            new = hx.Request(request.method, request.url.copy_with(host=address),
                             headers=request.headers, stream=request.stream,
                             extensions={**request.extensions, "sni_hostname": name})  # fmt: skip
            return super().handle_request(new)

    return {
        "private _pool._network_backend": (False, "private attribute", private_attr),
        f"{core.__name__} network_backend + custom transport": (
            True,
            f"{core.__name__}.ConnectionPool(network_backend=) under a BaseTransport; its errors stay httpcore's",
            lambda **c: hx.Client(transport=Pooled(), **c),
        ),  # fmt: skip
        "rewrite URL to the address + sni_hostname": (
            True,
            "BaseTransport subclass and the sni_hostname request extension",
            lambda **c: hx.Client(transport=Rewrite(verify=rig.trusted), **c),
        ),  # fmt: skip
    }
