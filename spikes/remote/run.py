# /// script
# requires-python = "==3.13.*"
# dependencies = [
#     "httpcore2==2.18.4", "protego==0.7.0", "pydantic==2.14.4", "pyyaml==6.0.5",
#     "odcs-covenant @ git+https://github.com/jtouley/covenant@424cf77d2555ac6da8a5a827bbcece094566783b",
# ]
# ///
"""Does a run survive its machine? `PYTHONPATH=. uv run --locked --script spikes/remote/run.py`.

The projects' jobs run on GitHub's runners and on Cloud Run, whose disks are wiped. Each "machine" here is an empty
folder. What outlives it is Covenant's folder store, in the place of its Hugging Face one: **Hugging Face itself was not
asked**. The verdicts come from the publisher's log and from the files.
"""

import json
import os
import shutil
import tempfile
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from importlib.metadata import version
from pathlib import Path
from typing import Any

from covenant.lake.folder import Folder

from spikes.common import offline
from spikes.common.publisher import HEALTH, Publishers, State, expected_pages, make_certificates
from spikes.composed.config import load, plan
from spikes.composed.engine import Refused, Runner
from spikes.remote.keep import NotPrivate, pull, push

CONFIGURATION = """
version: 1
name: remote_spike
user_agent: spike admin@example.com
policy: {hosts: [health.example], interval_s: 0.5}
sources:
  heals: {url: "https://health.example/odata/Heals", pages: {type: link, field: "@odata.nextLink"}}
  good: {url: "https://health.example/odata/Good", pages: {type: link, field: "@odata.nextLink"}}
"""
DATASET = "owner/kept"


class Kept(Folder):
    """Covenant's folder store, with a switch for what a person or a crash can do to it."""

    def __init__(self, base: Path) -> None:
        self.base, self.private, self.commits_left = base, True, 10**6
        self.create_private(DATASET)

    def home(self, dataset: str) -> Path:
        return self.base / dataset

    def state(self, dataset: str) -> tuple[bool, str]:
        return self.private, super().state(dataset)[1]

    def commit(self, dataset: str, files: Any, message: str, after: str) -> str:
        if not self.commits_left:
            raise KeyboardInterrupt("the machine went away")
        self.commits_left -= 1
        return super().commit(dataset, files, message, after)


