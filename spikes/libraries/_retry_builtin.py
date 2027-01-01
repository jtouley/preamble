"""Each retry library as far as its own settings go: wait as asked, at most 60 s, 50 s in all, 4 tries."""

import httpx
import stamina
import tenacity
import urllib3
from httpx_retries import Retry, RetryTransport

CAP, TOTAL, TRIES = 60, 50, 4
POOL = urllib3.PoolManager()
PLAIN = httpx.Client()


def status(url: str, method: str) -> None:
    PLAIN.request(method, url).raise_for_status()


def with_tenacity(url: str, method: str = "GET", paid: bool = False) -> None:
    if method != "GET" or paid:  # nothing is retried that is not wrapped
        return status(url, method)
    tenacity.Retrying(
        retry=tenacity.retry_if_exception_type(httpx.HTTPStatusError), reraise=True,
        wait=tenacity.wait_random_exponential(multiplier=1, max=CAP),
        stop=tenacity.stop_after_attempt(TRIES) | tenacity.stop_before_delay(TOTAL),
    )(status, url, method)  # fmt: skip


def with_stamina(url: str, method: str = "GET", paid: bool = False) -> None:
    if method != "GET" or paid:
        return status(url, method)
    for attempt in stamina.retry_context(on=httpx.HTTPStatusError, attempts=TRIES,
                                         timeout=TOTAL, wait_initial=1, wait_max=CAP):  # fmt: skip
        with attempt:
            status(url, method)


HTTPX_RETRY = Retry(total=TRIES - 1, backoff_factor=1, max_backoff_wait=CAP, total_timeout=TOTAL,
                    status_forcelist=[429, 500, 503])  # fmt: skip
RETRYING = httpx.Client(transport=RetryTransport(retry=HTTPX_RETRY))


def with_httpx_retries(url: str, method: str = "GET", paid: bool = False) -> None:
    once = {"retry": Retry(total=0)} if paid else {}
    RETRYING.request(method, url, extensions=once).raise_for_status()


def with_urllib3(url: str, method: str = "GET", paid: bool = False) -> None:
    retry = urllib3.Retry(total=TRIES - 1, status_forcelist=[429, 500, 503], backoff_factor=1,
                          backoff_jitter=1, backoff_max=CAP, retry_after_max=CAP)  # fmt: skip
    got = POOL.request(method, url, retries=False if paid else retry)
    if got.status >= 400:
        raise RuntimeError(got.status)


BUILTIN = {"tenacity": with_tenacity, "stamina": with_stamina,
           "httpx-retries": with_httpx_retries, "urllib3.Retry": with_urllib3}  # fmt: skip
