# /// script
# requires-python = "==3.13.*"
# dependencies = ["httpcore2==2.18.4", "protego==0.7.0", "pydantic==2.14.4", "pyyaml==6.0.5"]
# ///
"""Can one file say what Coffee says in four and Health in eleven, and can a control plane plug in?

`SPIKE_PROJECTS=<folder of read-only checkouts> PYTHONPATH=. uv run --locked --script spikes/control/run.py`. The first
half reads Coffee's Terraform and Python and Health's workflows as text and compares. The second half runs the prototype
with a control plane, with another, and with none.
"""

import ast
import hashlib
import json
import os
import tempfile
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from importlib.metadata import version
from pathlib import Path
from typing import Any

import yaml

from spikes.common import offline
from spikes.common.publisher import HEALTH, RULES_DOWN, Publishers, State, make_certificates
from spikes.composed.config import load
from spikes.composed.engine import Refused, Runner
from spikes.control import derive, port
from spikes.control.plane import Conflict, Plane, ended
from spikes.control.port import Held, admitted, read

PROJECT = """
version: 1
name: control_spike
user_agent: spike admin@example.com
policy: {hosts: [health.example, rules-down.example], interval_s: 0.2}
sources:
  good: {url: "https://health.example/odata/Good", pages: {type: link, field: "@odata.nextLink"}}
  other: {url: "https://health.example/odata/Good", pages: {type: link, field: "@odata.nextLink"}}
  unruled: {url: "https://rules-down.example/products.json", policy: {robots: true}}
"""


Check = Callable[[str, str, bool, str], None]


def refused(work: Callable[[], Any]) -> str:
    """Why it was refused, or nothing if it went ahead."""
    try:
        work()
    except (Held, Conflict, Refused) as exc:
        return str(exc)
    return ""


def signed(body: bytes) -> tuple[bytes, str]:
    return body, hashlib.sha256(body).hexdigest()


def imports(path: Path) -> set[str]:
    tree = list(ast.walk(ast.parse(path.read_text())))
    names = {alias.name for node in tree if isinstance(node, ast.Import) for alias in node.names}
    return names | {node.module or "" for node in tree if isinstance(node, ast.ImportFrom)}


def one_file(check: Check) -> None:
    here, projects = Path(__file__).parent, Path(os.environ["SPIKE_PROJECTS"])
    said = {name: yaml.safe_load((here / f"{name}.yaml").read_text()) for name in ("coffee", "health")}
    made = derive.cloud_run(said["coffee"]) | {"github": derive.github(said["health"])}
    now = derive.coffee_today(projects / "coffee-data-tracker")
    now["github"] = derive.health_today(projects / "health-data-registry", list(said["health"]["jobs"]))
    for part, question in (
        ("jobs", "Do Coffee's crawl jobs in Terraform follow from one file?"),
        ("schedule", "Does their schedule, also in Terraform?"),
        ("grants", "Does the list of crawl jobs that the admin may start?"),
        ("code", "Do the connectors' settings in Python?"),
        (
            "github",
            "Do the times, options, locks and limits of Health's GitHub workflows, in the same words?",
        ),
    ):
        wrong = [
            name
            for name in made[part].keys() | now[part].keys()
            if made[part].get(name) != now[part].get(name)
        ]
        same = f"{len(now[part]) - len(wrong)} of {len(now[part])} the same"
        check(part, question, not wrong and bool(now[part]), same)

    more = said["coffee"] | {
        "sources": said["coffee"]["sources"] | {"wix": {}},
        "jobs": said["coffee"]["jobs"] | {"crawl-wix": {"reads": "wix"}},
    }
    new = {part: facts.keys() - made[part].keys() for part, facts in derive.cloud_run(more).items()}
    counts = {part: len(names) for part, names in new.items()}
    check("one_more", "Do two added lines give a sixth crawl its job, schedule, grant and settings?",
          counts == {"jobs": 1, "schedule": 3, "grants": 1, "code": 1}, str(counts))  # fmt: skip


def never_looser(check: Check, go: Callable[..., tuple[int, str]], state: State, folder: Path) -> None:
    fetch = signed(
        b'{"version": 1, "sources": {"unruled": {"id": "f", "policy": {"robots_unreadable": "fetch"}}}}'
    )
    _, why = go("unruled", "fetch-anyway", fetch, folder / "fetch.json")
    asked = [s.path for s in state.log if s.host == RULES_DOWN and s.path != "/robots.txt"]
    check("choice_robots", "Can a choice not turn off the stop when robots.txt can't be read?",
          not asked and "robots.txt" in why, why)  # fmt: skip
    no_copy = signed(b'{"version": 1, "sources": {"good": {"id": "n", "policy": {"may_store": false}}}}')
    sent, why = go("good", "no-copy-allowed", no_copy, folder / "no-copy.json")
    check("choice_no_copy", "Does a choice that forbids a copy stop the read?", sent == 0 and bool(why), why)


