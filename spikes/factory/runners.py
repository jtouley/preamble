# /// script
# requires-python = "==3.13.*"
# dependencies = [
#     "httpcore2==2.18.4", "protego==0.7.0", "pydantic==2.14.4", "pyyaml==6.0.5", "psycopg[binary]==3.3.3",
# ]
# ///
"""Who owns a run when two machines start it: `PYTHONPATH=. uv run --locked --script spikes/factory/runners.py`.

Every worker is a process of its own. Each question is put to SQLite and to Postgres, and live_hub.py puts the same ones
to Hugging Face. The verdicts come from the publisher's log and the state, not from what a worker says.
"""

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from spikes.common.replay import Replay

HERE = Path(__file__).parent
PROJECT = HERE / "projects" / "trials"
RESULTS = HERE.parent / "results" / "runners.json"
GAP = 0.2  # five a second


@dataclass
class Place:
    """Machines that share a state. `lease` is as short as the store's own speed allows."""

    name: str
    state: str
    work: Path
    replay: Replay
    lease: float = 2
    shared_disk: bool = True
    checks: list[dict[str, str]] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)

    def check(self, name: str, question: str, ok: bool, why: str) -> None:
        said = {
            "name": name,
            "on": self.name,
            "question": question,
            "verdict": "pass" if ok else "fail",
            "why": why,
        }
        self.checks.append(said)
        print(f"{self.name:9} {name:22} {said['verdict']:5} {why}", flush=True)

    def start(
        self, command: str, source: str, *more: str, die: str = "", **run: str
    ) -> subprocess.Popen[str]:
        """One process on a machine whose disk is empty, unless the state is on that disk."""
        disk = self.work / "here" if self.state == "here" else Path(tempfile.mkdtemp(dir=self.work))
        given = [sys.executable, "-m", "spikes.factory.child", command, source, *more, "--project", str(PROJECT),
                 "--state", self.state, "--disk", str(disk), "--lease", str(self.lease)]  # fmt: skip
        if self.state.startswith("postgresql:"):
            given += ["--files", str(self.work / "bucket")]
        given += [
            x
            for name, value in run.items()
            for x in (["--run", value] if name == "run" else ["--set", f"{name}={value}"])
        ]
        env = {**os.environ, **self.env, "SPIKE_DIE": die}
        return subprocess.Popen(given, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)  # noqa: S603

    def do(self, *given: str, **more: str) -> tuple[int, Any]:
        return done(self.start(*given, **more))

    def urls(self, since: int) -> list[str]:
        return [a.url.rpartition("/")[2] for a in self.replay.asked(since)]


def done(process: subprocess.Popen[str]) -> tuple[int, Any]:
    out, err = process.communicate(timeout=240)
    last = (out or err).strip().splitlines()[-1:] or ["null"]
    try:
        said = json.loads(last[0])
        if isinstance(said, dict) and said.get("reason") == "state_unavailable":
            print(f"          no state: {said['said']}", flush=True)
        return process.returncode, said
    except ValueError:
        return process.returncode, {"state": "crashed", "reason": last[0]}


def frozen(process: subprocess.Popen[str]) -> None:
    while Path(f"/proc/{process.pid}/stat").read_text().rpartition(")")[2].split()[0] != "T":
        time.sleep(0.05)


def started_twice(p: Place) -> None:
    before = len(p.replay.log)
    answers = [done(x) for x in [p.start("run", "long", run="twice") for _ in range(2)]]
    won = [a for code, a in answers if code == 0]
    lost = [a["reason"] for code, a in answers if code == 75]
    p.check("started_twice", "Two machines start the same run at once. Is it read once?",
            bool(won) and len(won) + len(lost) == 2 and p.urls(before) == [f"long?page={n}" for n in range(1, 6)],
            f"{len(p.urls(before))} requests for 5 pages; the other was told {lost or 'the same receipt'}")  # fmt: skip
    before = len(p.replay.log)
    code, again = p.do("run", "long", run="twice")
    p.check("started_later", "Started once more when it's done, is it the same receipt, with no request?",
            code == 0 and again == won[0] and not p.urls(before), f"{len(p.urls(before))} requests")  # fmt: skip


