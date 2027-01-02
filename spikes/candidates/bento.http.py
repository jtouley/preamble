# /// script
# requires-python = "==3.13.*"
# dependencies = []
# ///
"""Bento 1.22.0: the `http` processor for single files, and the `http_client` input inside
`read_until` for paginated ones, both written out by the `file` output.

Set SPIKE_BENTO to the binary. It is built from the Go module, because `go install` refuses the
module's replace directives:
  D=$(go mod download -json github.com/warpstreamlabs/bento@v1.22.0 | jq -r .Dir)
  cp -r "$D" src && chmod -R u+w src && cd src
  go build -trimpath -ldflags "-s -w" -o ../bento ./cmd/bento

Exit status is `bento run`'s own: 0 once every input has closed. A message that fails a processor
is logged and dropped, as the error handling guide shows. A page that still fails after its retries
is asked for again until `idle_timeout` closes the input. Bento treats neither as an error.
"""

import json
import os
from typing import Any

from spikes.common.candidate import Task, Unsupported, run

IDLE = "10s"


def quoted(text: str) -> str:
    """A Bloblang string literal."""
    return json.dumps(text)


def plain(url: str) -> str:
    return url.replace("https://", os.environ["SPIKE_PLAIN"], 1)


def request(task: Task, url: str) -> dict[str, Any]:
    """The fields the `http_client` input and the `http` processor share."""
    # ${NAME} is Bento's own environment interpolation, so no secret is written to the config.
    secrets = {name: f"${{{env}}}" for name, env in task.secret_headers.items()}
    made: dict[str, Any] = {
        "url": url,
        "verb": "GET",
        "headers": {"User-Agent": task.user_agent, **task.headers, **secrets},
    }
    if task.interval_s:
        made["rate_limit"] = "pace"
    return made


def pages(task: Task, url: str, until: str) -> dict[str, Any]:
    client = {"http_client": request(task, url)}
    return {"read_until": {"input": client, "check": until, "idle_timeout": IDLE}}


def config(task: Task) -> dict[str, Any]:
    # Named by content, so a page fetched again by a later run lands on the same file.
    name = f'{task.out}/${{! content().hash("sha256").encode("hex") }}'
    body = {"path": name, "codec": "all-bytes"}
    made: dict[str, Any] = {"http": {"enabled": False}, "output": {"file": body}}
    checks: list[dict[str, Any]] = []
    if task.op == "get":
        addresses = json.dumps([plain(url) for url in task.urls])
        mapping = f'meta url = {addresses}.index(counter() - 1)\nroot = ""'
        made["input"] = {"generate": {"mapping": mapping, "count": len(task.urls), "interval": ""}}
        checks.append({"http": request(task, '${! meta("url") }')})
    elif task.op == "number":
        url = f"{plain(task.urls[0])}?{task.param}=${{! counter() }}"
        made["input"] = pages(task, url, f"this.{task.items}.length() == 0")
    elif task.op == "link":
        link = f"this.{quoted(task.link)}"
        # The previous page's link, else the link an earlier run saved, else the first page.
        url = (
            f'${{! {link}.not_null().catch(cache_get("cursor", "next").string())'
            f".catch({quoted(plain(task.urls[0]))}) }}"
        )
        made["input"] = pages(task, url, f"{link} == null")
        save = {
            "cache": {"target": "cursor", "key": "next"},
            "processors": [{"mapping": f"root = {link}.or(deleted())"}],
        }
        outputs = [made["output"], save]
        made["output"] = {"broker": {"pattern": "fan_out_sequential", "outputs": outputs}}
        cursor = task.state / "cursor"
        cursor.mkdir(exist_ok=True)  # the file cache does not make its directory
        made["cache_resources"] = [{"label": "cursor", "file": {"directory": str(cursor)}}]
    else:
        raise Unsupported(task.op)
    if task.sha256:
        wrong = f'content().hash("sha256").encode("hex") != {quoted(task.sha256)}'
        checks.append({"mapping": f'root = if {wrong} {{ throw("checksum mismatch") }}'})
    checks.append({"bounds_check": {"max_part_size": task.max_bytes}})
    checks.append({"mapping": "root = if errored() { deleted() }"})
    made["pipeline"] = {"threads": 1, "processors": checks}
    if task.interval_s:
        every = f"{int(task.interval_s * 1000)}ms"
        made["rate_limit_resources"] = [{"label": "pace", "local": {"count": 1, "interval": every}}]
    return made


def handle(task: Task) -> None:
    binary = os.environ.get("SPIKE_BENTO")
    if not binary:
        raise Unsupported("set SPIKE_BENTO to a Bento 1.22.0 binary; see this script's docstring")
    # The working directory, not `out` or `state`: a config may hold an address with a key in it.
    path = f"bento-{os.getpid()}.json"
    with open(path, "w") as held:
        json.dump(config(task), held)
    os.execv(binary, [binary, "run", path])  # noqa: S606


if __name__ == "__main__":
    run(handle)
