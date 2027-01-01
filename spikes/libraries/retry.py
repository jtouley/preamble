# /// script
# requires-python = "==3.13.*"
# dependencies = [
#   "tenacity==9.2.1", "stamina==26.2.0", "urllib3==2.8.1", "httpx-retries==0.6.0", "httpx==0.28.1",
# ]
# ///
"""Retry policy: Retry-After, a cap, a total budget, full jitter, and what must not be sent twice."""

import contextlib
import inspect
import itertools
import time
from collections.abc import Callable
from email.utils import formatdate
from urllib.parse import urlencode

import stamina

from spikes.libraries._report import Report
from spikes.libraries._retry_builtin import BUILTIN
from spikes.libraries._retry_glue import GLUE
from spikes.libraries._retry_server import Clock, serve

stamina.instrumentation.set_on_retry_hooks([])
CLOCK = Clock()
STATE, BASE = serve()
RUNS = itertools.count()


def ask(fetch: Callable[..., None], method: str = "GET", paid: bool = False, **script: object) -> tuple:
    """(requests the publisher got, the waits between them)."""
    run = str(next(RUNS))
    CLOCK.slept.clear()
    CLOCK.ahead = 0.0  # datetime.now() is not faked, so each run starts from the real time
    with contextlib.suppress(Exception):  # giving up is an exception; the counts say what happened
        fetch(BASE + "?" + urlencode({"run": run, **script}), method, paid)
    return STATE.counts.get(run, 0), list(CLOCK.slept)


def measure(report: Report, library: str, fetch: Callable[..., None]) -> None:
    n, waits = ask(fetch, status=429, after=7, fails=1)
    report.add(library, "retry_after_seconds", n == 2 and sum(waits) >= 7,
               f"told 7 s; {n} requests, waited {round(sum(waits), 2)} s")  # fmt: skip
    CLOCK.ahead = 0.0  # the date has to be 30 s after the clock the run starts from
    n, waits = ask(fetch, status=503, after=formatdate(time.time() + 30, usegmt=True), fails=1)
    report.add(library, "retry_after_http_date", n == 2 and 28.5 <= sum(waits) <= 31,
               f"told a date 30 s ahead; {n} requests, waited {round(sum(waits), 2)} s")  # fmt: skip
    n, waits = ask(fetch, status=429, after=3600)
    report.add(library, "long_wait_gives_up", n == 1 and sum(waits) == 0,
               f"told 3600 s, cap 60: {n} requests, waits {[round(w) for w in waits]}")  # fmt: skip
    n, waits = ask(fetch, status=429, after=20)
    report.add(library, "total_budget", sum(waits) <= 50 and min(waits, default=20) >= 20,
               f"told 20 s each time, budget 50: {n} requests, waits "
               f"{[round(w, 1) for w in waits]}")  # fmt: skip
    firsts, thirds = [], []
    for _ in range(100):
        waits = ask(fetch, status=503)[1]
        firsts.append(waits[0] if len(waits) == 3 else 0.0)
        thirds.append(waits[-1])
    report.add(library, "full_jitter", min(thirds) < max(thirds) / 4,
               f"base 1 s: third wait in {min(thirds):.2f}..{max(thirds):.2f} s over 100 runs (full "
               f"jitter reaches down to 0); longest first wait {max(firsts):.2f} s")  # fmt: skip
    post = ask(fetch, "POST", status=503, after=1)[0]
    paid = ask(fetch, paid=True, status=503, after=1)[0]
    report.add(library, "post_sent_once", post == 1, f"{post} requests")
    report.add(library, "paid_get_can_be_sent_once", paid == 1, f"{paid} requests, opted out per call")


def main() -> None:
    report = Report("retry", "tenacity", "stamina", "urllib3", "httpx-retries", "httpx")
    for name, fetch in BUILTIN.items():
        measure(report, f"{name} settings only", fetch)
    for name, parts in GLUE.items():
        measure(report, f"{name} + glue", parts[0])
        lines = sum(len([x for x in inspect.getsource(p).splitlines() if x.strip()]) for p in parts)
        report.add(f"{name} + glue", "glue_lines", None, "non-blank lines of the adapter", lines)
    report.save()


main()