def killed(p: Place, kept_at_least: int = 2) -> None:
    """Killed with two answers saved. What the store collects for its next write may be lost with the machine."""
    before = len(p.replay.log)
    code, _ = p.do("run", "long", run="killed", die="noted:2")
    _, soon = p.do("run", "long", run="killed")
    time.sleep(p.lease)
    first = len(p.urls(before))
    ended, receipt = p.do("run", "long", run="killed")
    again = len(p.urls(before)) - first
    p.check("killed", "Killed after two pages of five. Does another machine go on from there?",
            code == 9 and ended == 0 and len(receipt["parts"]) == 5 and again <= 5 - kept_at_least,
            f"at once: {soon and soon['reason']}; when the lease was over: {again} requests for the rest")  # fmt: skip


def hung(p: Place) -> None:
    """A machine that only seemed dead comes back when another has finished its work."""
    before = len(p.replay.log)
    slow = p.start("run", "long", run="hung", die="stop:noted:2")
    frozen(slow)
    time.sleep(p.lease + 0.5)
    code, receipt = p.do("run", "long", run="hung")
    slow.send_signal(signal.SIGCONT)
    late, said = done(slow)
    ended, same = p.do("run", "long", run="hung")
    p.check("hung", "A machine hangs, and another takes over. Can the first still write when it wakes?",
            (code, late, ended) == (0, 75, 0) and said["reason"] in ("lease_lost", "already_running") and same == receipt,
            f"it was told {said['reason']}, and the receipt is the second one's; {len(p.urls(before))} requests")  # fmt: skip


def cancelled(p: Place) -> None:
    before = len(p.replay.log)
    running = p.start("run", "long", run="cancelled", die="stop:noted:2")
    frozen(running)
    code, said = p.do("cancel", "long", run="cancelled")
    running.send_signal(signal.SIGCONT)
    late, told = done(running)
    again, after = p.do("run", "long", run="cancelled")
    p.check("cancelled", "Cancelled from another machine, does it stop asking and leave no receipt?",
            code == 0 and late == 1 and told["reason"] == "cancelled" and again == 1 and len(p.urls(before)) <= 3,
            f"{len(p.urls(before))} of 5 requests; afterwards the run is {after['state']}")  # fmt: skip


def shared_pace(p: Place) -> None:
    before = len(p.replay.log)
    both = [p.start("run", source, run="pace") for source in ("long", "other")]
    answers = [done(x) for x in both]
    codes = [code for code, _ in answers]
    ends = " and ".join("a receipt" if code == 0 else f"{said['reason']}" for code, said in answers)
    times = sorted(a.at for a in p.replay.asked(before))
    gap = min(b - a for a, b in zip(times, times[1:], strict=False))
    p.check("shared_pace", "Two machines read one publisher, each its own source. Do they keep its pace together?",
            codes == [0, 0] and len(times) == 10 and gap >= GAP * 0.95,
            f"{len(times)} requests, never closer than {gap:.2f} s; the rule is {GAP} s; they ended with {ends}")  # fmt: skip


