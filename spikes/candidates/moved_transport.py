# /// script
# requires-python = "==3.13.*"
# dependencies = [
#     "health-data-registry @ git+https://github.com/jtouley/health-data-registry@b62702af9fbf7683e885efc0bd18e5915fce81d2",
#     "httpcore2==2.18.4", "protego==0.7.0", "pydantic==2.14.4", "pyyaml==6.0.5",
# ]
# ///
"""Can code that moves from a project do the work? The same prototype, with Health's own connection, address check and
link check under it, from its `fetch.py` at the pinned commit. httpcore2 is installed for its names and opens nothing.

One thing is added, since Health takes a file that was cut short as whole: the bytes are counted.
"""

import http.client
from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from typing import Any

from spikes.common.candidate import run

LIMIT = 30.0


@contextmanager
def answer(
    _pool: Any, url: str, headers: dict[str, str]
) -> Iterator[tuple[int, dict[str, str], Iterator[bytes]]]:
    from health_data_registry import fetch

    from spikes.composed.transport import CHUNK, Refused

    try:
        parts = fetch.validate_url(url, frozenset({str(fetch.urlsplit(url).hostname)}))
        host = str(parts.hostname)
        where = f"{host}{parts.path}"
        connection = fetch._GuardedHTTPSConnection(
            host, fetch.public_addresses(host), None, timeout=LIMIT, context=fetch._tls_context(proxied=False)
        )
    except fetch.FetchRefused as exc:
        raise Refused(exc.message) from None
    try:
        target = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        connection.request(
            "GET", target, headers={**headers, "Accept-Encoding": "identity", "Connection": "close"}
        )
        got = connection.getresponse()

        def body() -> Iterator[bytes]:
            left = got.length
            while chunk := got.read(CHUNK):
                left = None if left is None else left - len(chunk)
                yield chunk
            if left:
                raise Refused(f"{where} was cut short", again=True)

        yield got.status, {name.lower(): value for name, value in got.getheaders()}, body()
    except (OSError, http.client.HTTPException) as exc:
        raise Refused(f"{where}: {type(exc).__name__}", again=True) from None
    finally:
        connection.close()


if __name__ == "__main__":
    from spikes.composed import engine

    vars(engine).update(answer=answer, opened=nullcontext)
    from spikes.candidates.composed import handle

    run(handle)