def plugged(check: Check, folder: Path) -> None:
    state = State()
    ca, leaf = make_certificates(folder)
    server = Publishers(state, leaf).start()
    os.environ |= {
        "SPIKE_TLS_PORT": str(server.server_port), "SPIKE_CONNECTS": str(folder / "connects"), "SSL_CERT_FILE": str(ca),
    }  # fmt: skip
    offline.install()
    project, runs, good_copy = load(PROJECT), folder / "runs.jsonl", folder / "last-good.json"
    offer = json.loads(json.dumps(port.offer(project)))
    plane = Plane(folder / "plane.sqlite", offer)

    def go(name: str, run: str, said: tuple[bytes, str] | None, copy: Path = good_copy) -> tuple[int, str]:
        """The requests that one start caused, by the publisher's log, and why it was refused."""
        before, disk = len(state.log), folder / run

        def work() -> None:
            made = admitted(project, name, read(*said, copy) if said else None)
            Runner(disk, disk / "objects").run(made, run)

        why = refused(work)
        port.report(runs, run, name, "refused" if why else "ok", why)
        return len([s for s in state.log[before:] if s.host == HEALTH]), why

    sent, why = go("good", "alone", None)
    check(
        "alone", "Does Preamble run with no control plane at all?", sent == 3 and not why, f"{sent} requests"
    )

    lost = (b"{}", "not its digest")
    sent, why = go("good", "no-copy", lost)
    check("unreadable_first", "With choices that can't be read, and no earlier copy, is nothing asked for?",
          sent == 0 and bool(why), why)  # fmt: skip

    names = imports(Path(__file__).with_name("plane.py"))
    check("apart", "Is the control plane a program that imports nothing of Preamble's?",
          not any("spikes" in name or "preamble" in name for name in names), ", ".join(sorted(names)))  # fmt: skip
    unknown = refused(lambda: plane.change("nothing", None, "z", "a name that isn't there"))
    check("offer", "Does it know from Preamble's list alone what there is to choose?", "no nothing" in unknown,
          f"it was offered {', '.join(offer['sources'])}")  # fmt: skip

    digest = offer["sources"]["good"]["plan"]
    paused = plane.change("good", None, "a", "the publisher asked", paused=True)
    sent, why = go("good", "paused", plane.snapshot())
    beside, _ = go("other", "beside", plane.snapshot())
    check("paused", "Is a paused source refused before any request, while another still runs?",
          sent == 0 and "paused" in why and beside == 3, f"{sent} requests for it, {beside} for the other")  # fmt: skip

    sent, why = go("good", "lost", lost)
    check("unreadable_later", "Does the pause hold when the choices can no longer be read?", sent == 0, why)
    later = signed(b'{"version": 2, "sources": {}}')
    sent, why = go("good", "later", later)
    check("later_version", "Does it hold when a newer control plane says it in words that Preamble doesn't know?",
          sent == 0 and "paused" in why, why)  # fmt: skip

    stale = refused(lambda: plane.change("good", None, "b", "from an old page"))
    check(
        "two_tabs",
        "Is a change refused when somebody changed the source first?",
        "was changed" in stale,
        stale,
    )

    resumed = plane.change("good", paused, "c", "they agreed")
    twice = plane.change("good", paused, "c", "they agreed")
    after = admitted(project, "good", read(*plane.snapshot(), good_copy)).digest
    sent, _ = go("good", "resumed", plane.snapshot())
    check(
        "sent_twice",
        "Does the same request sent twice count once?",
        twice == resumed,
        f"choice {resumed} both times",
    )
    check("resumed", "After it's resumed, is the plan the one from before, so that old receipts still stand?",
          after == digest and sent == 3, f"{sent} requests, same digest")  # fmt: skip

    loose = plane.change("good", resumed, "d", "be quick about it", policy={"interval_s": 0})
    fast = admitted(project, "good", read(*plane.snapshot(), good_copy)).policy.interval_s
    plane.change("good", loose, "e", "they are slow today", policy={"interval_s": 5})
    slow = admitted(project, "good", read(*plane.snapshot(), good_copy))
    check("only_tighter", "Can a choice slow a source down, and not speed it up?",
          fast == 0.2 and slow.policy.interval_s == 5 and slow.digest != digest,
          f"asked for 0 s and got {fast} s, asked for 5 s and got {slow.policy.interval_s:g} s")  # fmt: skip

    never_looser(check, go, state, folder)
    by_hand = signed(b'{"version": 1, "sources": {"other": {"id": "line 4", "paused": true}}}')
    copy = folder / "by-hand.json"
    sent, why = go("other", "by-hand", by_hand, copy)
    beside, _ = go("good", "beside-by-hand", by_hand, copy)
    check("swapped", "Can another control plane take its place, here a file written by hand, with no change to Preamble?",
          sent == 0 and "line 4" in why and beside == 3, why)  # fmt: skip

    told, turns = ended(runs), port.Turns(folder / "turns.sqlite")
    check("outcomes", "Does the control plane learn how each run ended?",
          told["alone"] == told["resumed"] == "ok" and told["paused"] == told["by-hand"] == "refused",
          f"{len(told)} runs")  # fmt: skip
    with ThreadPoolExecutor(8) as pool:
        said_no = list(pool.map(lambda n: refused(lambda: turns.take("good", f"run-{n}", 0.3)), range(8)))
    check("one_at_a_time", "Of eight starts of one source at once, does one go ahead?", said_no.count("") == 1,
          f"{said_no.count('')} started")  # fmt: skip
    time.sleep(0.4)
    freed = refused(lambda: turns.take("good", "after", 1))
    check(
        "dead_run",
        "Can it start again when a run died without saying so?",
        not freed,
        freed or "once its time was up",
    )


def main(folder: Path) -> list[dict[str, str]]:
    checks: list[dict[str, str]] = []

    def check(name: str, question: str, ok: bool, why: str) -> None:
        checks.append({"name": name, "question": question, "verdict": "pass" if ok else "fail", "why": why})

    one_file(check)
    plugged(check, folder)
    return checks


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as held:
        found = main(Path(held))
    packages = {name: version(name) for name in ("httpcore2", "pydantic", "pyyaml")}
    results = Path(__file__).parents[1] / "results" / "control.json"
    results.write_text(json.dumps({"packages": packages, "checks": found}, indent=1) + "\n")
    for line in found:
        print(f"{line['name']:16} {line['verdict']:5} {line['why']}")