def main(folder: Path) -> list[dict[str, str]]:
    state, checks = State(), []
    ca, leaf = make_certificates(folder)
    server = Publishers(state, leaf).start()
    os.environ |= {
        "SPIKE_TLS_PORT": str(server.server_port), "SPIKE_CONNECTS": str(folder / "connects"), "SSL_CERT_FILE": str(ca),
    }  # fmt: skip
    offline.install()
    project = load(CONFIGURATION)
    heals, good = plan(project, "heals"), plan(project, "good")

    def check(name: str, question: str, ok: bool, why: str) -> None:
        checks.append({"name": name, "question": question, "verdict": "pass" if ok else "fail", "why": why})

    def machine() -> Runner:
        disk = Path(tempfile.mkdtemp(dir=folder))
        return Runner(disk, disk / "objects")

    def asked(work: Callable[[], Any]) -> tuple[int, Any]:
        before = len(state.log)
        try:
            said = work()
        except Refused as exc:
            said = exc
        return len([s for s in state.log[before:] if s.host == HEALTH]), said

    def whole(runner: Runner, receipt: Any) -> bool:
        kept = [(runner.objects / p["sha256"]).read_bytes() for p in receipt["parts"]]
        return kept == expected_pages("Heals", "https://")

    store = Kept(folder / "store")
    first = machine()
    asked(lambda: first.run(heals, "daily-1"))
    push(first, store, DATASET, heals.digest, "daily-1")
    shutil.rmtree(first.state)
    state.healed = True

    again, _ = asked(lambda: machine().run(heals, "daily-1"))
    check("wiped_alone", "After a failure on page 3, does an empty machine ask only for page 3, with nothing kept elsewhere?",
          again == 1, f"{again} pages asked for; the design as first proposed")  # fmt: skip

    second = machine()
    pull(second, store, DATASET, heals.digest, "daily-1")
    again, receipt = asked(lambda: second.run(heals, "daily-1"))
    check("wiped_kept", "The same, with the run kept in a store?", again == 1 and whole(second, receipt),
          f"{again} page asked for; {len(receipt['parts'])} parts, each as sent")  # fmt: skip
    push(second, store, DATASET, heals.digest, "daily-1")

    third = machine()
    pull(third, store, DATASET, heals.digest, "daily-1")
    again, same = asked(lambda: third.run(heals, "daily-1"))
    check("finished_kept", "Is a finished run answered on a third machine, by the same receipt and with no request?",
          again == 0 and same == receipt, f"{again} requests")  # fmt: skip

    runner = machine()
    runner.run(good, "daily-1")
    store.commits_left = 1  # the files' commit, and not the notes'
    with suppress(KeyboardInterrupt):
        push(runner, store, DATASET, good.digest, "daily-1")
    names = store.files(DATASET, "")
    notes = [n for n in names if good.digest in n]
    store.commits_left = 10**6
    push(runner, store, DATASET, good.digest, "daily-1")
    after = [n for n in store.files(DATASET, "") if good.digest in n]
    check("cut_short", "Cut off while sending, is there no note without its file, and does the next try finish?",
          not notes and len(after) == 4, f"{len(notes)} notes after the cut, {len(after)} after the next try")  # fmt: skip

    fresh = machine()
    brought = pull(fresh, store, DATASET, good.digest, "daily-1")
    total = len([n for n in store.files(DATASET, "") if n.startswith("objects/")])
    check("only_its_own", "Does a run bring back only its own files?", brought == 3 and total > 3,
          f"{brought} of the {total} files there")  # fmt: skip

    def race(number: int) -> None:
        mine = machine()
        mine.run(good, f"race-{number}")
        push(mine, store, DATASET, good.digest, f"race-{number}")

    with ThreadPoolExecutor(2) as pool:
        list(pool.map(race, (1, 2)))
    there = store.files(DATASET, "")
    kept = [n for n in (1, 2) if f"receipts/{good.digest}/race-{n}.json" in there]
    check("two_at_once", "Do two machines that send at once both keep their work?", kept == [1, 2],
          f"{len(kept)} of 2 receipts there")  # fmt: skip

    times = sorted(s.at for s in state.log if s.host == HEALTH)[-6:]
    gap = min(b - a for a, b in zip(times, times[1:], strict=False))
    check("pace_machines", "Do two machines keep half a second apart between them?", gap >= 0.45,
          f"shortest gap {gap:.2f} s")  # fmt: skip

    (store.home(DATASET) / "objects" / receipt["parts"][0]["sha256"]).write_bytes(b"damaged")
    hurt = machine()
    pull(hurt, store, DATASET, heals.digest, "daily-1")
    _, said = asked(lambda: hurt.run(heals, "daily-1"))
    check("damaged", "Is a file that was damaged in the store refused?", isinstance(said, Refused), str(said))

    store.private = False
    count = len(store.files(DATASET, ""))
    try:
        push(runner, store, DATASET, good.digest, "other")
        told = "accepted"
    except NotPrivate as exc:
        told = str(exc)
    check("public", "Is a store that is public refused before anything is sent?",
          "not private" in told and len(store.files(DATASET, "")) == count, told)  # fmt: skip
    return checks


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as held:
        found = main(Path(held))
    packages = {name: version(name) for name in ("odcs-covenant", "httpcore2", "pydantic")}
    results = Path(__file__).parents[1] / "results" / "remote.json"
    results.write_text(json.dumps({"packages": packages, "checks": found}, indent=1) + "\n")
    for line in found:
        print(f"{line['name']:16} {line['verdict']:5} {line['why']}")
