# /// script
# requires-python = "==3.13.*"
# dependencies = ["scrapy==2.20.0"]
# ///
"""Scrapy 2.20: one generic spider, with each policy the task states turned on by a setting.

Certificate checking is off by default in Scrapy, so it is turned on here. Success means the crawl's
finish reason is "finished" and its stats count no ERROR log record. A request dropped by the
offsite or robots.txt middleware is not an error to Scrapy, so it does not fail the run.
"""

import sys
from collections.abc import AsyncIterator, Iterator
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from spikes.common.candidate import Task, run


def with_param(url: str, name: str, value: int) -> str:
    parts = urlsplit(url)
    query = {**dict(parse_qsl(parts.query)), name: str(value)}
    return urlunsplit(parts._replace(query=urlencode(query)))


def handle(task: Task) -> None:
    import scrapy
    from scrapy.crawler import CrawlerProcess

    class Source(scrapy.Spider):
        name = "source"
        allowed_domains = task.hosts

        def ask(self, url: str, **meta: Any) -> scrapy.Request:
            return scrapy.Request(url, headers=task.sent_headers, callback=self.keep, meta=meta)

        async def start(self) -> AsyncIterator[scrapy.Request]:
            for url in task.urls:
                if task.op == "number":
                    yield self.ask(with_param(url, task.param, 1), first=url, page=1)
                else:
                    yield self.ask(url)

        def keep(self, response: Any) -> Iterator[scrapy.Request]:
            task.file_for(response.url).write_bytes(response.body)
            if task.op == "link":
                link = response.json().get(task.link)
                if link:
                    yield self.ask(response.urljoin(link))
            elif task.op == "number" and response.json()[task.items]:
                first, page = response.meta["first"], response.meta["page"] + 1
                yield self.ask(with_param(first, task.param, page), first=first, page=page)

    process = CrawlerProcess(
        {
            "USER_AGENT": task.user_agent,
            "ROBOTSTXT_OBEY": task.robots,
            "ROBOTSTXT_USER_AGENT": task.user_agent,
            "DOWNLOAD_DELAY": task.interval_s,
            "DOWNLOAD_DELAY_JITTER": 0,
            "CONCURRENT_REQUESTS_PER_DOMAIN": 1,
            "DOWNLOAD_MAXSIZE": task.max_bytes,
            "DOWNLOAD_WARNSIZE": task.max_bytes,
            "DOWNLOAD_VERIFY_CERTIFICATES": True,
            "JOBDIR": str(task.state / "job"),
            "TELNETCONSOLE_ENABLED": False,
            "REMOTE_CONTROL_ENABLED": False,
        }
    )
    crawler = process.create_crawler(Source)
    process.crawl(crawler)
    process.start()
    stats = crawler.stats.get_stats()
    if stats.get("finish_reason") != "finished" or stats.get("log_count/ERROR"):
        sys.exit(1)


if __name__ == "__main__":
    run(handle)
