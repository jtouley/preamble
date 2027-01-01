# /// script
# requires-python = "==3.13.*"
# dependencies = ["singer-sdk==0.55.0"]
# ///
"""Singer SDK 0.55: one generic Tap with one REST stream. It needs code, not only configuration.

`link` uses the HATEOAS paginator, `number` the page-number paginator, and `get` takes a whole JSON
document as one record, which is the nearest the SDK has to fetching a file. Retries, waits and loop
detection are the SDK's defaults. The SDK's output is Singer messages on stdout, not files.
Success means the sync returned without raising.
"""

import hashlib
import json
import os
from typing import Any

from spikes.common.candidate import Task, each, run


def handle(task: Task) -> None:
    from singer_sdk import RESTStream, Tap
    from singer_sdk.pagination import BaseHATEOASPaginator, PageNumberPaginator

    class NextLink(BaseHATEOASPaginator):
        def get_next_url(self, response: Any) -> str | None:
            return response.json().get(task.link)

    class Source(RESTStream):
        name = "source"
        path = ""
        schema = {"type": "object", "properties": {}, "additionalProperties": True}

        @property
        def requests_session(self) -> Any:
            # The SDK sends prepared requests, so requests never reads REQUESTS_CA_BUNDLE.
            # Without this no test publisher is trusted; it adds no policy.
            session = super().requests_session
            session.verify = os.environ.get("REQUESTS_CA_BUNDLE", True)
            return session

        @property
        def url_base(self) -> str:
            return self.config["url"]

        @property
        def http_headers(self) -> dict:
            return task.sent_headers

        @property
        def records_jsonpath(self) -> str:
            names = {"link": task.records, "number": task.items}
            return f"$.{names[task.op]}[*]" if task.op in names else "$"

        def get_new_paginator(self) -> Any:
            if task.op == "link":
                return NextLink()
            return PageNumberPaginator(1) if task.op == "number" else None

        def get_http_request(self, *, page: Any) -> Any:
            request = super().get_http_request(page=page)
            if task.op == "link" and page.next_page_token:
                request.url = page.next_page_token.geturl()
            elif task.op == "number":
                request.params[task.param] = page.next_page_token
            return request

    class SourceTap(Tap):
        name = "tap-source"
        config_jsonschema = {"type": "object", "properties": {"url": {"type": "string"}}}

        def discover_streams(self) -> list:
            return [Source(self)]

    def sync(url: str) -> None:
        # What a Singer runner does with STATE: keep it, and hand it back on the next run.
        # Named by digest: an address may hold a key.
        kept = task.state / f"{hashlib.sha256(url.encode()).hexdigest()}.state.json"
        state = json.loads(kept.read_text()) if kept.exists() else None
        tap = SourceTap(config={"url": url}, state=state)
        try:
            tap.sync_all()
        finally:
            kept.write_text(json.dumps(tap.state))

    each(task.urls, sync)


if __name__ == "__main__":
    run(handle)