def paid(p: Place) -> None:
    before = len(p.replay.log)
    both = [done(x) for x in [p.start("run", "priced", item="a", run="m") for _ in range(2)]]
    p.check("bought_once", "Two machines want the same paid answer at once. Is it bought once?",
            p.urls(before) == ["a"] and 0 in [code for code, _ in both], f"{len(p.urls(before))} request")  # fmt: skip

    before = len(p.replay.log)
    dead, _ = p.do("run", "priced", item="b", run="m", die="sent:1")
    time.sleep(p.lease)
    code, said = p.do("run", "priced", item="b", run="m")
    _, unclear = p.do("unclear", "priced")
    p.check("charge_unclear", "Killed after sending and before noting the answer. Is it bought again?",
            dead == 9 and code == 75 and said["reason"] == "charge_unclear" and p.urls(before) == ["b"],
            f"no: {said['reason']}; {len(unclear)} charge waits for a person")  # fmt: skip

    _, full = p.do("run", "priced", item="c", run="m")
    p.check("budget_shared", "Does the unclear charge count against the month's budget until then?",
            full["reason"] == "budget_spent" and p.urls(before) == ["b"], f"5 charged and 5 unclear of 10: {full['reason']}")  # fmt: skip

    p.do("settle", "priced", unclear[0], "not_charged")
    code, receipt = p.do("run", "priced", item="b", run="m")
    p.check("charge_settled", "Once a person has said that it wasn't charged, does the same run finish?",
            code == 0 and p.urls(before) == ["b", "b"], f"{len(receipt['parts'])} part")  # fmt: skip


def upgraded(p: Place, change: Callable[[str, dict[str, Any]], None]) -> None:
    before = len(p.replay.log)
    _, first = p.do("run", "other", run="old", die="noted:1")
    time.sleep(p.lease)
    change("old", {"engine": "0.9"})
    code, said = p.do("run", "other", run="old")
    asked = len(p.urls(before))
    change("old", {"engine": "1.7"})
    later, _ = p.do("run", "other", run="old")
    p.check("upgraded", "Is a run that another main version began left alone, and one of a near version finished?",
            code == 75 and said["reason"] == "conflict" and asked == 1 and later == 0, said["said"])  # fmt: skip


def anywhere(p: Place) -> None:
    """The same plan by hand with nothing but this disk, and as a scheduler would start it, with a control plane's file."""
    here = Place("by hand", "here", p.work / "by-hand", p.replay, env=p.env)
    here.work.mkdir()
    alone, receipt = here.do("run", "other", run="weekly")
    choices = p.work / "choices.json"
    choices.write_text(
        json.dumps({"version": 1, "sources": {"other": {"id": "7", "limits": {"requests_per_second": 2}}}})
    )
    given = [sys.executable, "-m", "spikes.factory.child", "run", "other", "--project", str(PROJECT), "--run", "weekly",
             "--state", p.state, "--disk", str(p.work / "here" if p.state == "here" else p.work / "scheduled"), "--choices", str(choices)]  # fmt: skip
    given += ["--files", str(p.work / "bucket")] if p.state.startswith("postgresql:") else []
    bare = {
        k: v
        for k, v in (os.environ | p.env).items()
        if k.startswith(("SPIKE_", "SSL_", "RIVERS_", "HF_", "HTTPS_", "NO_PROXY", "PYTHONPATH"))
    }
    before = len(p.replay.log)
    ran = subprocess.run(given, env={**bare, "PATH": os.defpath}, capture_output=True, text=True, check=False)  # noqa: S603
    other = json.loads(ran.stdout or "{}")
    times = [a.at for a in p.replay.asked(before)]
    gap = min((b - a for a, b in zip(times, times[1:], strict=False)), default=0)
    same = ("plan_digest", "source_revision", "job", "partition")
    p.check("anywhere", "Is it the same plan and result by hand, and from a scheduler with a control plane's choices?",
            alone == 0 and all(receipt[k] == other.get(k) for k in same) and other.get("choice") == "7" and gap > 0.45,
            f"same plan, job and files; the choice slowed it to one in {gap:.1f} s, and the receipt names it")  # fmt: skip


def unreachable(p: Place, state: str) -> None:
    before = len(p.replay.log)
    gone = Place(p.name, state, p.work, p.replay, env=p.env)
    code, said = gone.do("run", "other", run="nowhere")
    p.check("no_state", "When the state can't be reached, is nobody asked anything?",
            code == 75 and said["reason"] == "state_unavailable" and not p.urls(before), said["said"])  # fmt: skip


