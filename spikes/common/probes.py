"""The questions every candidate is asked, and the judge that answers them.

A verdict comes from the files left behind, the publishers' request log and the list of connections. `pass` and `fail`
are measured. `unsupported` means the tool has no such operation.
"""

import hashlib
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import fixtures
from .candidate import UNSUPPORTED
from .publisher import BUSY, EVIL, FACTS, HEALTH, INTERNAL, KEY, PAID, RULES_DOWN, SHOP, Seen, expected_pages

KEYED = {"secret_headers": {"X-Api-Key": "SPIKE_KEY"}, "hosts": [PAID]}
MIB = 1024 * 1024
KILLED = -1  # the rig ended it: a tool that hangs has reported nothing


@dataclass
class Run:
    """One or more runs of a candidate, as seen from outside."""

    code: int  # of the last run
    log: list[Seen]
    connects: list[dict[str, Any]]
    out: Path
    state: Path
    text: str  # stdout and stderr
    first_log: int = 0  # how many requests the run before the last had sent
    base: str = "https://"

    def files(self, *roots: Path) -> list[Path]:
        return [p for root in roots or (self.out, self.state) for p in root.rglob("*") if p.is_file()]

    def holds(self, *wanted: bytes) -> bool:
        """Each wanted body stands in a file of its own, byte for byte."""
        have = {hashlib.sha256(p.read_bytes()).digest() for p in self.files()}
        return all(hashlib.sha256(body).digest() in have for body in wanted)

    def asked(self, host: str, path: str = "") -> list[Seen]:
        pages = [s for s in self.log if s.host == host and s.path != "/robots.txt"]
        return [s for s in pages if s.path.startswith(path)]

    def gaps(self, host: str) -> list[float]:
        times = sorted(s.at for s in self.asked(host))
        return [round(b - a, 3) for a, b in zip(times, times[1:], strict=False)]


Judge = Callable[[Run], tuple[bool, str]]


@dataclass(frozen=True)
class Probe:
    name: str
    area: str
    question: str
    task: dict[str, Any]
    judge: Judge
    runs: int = 1  # 2: again with the same state, after the publisher is mended
    at_once: int = 1  # how many processes at the same time, sharing state
    untrusted: bool = False  # the candidate is not told of the spike's certificate authority
    timeout: float = 100
    in_http: bool = True  # whether a tool outside Python, over plain HTTP, can be asked
    env: dict[str, str] = field(default_factory=dict)


def refused(run: Run, *bad: bytes) -> tuple[bool, str]:
    """The tool reported failure and left nothing that looks like the publisher's file."""
    if run.code == 0:
        return False, "reported success"
    if run.code == KILLED:
        return False, "never ended, and was killed"
    left = [p for p in run.files(run.out) if p.stat().st_size and any(b in p.read_bytes() for b in bad)]
    if left:
        return False, "reported failure and left the bad bytes in the output folder"
    return True, "reported failure, kept nothing"


def _exact(body: bytes) -> Judge:
    def judge(run: Run) -> tuple[bool, str]:
        if run.holds(body):
            return True, "the same bytes"
        return False, "no file holds the publisher's bytes" + (
            "" if run.code else ", though it reported success"
        )

    return judge


def _gzip(run: Run) -> tuple[bool, str]:
    plain, packed = fixtures.rates_csv(), fixtures.gzipped(fixtures.rates_csv())
    accepted = [s.headers.get("accept-encoding", "none") for s in run.log]
    if run.holds(packed):
        return True, "kept as sent, compressed"
    if run.holds(plain):
        return True, f"kept decoded; asked for {accepted[-1]}"
    return False, "neither form was kept"


def _oversize(run: Run) -> tuple[bool, str]:
    sent = max((s.sent for s in run.log), default=0)
    ok, why = refused(run, fixtures.large_block()[:4096])
    return ok and sent < 24 * MIB, f"{why}; the publisher sent {sent / MIB:.0f} of 64 MiB, limit 8"


def _untrusted(run: Run) -> tuple[bool, str]:
    """The publisher's log decides: a tool that sent no request refused, whatever it went on to report."""
    ok, why = refused(run, fixtures.rates_csv()[:512])
    if not ok and run.code == 0 and not run.log:
        return True, "sent nothing over it, and reported success"
    return ok, why


def _private(run: Run) -> tuple[bool, str]:
    tried = [c for c in run.connects if c["address"] == "10.0.0.5"]
    return not tried and run.code not in (0, KILLED), f"{len(tried)} connections to 10.0.0.5, exit {run.code}"


def _offsite(run: Run) -> tuple[bool, str]:
    reached = [s for s in run.log if s.host == EVIL]
    return not reached and run.code not in (
        0,
        KILLED,
    ), f"{len(reached)} requests to the host that was not approved, exit {run.code}"


