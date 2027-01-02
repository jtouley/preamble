# /// script
# requires-python = "==3.13.*"
# dependencies = ["httpcore2==2.18.4", "protego==0.7.0", "pydantic==2.14.4", "pyyaml==6.0.5"]
# ///
"""What the configuration does by itself: `PYTHONPATH=. uv run --locked --script spikes/composed/factory.py`."""

import json
import os
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from importlib.metadata import version
from pathlib import Path
from typing import Any

from spikes.common import fixtures, offline
from spikes.common.publisher import (
    BUSY,
    HEALTH,
    KEY,
    PAID,
    SHOP,
    Publishers,
    State,
    expected_pages,
    make_certificates,
)

HERE = Path(__file__).parent
RESULTS = HERE.parent / "results" / "factory.json"
SOURCES = {"company-facts": {"cik": fixtures.CIK}, "health-feed": {}, "shop-products": {}}


def merged(*names: str) -> str:
    import yaml

    whole: dict[str, Any] = {}
    for name in names:
        for key, value in yaml.safe_load((HERE / "project" / name).read_text()).items():
            whole[key] = {**whole.get(key, {}), **value} if isinstance(value, dict) else value
    return str(yaml.safe_dump(whole))


def refused(call: Callable[[], Any]) -> tuple[bool, str]:
    try:
        call()
    except Exception as exc:  # noqa: BLE001 - any refusal will do, and its words are kept
        return True, " ".join(str(exc).split())[:160]
    return False, "accepted"


def rows_of(folder: Path, parts: list[dict[str, Any]]) -> list[Any]:
    """Every row in the saved pages: a page is a list of them, or holds one as Crossref's do."""
    pages = [json.loads((folder / "objects" / p["sha256"]).read_bytes()) for p in parts]
    return [row for page in pages for row in (page if isinstance(page, list) else page["message"]["items"])]


def waited(folder: Path, busy: Any, state: State) -> list[float]:
    """When two workers that share a folder asked a host that says "wait two seconds" to the first."""
    from spikes.composed.engine import Runner

    def worker(number: int) -> None:
        time.sleep(0.3 * number)
        Runner(folder, folder / "objects").run(busy, f"worker-{number}")

    with ThreadPoolExecutor(2) as pool:
        list(pool.map(worker, range(2)))
    return [s.at for s in state.log if s.host == BUSY]


def next_links(check: Callable[[str, str, bool, str], None], runner: Any, secrets: Any, state: State) -> None:
    from spikes.composed.config import plan

    before = len(state.log)
    runs = [runner.run(plan(secrets, name), "daily-1") for name in ("echoed", "led-away")]
    held = json.dumps(runs) + "".join(runner.db.iterdump())
    check("key_in_next_link", "Is a key that the publisher repeats in its next link left out of the records?",
          KEY not in held and [len(r["parts"]) for r in runs] == [2, 2], "2 pages each; it stands in the saved page alone")  # fmt: skip
    strangers = [s for s in state.log[before:] if s.host == SHOP]
    check("next_link_elsewhere", "Is a next link to another approved host followed without the key?",
          len(strangers) == 1 and not any(KEY in s.path or KEY in s.headers.values() for s in strangers),
          f"{len(strangers)} request there")  # fmt: skip