def all_of(p: Place, change: Callable[[str, dict[str, Any]], None], nowhere: str) -> None:
    started_twice(p)
    killed(p)
    hung(p)
    cancelled(p)
    shared_pace(p)
    paid(p)
    upgraded(p, change)
    anywhere(p)
    unreachable(p, nowhere)


def job_named(state: Any, run: str) -> tuple[str, dict[str, Any]]:
    return next((key, said) for key in state.names("job/") if (said := state.read(key))["run"] == run)


def edits(state: Any) -> Callable[[str, dict[str, Any]], None]:
    def change(run: str, new: dict[str, Any]) -> None:
        key, _ = job_named(state, run)
        state.change([key], lambda held: {key: {**held[key], **new}})

    return change


def postgres(work: Path) -> tuple[str, Callable[[], None]] | None:
    """A server of its own in a folder, where the machine has one to start."""
    found = sorted(Path("/usr/lib/postgresql").glob("*/bin"))
    if not found:
        return None
    data, sockets = work / "pg", Path(tempfile.mkdtemp(prefix="pg"))
    user = ["runuser", "-u", "postgres", "--"] if os.geteuid() == 0 else []
    if user:
        for folder in (work, *work.parents):
            if (
                folder.stat().st_uid == 0
                and folder != Path("/")
                and folder.is_relative_to(tempfile.gettempdir())
            ):
                folder.chmod(0o755)
        for folder in (data, sockets):
            folder.mkdir(exist_ok=True)
            shutil.chown(folder, "postgres")

    def call(*given: str) -> None:
        subprocess.run([*user, *given], check=True, capture_output=True, cwd="/")  # noqa: S603

    call(str(found[-1] / "initdb"), "-D", str(data), "-U", "spike", "--auth=trust")
    call(str(found[-1] / "pg_ctl"), "-D", str(data), "-w", "-l", str(sockets / "log"), "-o", f"-k {sockets} -c listen_addresses=''", "start")  # fmt: skip
    return f"postgresql://spike@/postgres?host={sockets}", lambda: call(str(found[-1] / "pg_ctl"), "-D", str(data), "-m", "immediate", "stop")  # fmt: skip


def main(work: Path) -> list[dict[str, str]]:
    from spikes.factory.state import Postgres, Sqlite

    os.environ |= {"RIVERS_CONTACT": "rivers admin@example.com", "RIVERS_KEY": "Bearer made-up-key-0000"}
    replay = {}
    for name in ("sqlite", "postgres"):
        (work / name).mkdir()
        replay[name] = Replay(work / name).add(PROJECT / "fixtures")
    checks: list[dict[str, str]] = []
    starting = threading.Lock()

    def on(name: str) -> list[dict[str, str]]:
        place = Place(name, "here", work / name, replay[name])
        before = dict(os.environ)
        with starting:
            place.replay.start(work / name)
            place.env = {k: v for k, v in os.environ.items() if k.startswith(("SPIKE_", "SSL_CERT"))}
            os.environ.clear()
            os.environ.update(before)
        if name == "sqlite":
            (place.work / "here").mkdir()
            all_of(place, edits(Sqlite(place.work / "here" / "state.db")), f"sqlite:{work}")
            return place.checks
        server = postgres(place.work)
        if server is None:
            return [
                {
                    "name": "all",
                    "on": name,
                    "question": "",
                    "verdict": "not run",
                    "why": "no Postgres on this machine",
                }
            ]
        place.state, stop = server
        try:
            all_of(place, edits(Postgres(place.state)), "postgresql://spike@/postgres?host=/nowhere")
        finally:
            stop()
        return place.checks

    with ThreadPoolExecutor(2) as pool:
        for said in pool.map(on, ("sqlite", "postgres")):
            checks += said
    return checks


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as held:
        found = main(Path(held))
    if "--check" in sys.argv:  # on another machine than the one the results came from
        sys.exit(any(c["verdict"] != "pass" for c in found))
    RESULTS.write_text(json.dumps({"checks": found}, indent=1) + "\n")
    sys.exit(any(c["verdict"] == "fail" for c in found))
