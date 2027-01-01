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
from collections.abc import Callable
from importlib.metadata import version
from pathlib import Path
from typing import Any

from spikes.common import fixtures, offline
from spikes.common.publisher import HEALTH, Publishers, State, expected_pages, make_certificates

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
        pages = [json.loads((folder / "objects" / p["sha256"]).read_bytes()) for p in parts]
        got = [row for page in pages for row in (page if name == "rows" else page["message"]["items"])]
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
    check("policy_tightens", "Can a source lift the project's limits?",
          (policy.max_bytes, policy.interval_s) == (104857600, 0.1), f"still {policy.max_bytes} bytes and {policy.interval_s} s")  # fmt: skip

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
