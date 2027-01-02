"""The spike's publisher, answering as the query says, and a clock that sleeps without waiting."""

import time
from urllib.parse import parse_qs, urlsplit

from spikes.common.publisher import Handler, Publishers, State


class Scripted(Handler):
    """?run=X&status=503&fails=1&after=7: answer `status` `fails` times per run, then 200."""

    disable_nagle_algorithm = True  # or every answer costs 40 ms

    def do_GET(self) -> None:
        self.seen = type("Seen", (), {"status": 0, "sent": 0})()
        query = {k: v[0] for k, v in parse_qs(urlsplit(self.path).query).items()}
        if self.server.state.count(query["run"]) > int(query.get("fails", 999)):
            return self.answer(b"ok")
        extra = {"Retry_After": query["after"]} if "after" in query else {}
        return self.answer(b"no", int(query["status"]), "text/plain", **extra)

    do_POST = do_GET


def serve() -> tuple[State, str]:
    state = State()
    server = Publishers(state)
    server.RequestHandlerClass = Scripted
    server.start()
    return state, f"http://127.0.0.1:{server.server_port}/"


class Clock:
    def __init__(self) -> None:
        self.ahead, self.slept = 0.0, []
        monotonic, wall = time.monotonic, time.time
        time.monotonic = lambda: monotonic() + self.ahead  # type: ignore[assignment]
        time.time = lambda: wall() + self.ahead  # type: ignore[assignment]
        time.sleep = self.sleep  # type: ignore[assignment]

    def sleep(self, seconds: float) -> None:
        self.slept.append(float(seconds))
        self.ahead += seconds
