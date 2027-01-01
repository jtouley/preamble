# /// script
# requires-python = "==3.13.*"
# dependencies = ["odcs-covenant @ git+https://github.com/jtouley/covenant@424cf77d2555ac6da8a5a827bbcece094566783b"]
# ///
"""Baseline: Covenant's own fetcher, checkpoint and `json_api` adapter type, unchanged, at the pinned commit.

One host per source and no redirects are its rules, so a task's other hosts cannot be expressed. Numbered pages are
not one of its three ways to the next page. It reads no robots.txt: its documentation says so.
"""

from datetime import timedelta
from functools import partial

from spikes.common.candidate import Task, Unsupported, each, run


def handle(task: Task) -> None:
    import httpx
    from covenant.lake import fetch
    from covenant.lake.checkpoint import Crawl
    from covenant.lake.sources import Context, Request, Source, adapter_type
    from covenant.lake.store import write_raw

    if task.op == "number":
        raise Unsupported("json_api follows a link, a cursor or an offset; not a page number")
    url = task.urls[0]
    source = Source(
        id="spike", title="Spike", endpoint_template=url.split("?")[0], adapter="json_api",
        source={"next": {"link": task.link}}, max_bytes=task.max_bytes,
        requests_per_second=10, min_interval_seconds=task.interval_s,
    )  # fmt: skip
    request = Request(headers={**task.sent_headers, "Accept-Encoding": "identity"})
    crawl = Crawl(task.out, "spike", "one scope", "1", partial(write_raw, task.out), request,
                  resume_within_s=timedelta(hours=1).total_seconds())  # fmt: skip
    with httpx.Client(timeout=30) as client:
        get = crawl.wrap(lambda at: fetch.get(task.out, source, at, client, request))
        if task.op == "get":
            each(task.urls, get)
        else:
            context = Context(task.out, source)
            adapter_type(source).pages(context, {"period": "snapshot"}, get)
    crawl.complete()


if __name__ == "__main__":
    run(handle)
