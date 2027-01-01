# /// script
# requires-python = "==3.13.*"
# dependencies = ["health-data-registry @ git+https://github.com/jtouley/health-data-registry@b62702af9fbf7683e885efc0bd18e5915fce81d2"]
# ///
"""Baseline: Health's polite getter, guarded fetch, checkpoint and OData adapter type, unchanged, at the pinned commit.

The hosts here are not on its list of government hosts, so its exception for those never applies. Its getter takes no
headers of a caller's choosing, and takes a size limit from a catalog entry, so a task with a secret header or a limit goes to the guarded `fetch`
underneath it.
"""

from types import SimpleNamespace
from typing import Any

from spikes.common.candidate import Task, Unsupported, each, run


def handle(task: Task) -> None:
    from health_data_registry import crawl, fetch
    from health_data_registry.adapters import odata
    from health_data_registry.checkpoint import Crawl
    from health_data_registry.registry import Registry
    from health_data_registry.store import write_raw

    if task.op == "number":
        raise Unsupported("no adapter type counts pages up")
    hosts = frozenset(task.hosts)
    if task.secret_headers:
        secret = {name: task.sent_headers[name] for name in task.secret_headers}
        for url in task.urls:
            fetch.fetch(url, allowed_hosts=hosts, headers=secret, spool=task.out)
        return
    policy = crawl.Robots(hosts, source_intervals=dict.fromkeys(hosts, task.interval_s))
    polite = crawl.fetcher(Registry(task.state, {}), robots=policy if task.robots or task.interval_s else False,
                           hosts=hosts)  # fmt: skip
    units = Crawl(task.state, "spike", "one scope", "1", raw=task.out / "raw",
                  keep=lambda got: write_raw(task.out, [got]))  # fmt: skip

    def sized(url: str) -> Any:
        return fetch.fetch(url, allowed_hosts=hosts, max_bytes=task.max_bytes, spool=task.out)

    if task.op == "get":
        each(task.urls, units.wrap(polite) if task.max_bytes == Task.max_bytes else sized)
    else:
        entry: Any = SimpleNamespace(id="spike", source=SimpleNamespace(api_url=task.urls[0]))
        list(odata.pages(entry, units.wrap(polite)))
    units.complete()


if __name__ == "__main__":
    run(handle)
