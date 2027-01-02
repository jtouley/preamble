# /// script
# requires-python = "==3.13.*"
# dependencies = ["httpcore2==2.18.4", "protego==0.7.0", "pydantic==2.14.4", "pyyaml==6.0.5"]
# ///
"""A thin factory over maintained libraries (spikes/composed): each task becomes a YAML project file, and nothing else.

Written for this assessment by the same hands that wrote the questions, so its passes show that the design can be
met, and not that it is better tested than the tools beside it.
"""

from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from spikes.common.candidate import Task, each, run


def handle(task: Task) -> None:
    import yaml

    from spikes.composed.config import credential, load, plan
    from spikes.composed.engine import Runner

    pages = {
        "get": {"type": "single"},
        "link": {"type": "link", "field": task.link},
        "number": {"type": "number", "parameter": task.param, "items": task.items},
    }[task.op]
    policy = {
        "hosts": task.hosts,
        "max_bytes": task.max_bytes,
        "interval_s": task.interval_s,
        "robots": task.robots,
    }

    def address(url: str) -> dict[str, Any]:
        """A key in the address is configured by the name of its variable, as one in a header is."""
        parts = urlsplit(url)
        given = parse_qsl(parts.query)
        keys = {name: "SPIKE_KEY" for name, _ in given if credential(name)}
        if not keys:
            return {"url": url}
        query = urlencode([(name, value) for name, value in given if name not in keys])
        return {"url": urlunsplit(parts._replace(query=query)), "secret_parameters": keys}

    sources = {
        f"source-{n}": {
            **address(url), "headers": task.headers, "secret_headers": task.secret_headers,
            "pages": pages, "sha256": task.sha256,
        }
        for n, url in enumerate(task.urls)
    }  # fmt: skip
    project = load(yaml.safe_dump({
        "version": 1, "name": "spike", "user_agent": task.user_agent, "policy": policy, "sources": sources,
    }))  # fmt: skip
    runner = Runner(task.state, task.out)
    each(list(sources), lambda name: runner.run(plan(project, name), "run-1"))


if __name__ == "__main__":
    run(handle)
