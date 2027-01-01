# /// script
# requires-python = "==3.13.*"
# dependencies = [
#   "protego==0.7.0",
#   "httpx==0.28.1",
#   "coffeedata @ git+https://github.com/jtouley/coffee-data-tracker@4b806b17f540924f82e9c0dd9b2f84611c3b9742",
# ]
# [tool.uv]
# # only coffeedata.http is imported, so the project's pipeline dependencies are left out
# override-dependencies = [
#   "duckdb; sys_platform == 'never'", "dbt-duckdb; sys_platform == 'never'",
#   "anthropic; sys_platform == 'never'", "mcp; sys_platform == 'never'",
#   "jinja2; sys_platform == 'never'", "rapidfuzz; sys_platform == 'never'",
#   "pyarrow; sys_platform == 'never'", "huggingface-hub; sys_platform == 'never'",
#   "pydantic; sys_platform == 'never'", "pyyaml; sys_platform == 'never'",
# ]
# ///
"""robots.txt parsers against one table of RFC 9309 cases."""

import multiprocessing
import time
from typing import Any
from urllib.robotparser import RobotFileParser

from coffeedata.http import robots_rules
from protego import Protego

from spikes.libraries._report import Report
from spikes.libraries._robots_cases import AGENT, CASES, HOST


def protego(body: str) -> tuple[Any, Any]:
    p = Protego.parse(body)
    return lambda url: p.can_fetch(url, AGENT), lambda: p.crawl_delay(AGENT)


def stdlib(body: str) -> tuple[Any, Any]:
    p = RobotFileParser()
    p.parse(body.splitlines())
    return lambda url: p.can_fetch(AGENT, url), lambda: p.crawl_delay(AGENT)


def coffee(body: str) -> tuple[Any, Any]:
    p = robots_rules(200, body)
    return p.can_fetch, lambda: p.crawl_delay


LIBRARIES = {"protego": protego, "urllib.robotparser": stdlib, "coffeedata.RobotsRules": coffee}


def timed(parse: Any, body: str, url: str, queue: Any) -> None:
    start = time.perf_counter()
    allowed = parse(body)[0](url)
    queue.put((time.perf_counter() - start, allowed))


def bounded(parse: Any, body: str, url: str, limit: float = 10) -> tuple[float | None, bool | None]:
    context = multiprocessing.get_context("fork")
    queue = context.Queue()
    child = context.Process(target=timed, args=(parse, body, url, queue))
    child.start()
    child.join(limit)
    if child.is_alive():
        child.kill()
        child.join()
        return None, None
    return queue.get()


def rules(report: Report, library: str, parse: Any) -> None:
    for name, section, body, wanted in CASES:
        can = parse(body)[0]
        wrong = [f"{path} should be {'allowed' if ok else 'refused'}"
                 for path, ok in wanted.items() if can(HOST + path) != ok]  # fmt: skip
        report.add(library, name, not wrong,
                   f"RFC 9309 {section}" + (f": {'; '.join(wrong)}" if wrong else ""))  # fmt: skip


def delays(report: Report, library: str, parse: Any) -> None:
    delay = parse(f"User-agent: {AGENT}\nCrawl-delay: 2.5\nDisallow: /x\n")[1]()
    report.add(library, "crawl_delay", delay is not None and float(delay) == 2.5,
               "a delay of 2.5; not in RFC 9309 (2.2.4 allows extra records)", delay)  # fmt: skip
    whole = parse(f"User-agent: {AGENT}\nCrawl-delay: 2\nDisallow: /x\n")[1]()
    report.add(library, "crawl_delay_whole_number", whole is not None and float(whole) == 2,
               "a delay of 2", whole)  # fmt: skip


def wildcards(report: Report, library: str, parse: Any) -> None:
    for stars in (8, 12):
        body = f"User-agent: *\nDisallow: /{'*a' * stars}*!\n"
        seconds, allowed = bounded(parse, body, f"{HOST}/{'a' * 200}")
        report.add(library, f"backtracking_{stars}_wildcards",
                   seconds is not None and seconds < 1 and allowed is True,
                   "200-character path, killed after 10 s" if seconds is None
                   else f"200-character path, allowed={allowed}",
                   None if seconds is None else round(seconds, 5))  # fmt: skip


def size(report: Report, library: str, parse: Any) -> None:
    lines = "".join(f"Disallow: /section/{n:06d}/private\n" for n in range(16000))
    body = f"User-agent: *\n{lines}Disallow: /last\n"
    start = time.perf_counter()
    can = parse(body)[0]
    refused = not can(f"{HOST}/last")
    first = time.perf_counter() - start
    start = time.perf_counter()
    for n in range(100):
        can(f"{HOST}/page/{n}")
    each = (time.perf_counter() - start) * 10
    report.add(library, "file_500KB", refused, f"RFC 9309 2.5: {len(body) // 1024} KiB; last "
               f"rule {'read' if refused else 'lost'}; parse {first:.2f} s, then "
               f"{each:.2f} ms per question", round(first, 3))  # fmt: skip


def main() -> None:
    report = Report("robots", "protego", "coffeedata")
    for library, parse in LIBRARIES.items():
        for ask in (rules, delays, wildcards, size):
            ask(report, library, parse)
    report.add("coffeedata.RobotsRules", "token_is_an_argument", False,
               "ROBOTS_TOKENS is a module constant; every case above had to use that token")  # fmt: skip
    report.save()


main()
