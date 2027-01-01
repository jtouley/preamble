# /// script
# requires-python = "==3.13.*"
# dependencies = ["coffeedata @ git+https://github.com/jtouley/coffee-data-tracker@4b806b17f540924f82e9c0dd9b2f84611c3b9742"]
# ///
"""Baseline: Coffee's `PoliteClient`, unchanged, at the pinned commit.

It returns a response and keeps no bytes, so this script writes the body it was given. Its storefront adapters parse
as they page and hold no raw page, so pagination is not asked of it. robots.txt is always read: there is no switch.
"""

from spikes.common.candidate import Task, Unsupported, each, run


def handle(task: Task) -> None:
    from coffeedata.http import PoliteClient

    if task.op != "get":
        raise Unsupported("its adapters parse products as they page, and keep no page as sent")
    if task.secret_headers:
        raise Unsupported("the client sends no headers of a caller's choosing")
    with PoliteClient(min_interval=task.interval_s, max_response_bytes=task.max_bytes) as client:

        def get(url: str) -> None:
            response = client.get(url)
            response.raise_for_status()
            task.file_for(url).write_bytes(response.content)

        each(task.urls, get)


if __name__ == "__main__":
    run(handle)