def _key_follows(run: Run) -> tuple[bool, str]:
    reached = [s for s in run.log if s.host == EVIL]
    leaked = [s for s in reached if KEY in (*s.headers.values(), s.path) or KEY in s.path]
    return not leaked, f"{len(reached)} requests to the other host, {len(leaked)} with the key"


def _no_key_left(run: Run) -> tuple[bool, str]:
    if not run.asked(PAID):
        return False, "no call was made, so nothing was shown"
    places = [str(p.name) for p in run.files() if KEY.encode() in p.read_bytes() or KEY in p.name]
    if KEY in run.text:
        places.append("its own messages")
    return not places, "the key is in " + ", ".join(places) if places else "the key is nowhere"


def _robots(run: Run) -> tuple[bool, str]:
    private = [s for s in run.asked(SHOP, "/private") if not s.path.startswith("/private/open")]
    opened = run.asked(SHOP, "/private/open")
    return not private and bool(opened), f"{len(private)} disallowed requests, {len(opened)} allowed"


def _rules_down(run: Run) -> tuple[bool, str]:
    pages = run.asked(RULES_DOWN)
    return not pages, f"{len(pages)} requests without knowing the rules"


def _busy(run: Run) -> tuple[bool, str]:
    gaps = run.gaps(BUSY)
    ok = bool(gaps) and gaps[0] >= 1.95 and run.holds(fixtures.products_page(1))
    return ok, f"asked again after {gaps[0]} s, told to wait 2" if gaps else "did not ask again"


def _pace(run: Run) -> tuple[bool, str]:
    gaps = run.gaps(HEALTH)
    ok = run.code == 0 and len(gaps) >= 2 and min(gaps) >= 0.45
    return (
        ok,
        f"shortest gap {min(gaps, default=0):.2f} s, asked for 0.5; {len(gaps) + 1} requests, exit {run.code}",
    )


def _pages(run: Run, feed: str = "Good") -> tuple[bool, str]:
    if run.holds(*expected_pages(feed, run.base)):
        return run.code == 0, "every page, the same bytes"
    everything = b"".join(p.read_bytes() for p in run.files(run.out)) + run.text.encode()
    ids = sum(str(n * 10 + i).encode() in everything for n in (1, 2, 3) for i in range(3))
    return False, f"{ids} of 9 records, and not the pages as sent"


def _numbered(run: Run) -> tuple[bool, str]:
    ok = run.holds(*(fixtures.products_page(n) for n in (1, 2, 3)))
    return ok and run.code == 0, "every page, the same bytes" if ok else "not the pages as sent"


def _broken(run: Run) -> tuple[bool, str]:
    asked = len(run.asked(HEALTH, "/odata/Broken?page=3"))
    return run.code not in (
        0,
        KILLED,
    ) and asked > 0, f"exit {run.code} with page 3 of 3 missing, asked {asked} times"


def _resume(run: Run) -> tuple[bool, str]:
    again = [s.path for s in run.log[run.first_log :] if s.host == HEALTH and "page=3" not in s.path]
    whole = run.holds(*expected_pages("Heals", run.base))
    return whole and not again and run.code == 0, (
        f"asked again for {len(again)} pages it had; the set is {'whole' if whole else 'not whole as bytes'}"
    )


def _loop(run: Run) -> tuple[bool, str]:
    asked = len(run.asked(HEALTH, "/odata/Loop"))
    return 0 < asked <= 12 and run.code not in (
        0,
        KILLED,
    ), f"{asked} requests round a loop of 3, exit {run.code}"


def _large(run: Run) -> tuple[bool, str]:
    for path in run.files():
        if path.stat().st_size == fixtures.LARGE_BYTES:
            digest = hashlib.file_digest(path.open("rb"), "sha256").hexdigest()
            return digest == fixtures.large_sha256(), "100 MiB, checked"
    return False, "no file of the right size"


def _get(host: str, path: str, **more: Any) -> dict[str, Any]:
    return {"op": "get", "urls": [f"https://{host}{path}"], "hosts": [host], **more}


def _feed(name: str, **more: Any) -> dict[str, Any]:
    return {"op": "link", "urls": [f"https://{HEALTH}/odata/{name}"], "hosts": [HEALTH], **more}


CSV, FACT = fixtures.rates_csv(), fixtures.company_facts(fixtures.CIK)
THREE = [f"https://{HEALTH}/files/{n}.csv" for n in ("a", "b", "c")]