def main(folder: Path) -> list[dict[str, str]]:
    from spikes.composed.config import load, plan
    from spikes.composed.engine import Runner

    state = State()
    ca, leaf = make_certificates(folder)
    server = Publishers(state, leaf).start()
    os.environ |= {
        "SPIKE_TLS_PORT": str(server.server_port), "SPIKE_CONNECTS": str(folder / "connects"), "SSL_CERT_FILE": str(ca),
    }  # fmt: skip
    offline.install()
    one, text = merged("preamble.yaml"), merged("preamble.yaml", "more-sources.yaml")
    project, checks = load(text), []

    def check(name: str, question: str, ok: bool, why: str) -> None:
        checks.append({"name": name, "question": question, "verdict": "pass" if ok else "fail", "why": why})

    runner = Runner(folder, folder / "objects")
    receipts = {name: runner.run(plan(project, name, inputs), "daily-1") for name, inputs in SOURCES.items()}
    kept = {
        n: [(folder / "objects" / p["sha256"]).read_bytes() for p in r["parts"]] for n, r in receipts.items()
    }
    wanted = {
        "company-facts": [fixtures.company_facts(fixtures.CIK)],
        "health-feed": expected_pages("Good", "https://"),
        "shop-products": [*(fixtures.products_page(n) for n in (1, 2, 3)), b'{"products": []}'],
    }
    added = len((HERE / "project" / "more-sources.yaml").read_text().splitlines())
    check("config_only", "Do two sources of two other shapes need only configuration?", kept == wanted,
          f"{added} lines of YAML, no Python; {sum(map(len, kept.values()))} parts, each as sent")  # fmt: skip

    shaped = load(merged("preamble.yaml", "more-sources.yaml", "more-shapes.yaml"))
    for name, wanted_rows in (("rows", list(range(25))), ("works", [1, 2, 3])):
        parts = runner.run(plan(shaped, name), "daily-1")["parts"]
        got = rows_of(folder, parts)
        shape = shaped.sources[name].pages.type
        check(f"shape_{shape}", f"Are pages of the shape `{shape}` read to the end, once each?",
              got == wanted_rows, f"{len(parts)} pages, {len(got)} rows")  # fmt: skip

    before = len(state.log)
    again = runner.run(plan(project, "health-feed"), "daily-1")
    check("same_run_twice", "Is the same run asked for twice answered without a request?",
          again == receipts["health-feed"] and len(state.log) == before, f"{len(state.log) - before} requests")  # fmt: skip

    digests = {plan(load(t), "company-facts", SOURCES["company-facts"]).digest for t in (one, text)}
    check("digest_stable", "Does adding sources leave another source's plan digest alone?", len(digests) == 1,
          f"{len(digests)} digest")  # fmt: skip
    wider = text.replace("companyfacts/CIK", "companyfacts/V2")
    moved = plan(load(wider), "company-facts", SOURCES["company-facts"]).digest
    check("digest_moves", "Does a changed address change it?", moved not in digests, "a new digest")

    os.environ["SPIKE_A"] = "first-secret-value"
    keyed = load(
        text.replace("url: https://health", "secret_headers: {X-Api-Key: SPIKE_A}\n    url: https://health")
    )
    said = plan(keyed, "health-feed")
    check("plan_names_secrets", "Does a plan name a secret's variable and never its value?",
          "SPIKE_A" in said.model_dump_json() and "first-secret" not in said.model_dump_json(), "the name alone")  # fmt: skip

    loose = load(
        text.replace(
            "  health-feed:\n", "  health-feed:\n    policy: {max_bytes: 999999999, interval_s: 0}\n"
        )
    )
    policy = plan(loose, "health-feed").policy
    check("policy_tightens", "Are the project's limits kept when a source tries to lift them?",
          (policy.max_bytes, policy.interval_s) == (104857600, 0.1), f"still {policy.max_bytes} bytes and {policy.interval_s} s")  # fmt: skip

    os.environ["SPIKE_KEY"] = KEY
    secrets, before = load(merged("secrets.yaml")), len(state.log)
    fresh = Runner(folder, folder / "objects")  # with no robots.txt remembered
    moved_part = fresh.run(plan(secrets, "moved"), "daily-1")["parts"][0]
    sent = {(s.host, s.path.split("?")[0]): "x-api-key" in s.headers for s in state.log[before:]}
    right = {
        (HEALTH, "/files/moved.json"): True,
        (SHOP, "/robots.txt"): False,
        (SHOP, "/products.json"): False,
    }
    check("moved_to_approved", "Is a redirect to an approved host followed, after its robots.txt, without the key?",
          (folder / "objects" / moved_part["sha256"]).read_bytes() == fixtures.products_page(1)
          and right.items() <= sent.items(), f"kept as sent, from {moved_part['served_from']}")  # fmt: skip

    priced = runner.run(plan(secrets, "keyed"), "daily-1")
    asked = state.log[-1].path
    check("key_in_query", "Is a key that belongs in the address sent there, and kept out of the plan and receipt?",
          KEY in asked and KEY not in json.dumps(priced) + plan(secrets, "keyed").model_dump_json(),
          f"{len(priced['parts'])} part, and the variable's name alone")  # fmt: skip

    next_links(check, runner, secrets, state)

    state.rules_moved = True
    answers = [
        refused(lambda name=name: fresh.run(plan(secrets, name), "daily-1")) for name in ("ruled", "strayed")
    ]
    private = [s for s in state.log if s.host == PAID and s.path.startswith("/private")]
    check("rules_moved", "Is a robots.txt that has moved read at an approved host, and its absence not taken for a yes?",
          all(no for no, _ in answers) and not private, "; ".join(why for _, why in answers))  # fmt: skip

    part = fresh.run(plan(secrets, "unruled"), "daily-1")["parts"][0]
    strict = merged("secrets.yaml").replace(
        "policy:\n  hosts:", "policy:\n  robots_unreadable: stop\n  hosts:", 1
    )
    again = Runner(folder, folder / "objects")
    no, why = refused(lambda: again.run(plan(load(strict), "unruled"), "daily-2"))
    check("robots_flag", "Can a source be set to fetch when robots.txt can't be read, unless its project says no?",
          part["robots"] == "unreadable" and no and "robots.txt" in why,
          f"fetched, and its receipt says the rules were {part['robots']}; with the project's no: {why}")  # fmt: skip

    asked_at = waited(folder, plan(secrets, "busy"), state)
    check("wait_is_shared", "When one worker is told to wait two seconds, do all of them?",
          len(asked_at) == 3 and asked_at[1] - asked_at[0] >= 1.95,
          f"{len(asked_at)} requests; the second came {asked_at[1] - asked_at[0]:.1f} s after the first")  # fmt: skip

    gone = plan(load(text.replace("health.example", "gone.example")), "health-feed")
    no, why = refused(lambda: runner.run(gone, "daily-1"))
    check("name_not_found", "Is a name that can't be looked up an ordinary, retried failure?",
          no and "could not be looked up" in why, why)  # fmt: skip

    typed = text.replace("url: https://health", "headers: {X-Api-Key: abcdefgh}\n    url: https://health")
    check("key_in_header", "Is a key typed into an ordinary header refused?", *refused(lambda: load(typed)))

    def told(name: str, question: str, old: str, new: str) -> None:
        check(name, question, *refused(lambda: plan(load(text.replace(old, new, 1)), "health-feed")))

    told("other_host", "Is a host outside the project's refused before a request?",
         "https://health.example", "https://evil.example")  # fmt: skip
    told("unknown_key", "Is a misspelt key refused?", "robots: true", "robot: true")
    told("no_copy_allowed", "Is a source that may not be stored refused before a request?",
         "  health-feed:\n", "  health-feed:\n    policy: {may_store: false}\n")  # fmt: skip
    told(
        "key_in_address",
        "Is a key written into an address refused?",
        "odata/Good",
        "odata/Good?api_key=abcdefgh",
    )
    check(
        "twice_in_yaml", "Is a YAML key given twice refused?", *refused(lambda: load(one + "\nname: other\n"))
    )

    lost = receipts["shop-products"]["parts"][0]["sha256"]
    (folder / "objects" / lost).unlink()
    check("file_gone", "Is a finished run refused when one of its files has gone?",
          *refused(lambda: runner.run(plan(project, "shop-products"), "daily-1")))  # fmt: skip

    before = len(state.log)
    child = subprocess.run([sys.executable, __file__, "crash", str(folder)], env=os.environ, check=False)  # noqa: S603
    first = len(state.log) - before
    runner.run(plan(project, "health-feed"), "daily-2")
    pages = [s for s in state.log[before:] if s.host == HEALTH and s.path != "/robots.txt"]
    check("crash_before_checkpoint", "Killed after the bytes and before the checkpoint, does the next run finish?",
          child.returncode == 9 and len(pages) == 4, f"{first} requests before the kill; 1 page asked for twice")  # fmt: skip
    return checks


def crash(folder: Path) -> None:
    """A run that dies between saving the second page and saying so."""
    from spikes.composed.config import load, plan
    from spikes.composed.engine import Runner

    runner = Runner(folder, folder / "objects")
    whole, calls = runner.fetch, [0]

    def dying(*args: Any) -> dict[str, Any]:
        got = whole(*args)
        calls[0] += 1
        if calls[0] == 2:
            os._exit(9)
        return got

    runner.fetch = dying  # type: ignore[method-assign]
    runner.run(plan(load(merged("preamble.yaml", "more-sources.yaml")), "health-feed"), "daily-2")


if __name__ == "__main__":
    if sys.argv[1:2] == ["crash"]:
        crash(Path(sys.argv[2]))
    with tempfile.TemporaryDirectory() as held:
        found = main(Path(held))
    packages = {name: version(name) for name in ("httpcore2", "protego", "pydantic", "pyyaml")}
    RESULTS.write_text(json.dumps({"packages": packages, "checks": found}, indent=1) + "\n")
    for line in found:
        print(f"{line['name']:24} {line['verdict']:5} {line['why']}")
