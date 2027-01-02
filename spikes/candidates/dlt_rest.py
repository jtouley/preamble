# /// script
# requires-python = "==3.13.*"
# dependencies = ["aiohttp==3.14.3", "dlt==1.34.0"]
# ///
"""dlt 1.34: the declarative `rest_api` source for pages, the `filesystem` source for files.

`link` and `number` are `rest_api` configuration (`json_link` and `page_number` paginators). A file has no
operation of its own: `get` is the `filesystem` source over https (fsspec, the `http` extra) with the documented
"copy files locally" step, a three line function around `fsspec.download`. Both load into the `filesystem`
destination, a folder in `out`. Success is `pipeline.run` returning; a failed job raises by default.

dlt has no setting here for a size limit, checksum, robots rules, rate or allowed hosts, so none is set.
"""

import os
from typing import Any
from urllib.parse import urlsplit

from spikes.common.candidate import Task, each, run

# Telemetry off. Uncompressed load files, so that what was written can be read as it is.
os.environ["RUNTIME__DLTHUB_TELEMETRY"] = "false"
os.environ["NORMALIZE__DATA_WRITER__DISABLE_COMPRESSION"] = "true"


def pages(task: Task) -> Any:
    """The whole of one source's configuration."""
    from dlt.sources.rest_api import rest_api_source

    url = urlsplit(task.urls[0])
    headers = task.sent_headers
    client: dict[str, Any] = {"base_url": f"{url.scheme}://{url.netloc}", "headers": headers}
    for name in list(task.secret_headers)[:1]:  # `auth` takes one key, and redacts it
        key = headers.pop(name)
        client["auth"] = {"type": "api_key", "name": name, "api_key": key, "location": "header"}
    if task.op == "link":
        paginator = {"type": "json_link", "next_url_path": f"'{task.link}'"}
        selector = task.records
    else:
        paginator = {"type": "page_number", "base_page": 1, "total_path": None}
        paginator["page_param"] = task.param
        selector = task.items
    endpoint = {"path": task.urls[0], "paginator": paginator, "data_selector": selector}
    return rest_api_source({"client": client, "resources": [{"name": "page", "endpoint": endpoint}]})


def files(task: Task, url: str) -> Any:
    from dlt.sources.filesystem import filesystem

    def copy(item: Any) -> Any:
        item.fsspec.download(item["file_url"], str(task.file_for(url)))
        return item

    folder, name = url.rsplit("/", 1)
    return filesystem(
        bucket_url=folder, file_glob=name, client_kwargs={"headers": task.sent_headers}
    ).add_map(copy)


def handle(task: Task) -> None:
    import dlt

    pipeline = dlt.pipeline(
        pipeline_name="spike",
        pipelines_dir=str(task.state),
        destination=dlt.destinations.filesystem(str(task.out / "loaded")),
        dataset_name="source",
    )
    if task.op == "get":
        each(task.urls, lambda url: pipeline.run(files(task, url)))
    else:
        pipeline.run(pages(task))


if __name__ == "__main__":
    run(handle)