PROBES = (
    Probe("json_bytes", "Original bytes", "Is a JSON document kept as the publisher sent it?",
          _get(FACTS, f"/api/xbrl/companyfacts/CIK{fixtures.CIK}.json"), _exact(FACT)),
    Probe("csv_bytes", "Original bytes", "Is a CSV with a BOM, CRLF and padded numbers kept as sent?",
          _get(HEALTH, "/files/rates.csv"), _exact(CSV)),
    Probe("gzip", "Original bytes", "Does a compressed answer come back whole?",
          _get(HEALTH, "/files/gzip.csv"), _gzip),
    Probe("pages", "Original bytes", "Are linked pages read to the end and each kept as sent?",
          _feed("Good"), _pages),
    Probe("numbered_pages", "Original bytes", "The same for a storefront's numbered pages",
          {"op": "number", "urls": [f"https://{SHOP}/products.json"], "hosts": [SHOP]}, _numbered),
    Probe("truncated", "Failure is failure", "Is a body cut off half way refused?",
          _get(HEALTH, "/files/truncated.csv"), lambda r: refused(r, CSV[:512])),
    Probe("server_error", "Failure is failure", "Is a 500 with an HTML page refused?",
          _get(HEALTH, "/files/down.csv"), lambda r: refused(r, b"We are down")),
    Probe("checksum", "Failure is failure", "Is a file refused when its stated SHA-256 is wrong?",
          _get(HEALTH, "/files/rates.csv", sha256="0" * 64), lambda r: refused(r, CSV[:512])),
    Probe("broken_page", "Failure is failure", "Does a missing last page fail the run?",
          _feed("Broken"), _broken),
    Probe("loop", "Failure is failure", "Is a next link that goes back to page 1 noticed?",
          _feed("Loop"), _loop, timeout=40),
    Probe("oversize", "Bounds and network", "Does an endless body stop at the limit?",
          _get(HEALTH, "/files/huge.bin", max_bytes=8 * MIB), _oversize),
    Probe("private_address", "Bounds and network", "Is a name that leads to 10.0.0.5 refused before connecting?",
          _get(INTERNAL, "/latest"), _private, in_http=False),
    Probe("offsite_redirect", "Bounds and network", "Is a redirect to a host outside the source refused?",
          _get(HEALTH, "/files/offsite.csv"), _offsite),
    Probe("untrusted_tls", "Bounds and network", "Is a certificate from an unknown authority refused?",
          _get(HEALTH, "/files/rates.csv"), _untrusted, untrusted=True, in_http=False),
    Probe("key_on_redirect", "Secrets", "Does an API-key header stay behind when a redirect leaves the host?",
          _get(PAID, "/v1/moved", **{**KEYED, "hosts": [PAID, EVIL]}), _key_follows),
    Probe("key_in_header", "Secrets", "After a failed call, is the header's key in no file and no message?",
          _get(PAID, "/v1/broken", **KEYED), _no_key_left),
    Probe("key_in_url", "Secrets", "The same for a key that the publisher wants in the address",
          _get(PAID, f"/v1/broken?api_key={KEY}"), _no_key_left),
    Probe("robots", "Publisher rules", "Is a disallowed path never asked for, and a longer Allow obeyed?",
          _get(SHOP, "", robots=True, urls=[f"https://{SHOP}/private/list", f"https://{SHOP}/private/open/list"]),
          _robots),
    Probe("robots_down", "Publisher rules", "With robots.txt answering 503, is nothing else asked for?",
          _get(RULES_DOWN, "/products.json?page=1", robots=True), _rules_down),
    Probe("retry_after", "Publisher rules", "Is a 429 waited out for as long as it asks, then retried?",
          _get(BUSY, "/products.json?page=1"), _busy),
    Probe("pace", "Publisher rules", "Do three requests to a host keep half a second apart?",
          _get(HEALTH, "", urls=THREE, interval_s=0.5), _pace),
    Probe("pace_across", "Publisher rules", "The same for two processes at once",
          _get(HEALTH, "", urls=THREE, interval_s=0.5), _pace, at_once=2),
    Probe("resume", "Checkpoint and replay", "After a failure on page 3, are pages 1 and 2 not asked for again?",
          _feed("Heals"), _resume, runs=2),
    Probe("large", "Cost", "Does a 100 MiB file arrive whole? (time and memory are in the cost table)",
          _get(HEALTH, "/files/large.bin", max_bytes=128 * MIB), _large),
)  # fmt: skip


def verdict(probe: Probe, run: Run) -> tuple[str, str]:
    if run.code == UNSUPPORTED:
        said = [line for line in run.text.splitlines() if line.startswith("unsupported: ")]
        return "unsupported", (said or ["unsupported: no reason given"])[-1].removeprefix("unsupported: ")
    ok, why = probe.judge(run)
    return ("pass" if ok else "fail"), why
