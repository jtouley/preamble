"""The same four with whatever code is needed on top: its length is the finding."""

import random
import time
from email.utils import parsedate_to_datetime

import httpx
import stamina
import tenacity
import urllib3
from httpx_retries import Retry, RetryTransport

from spikes.libraries._retry_builtin import CAP, POOL, TOTAL, TRIES, status


def asked(value: str) -> float:  # used by tenacity and stamina, which do not read Retry-After
    if value.strip().isdigit():
        return float(value)
    return max(0.0, parsedate_to_datetime(value).timestamp() - time.time())


def with_tenacity(url: str, method: str = "GET", paid: bool = False) -> None:
    if method != "GET" or paid:
        return status(url, method)

    def wait(state: tenacity.RetryCallState) -> float:
        header = state.outcome.exception().response.headers.get("Retry-After")
        return asked(header) if header else random.uniform(0, 2 ** (state.attempt_number - 1))  # noqa: S311

    tenacity.Retrying(
        retry=tenacity.retry_if_exception_type(httpx.HTTPStatusError), reraise=True, wait=wait,
        stop=tenacity.stop_any(tenacity.stop_after_attempt(TRIES), tenacity.stop_before_delay(TOTAL),
                               lambda state: state.upcoming_sleep > CAP),
    )(status, url, method)  # fmt: skip


def with_stamina(url: str, method: str = "GET", paid: bool = False) -> None:
    if method != "GET" or paid:
        return status(url, method)
    tries = [0]

    def hook(exc: Exception) -> bool | float:
        if not isinstance(exc, httpx.HTTPStatusError):
            return False
        header = exc.response.headers.get("Retry-After")
        if header:
            wait = asked(header)
            return False if wait > CAP else wait
        tries[0] += 1
        return random.uniform(0, 2 ** (tries[0] - 1))  # noqa: S311

    for attempt in stamina.retry_context(on=hook, attempts=TRIES, timeout=TOTAL):
        with attempt:
            status(url, method)


class GiveUp(Exception):
    pass


class PoliteHttpx(Retry):
    def sleep(self, response: httpx.Response | Exception) -> None:
        header = getattr(response, "headers", {}).get("Retry-After")
        wait = self.parse_retry_after(header) if header else self.backoff_strategy()
        if wait > CAP or self.elapsed_sleep + wait > TOTAL:
            raise GiveUp(wait)
        time.sleep(wait)
        self.elapsed_sleep += wait


RETRYING = httpx.Client(transport=RetryTransport(retry=PoliteHttpx(
    total=TRIES - 1, backoff_factor=1, status_forcelist=[429, 500, 503])))  # fmt: skip


def with_httpx_retries(url: str, method: str = "GET", paid: bool = False) -> None:
    once = {"retry": Retry(total=0)} if paid else {}
    RETRYING.request(method, url, extensions=once).raise_for_status()


def with_urllib3(url: str, method: str = "GET", paid: bool = False) -> None:
    spent = [0.0]

    class Polite(urllib3.Retry):
        def sleep(self, response: urllib3.BaseHTTPResponse | None = None) -> None:
            wait = self.get_retry_after(response) if response else None
            if wait is None:
                wait = random.uniform(0, self.get_backoff_time())  # noqa: S311
            if wait > CAP or spent[0] + wait > TOTAL:
                raise GiveUp(wait)
            time.sleep(wait)
            spent[0] += wait

    retry = Polite(total=TRIES - 1, status_forcelist=[429, 500, 503], backoff_factor=1)
    got = POOL.request(method, url, retries=False if paid else retry)
    if got.status >= 400:
        raise RuntimeError(got.status)


GLUE = {"tenacity": (with_tenacity, asked), "stamina": (with_stamina, asked),
        "httpx-retries": (with_httpx_retries, PoliteHttpx, GiveUp),
        "urllib3.Retry": (with_urllib3, GiveUp)}  # fmt: skip
