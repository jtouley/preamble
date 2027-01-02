# /// script
# requires-python = "==3.13.*"
# dependencies = ["airbyte-cdk==7.53.0"]
# ///
"""Airbyte CDK 7.53: a declarative manifest, read in process by `source-declarative-manifest`.
`link` is `CursorPagination`, `number` is `PageIncrement`, `get` is `file_uploader`. The uploader starts from a
record, so a parent stream reads an index at health.example that echoes the wanted address: that extra request is
part of the spike, not of the tool. Success is the entry point returning; a stream that failed makes it raise.
On: DEPLOYMENT_MODE=cloud (the CDK's filter against private addresses; it holds no allowlist of hosts),
`max_file_size_bytes`, `HTTPAPIBudget`, `WaitTimeFromHeader` and `airbyte_secret`. The CDK has no checksum or
robots setting. Messages go to `out`. The config holds the secrets, so it is kept in a temporary folder. No
state is passed back in: the state of these streams has no cursor, so no page to resume from.
"""

import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

from spikes.common.candidate import Task, run

INDEX = "https://health.example/files/index.json"


def requester(url: str, headers: dict[str, str]) -> dict[str, Any]:
    retry_after = {"type": "WaitTimeFromHeader", "header": "Retry-After"}
    handler = {"type": "DefaultErrorHandler", "backoff_strategies": [retry_after]}
    return {"type": "HttpRequester", "url": url, "request_headers": headers, "error_handler": handler}


def stream(task: Task, headers: dict[str, str]) -> dict[str, Any]:
    """The whole of one source's configuration."""
    selector: dict[str, Any] = {"type": "RecordSelector"}
    retriever: dict[str, Any] = {"type": "SimpleRetriever", "record_selector": selector}
    made = {"type": "DeclarativeStream", "name": "files", "retriever": retriever}
    made["schema_loader"] = {"type": "InlineSchemaLoader", "schema": {"type": "object"}}
    if task.op == "get":
        field = "files"
        target = {"X-Spike-Target": "{{ stream_partition['url'] }}"}
        retriever["requester"] = requester(INDEX, target)
        router = {"type": "ListPartitionRouter", "cursor_field": "url"}
        retriever["partition_router"] = {**router, "values": "{{ config['urls'] }}"}
        made["file_uploader"] = {
            "type": "FileUploader",
            "requester": requester("{{ stream_slice.extra_fields['download_target'] }}", headers),
            "download_target_extractor": {"type": "DpathExtractor", "field_path": ["url"]},
            "max_file_size_bytes": task.max_bytes,
        }
    else:
        retriever["requester"] = requester("{{ config['urls'][0] }}", headers)
        paginator = retriever["paginator"] = {"type": "DefaultPaginator"}
        if task.op == "link":
            field = task.records
            paginator["page_token_option"] = {"type": "RequestPath"}
            paginator["pagination_strategy"] = {
                "type": "CursorPagination",
                "cursor_value": f"{{{{ response.get('{task.link}') }}}}",
                "stop_condition": f"{{{{ not response.get('{task.link}') }}}}",
            }
        else:
            field = task.items
            option = {"type": "RequestOption", "inject_into": "request_parameter"}
            paginator["page_token_option"] = {**option, "field_name": task.param}
            strategy = {"type": "PageIncrement", "start_from_page": 1, "inject_on_first_request": True}
            paginator["pagination_strategy"] = strategy
    selector["extractor"] = {"type": "DpathExtractor", "field_path": [field]}
    return made


def manifest(task: Task) -> tuple[dict[str, Any], dict[str, Any]]:
    headers = {"User-Agent": task.user_agent, **task.headers}
    config: dict[str, Any] = {"urls": task.urls}
    properties: dict[str, Any] = {"urls": {"type": "array"}}
    for n, (name, variable) in enumerate(task.secret_headers.items()):
        config[f"secret_{n}"] = os.environ[variable]
        properties[f"secret_{n}"] = {"type": "string", "airbyte_secret": True}
        headers[name] = f"{{{{ config['secret_{n}'] }}}}"
    spec = {"type": "object", "properties": properties}
    made: dict[str, Any] = {"type": "DeclarativeSource", "version": "7.53.0"}
    made["check"] = {"type": "CheckStream", "stream_names": ["files"]}
    made["streams"] = [stream(task, headers)]
    made["spec"] = {"type": "Spec", "connection_specification": spec}
    if task.interval_s:
        rate = {"type": "Rate", "limit": 1, "interval": f"PT{task.interval_s}S"}
        policy = {"type": "MovingWindowCallRatePolicy", "rates": [rate], "matchers": []}
        made["api_budget"] = {"type": "HTTPAPIBudget", "policies": [policy]}
    return made, config


def handle(task: Task) -> None:
    files = task.out / "files"
    files.mkdir(exist_ok=True)
    os.environ["AIRBYTE_STAGING_DIRECTORY"] = str(files)
    os.environ["DEPLOYMENT_MODE"] = "cloud"
    from airbyte_cdk.cli.source_declarative_manifest._run import run as read_manifest

    source, config = manifest(task)
    catalog = {"name": "files", "json_schema": {}, "supported_sync_modes": ["full_refresh"]}
    wanted = {"stream": catalog, "sync_mode": "full_refresh", "destination_sync_mode": "append"}
    with tempfile.TemporaryDirectory() as held:
        given = {"config": config, "catalog": {"streams": [wanted]}, "manifest-path": source}
        sys.argv = ["source-declarative-manifest", "read"]
        for name, value in given.items():
            path = Path(held, f"{name}.json")
            path.write_text(json.dumps(value))
            sys.argv += [f"--{name}", str(path)]
        messages, stdout = task.out / f"messages-{os.getpid()}.jsonl", os.dup(1)
        with messages.open("wb") as said:
            os.dup2(said.fileno(), 1)
            try:
                read_manifest()
            finally:
                sys.stdout.flush()
                os.dup2(stdout, 1)
                os.write(1, messages.read_bytes())


if __name__ == "__main__":
    run(handle)
