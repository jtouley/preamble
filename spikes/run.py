"""Runs the spikes: `python3 -m spikes.run [candidate ...] [--probe NAME]`. Needs uv, openssl and nothing else.

Each candidate is a script under spikes/candidates/ with its own locked environment, so no candidate's dependencies
reach another's or Preamble's. Results go to spikes/results/<candidate>.json.
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from .common.probes import PROBES, Probe, Run, verdict
from .common.publisher import KEY, Publishers, State, make_certificates

HERE = Path(__file__).parent
CANDIDATES, RESULTS = HERE / "candidates", HERE / "results"
PROXY = ("http_proxy", "https_proxy", "all_proxy", "no_proxy")
KEPT_BACK = (
    "CERT",
    "CA_BUNDLE",
    "TOKEN",
    "SECRET",
    "PASSWORD",
    "CREDENTIAL",
    "AUTH",
    "API_KEY",
    "ACCESS_KEY",
)


def uv(*args: str) -> str:
    done = subprocess.run(["uv", *args], check=True, capture_output=True, text=True, cwd=HERE.parent)  # noqa: S603, S607
    return done.stdout.strip()


def command(script: Path) -> list[str]:
    """How to start a candidate: its own environment's Python, or for a tool outside Python its wrapper."""
    uv("sync", "--script", str(script), "--locked", "--quiet")
    return [uv("python", "find", "--script", str(script)), str(script)]


def versions(script: Path) -> dict[str, str]:
    python = uv("python", "find", "--script", str(script))
    listed = json.loads(uv("pip", "list", "--python", python, "--format", "json"))
    return {item["name"]: item["version"] for item in listed}


def size_mib(script: Path) -> float:
    site = Path(uv("python", "find", "--script", str(script))).parent.parent / "lib"
    return round(
        sum(p.stat().st_size for p in site.rglob("*") if p.is_file() and not p.is_symlink()) / 2**20, 1
    )


class Watched:
    """A process, its peak memory and its time."""

    def __init__(self, argv: list[str], env: dict[str, str], cwd: Path, text: Path) -> None:
        self.peak_kib, self.started = 0, time.monotonic()
        with text.open("ab") as said:
            self.process = subprocess.Popen(argv, env=env, cwd=cwd, stdout=said, stderr=said)  # noqa: S603
        threading.Thread(target=self._watch, daemon=True).start()

    def _watch(self) -> None:
        status = Path(f"/proc/{self.process.pid}/status")
        while self.process.poll() is None:
            try:
                line = next(x for x in status.read_text().splitlines() if x.startswith("VmHWM"))
                self.peak_kib = max(self.peak_kib, int(line.split()[1]))
            except (OSError, StopIteration):
                return
            time.sleep(0.01)

    def wait(self, timeout: float) -> int:
        try:
            self.process.wait(max(0.1, timeout - (time.monotonic() - self.started)))
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
            self.seconds = time.monotonic() - self.started
            return -1
        self.seconds = time.monotonic() - self.started
        return self.process.returncode


def environment(folder: Path, tls: Publishers, plain: Publishers, ca: Path, probe: Probe) -> dict[str, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if k.lower() not in PROXY and not any(part in k.upper() for part in KEPT_BACK)
    }
    env |= {
        "PYTHONPATH": str(HERE.parent), "PYTHONDONTWRITEBYTECODE": "1", "HOME": str(folder / "home"),
        "SPIKE_TLS_PORT": str(tls.server_port), "SPIKE_PLAIN": f"http://127.0.0.1:{plain.server_port}/~",
        "SPIKE_CONNECTS": str(folder / "connects.jsonl"), "SPIKE_KEY": KEY,
    }  # fmt: skip
    if not probe.untrusted:
        env |= {name: str(ca) for name in ("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE")}
    return env | probe.env


def ask(
    argv: list[str], probe: Probe, certificates: tuple[Path, Path], keep: Path | None = None
) -> dict[str, Any]:
    """Put one question to one candidate."""
    state = State()
    ca, leaf = certificates
    with tempfile.TemporaryDirectory() as held:
        folder = Path(held)
        tls, plain = Publishers(state, leaf).start(), Publishers(state).start()
        for name in ("out", "state", "home", "cwd"):
            (folder / name).mkdir()
        (folder / "connects.jsonl").touch()
        task = {**probe.task, "out": str(folder / "out"), "state": str(folder / "state")}
        (folder / "task.json").write_text(json.dumps(task))
        env = environment(folder, tls, plain, ca, probe)
        text, first, watched, code = folder / "said.txt", 0, [], 0
        for turn in range(probe.runs):
            state.healed, first = turn > 0, len(state.log)
            watched = [
                Watched([*argv, str(folder / "task.json")], env, folder / "cwd", text)
                for _ in range(probe.at_once)
            ]
            code = max((w.wait(probe.timeout) for w in watched), key=abs)
        for server in (tls, plain):
            server.shutdown()
            server.server_close()
        seen = Run(
            code, state.log, [json.loads(x) for x in (folder / "connects.jsonl").read_text().splitlines()],
            folder / "out", folder / "state", text.read_text(errors="replace"), first,
            base=f"http://127.0.0.1:{plain.server_port}/~" if argv[-1].endswith(".http.py") else "https://",
        )  # fmt: skip
        answer, why = verdict(probe, seen)
        if keep:
            keep.mkdir(parents=True, exist_ok=True)
            requests = [f"{s.host}{s.path} {s.status} {s.sent}" for s in state.log]
            left = [f"{p.relative_to(folder)} {p.stat().st_size}" for p in seen.files()]
            notes = "\n".join([f"exit {code}: {answer}: {why}", *requests, "--", *left, "--", seen.text])
            (keep / f"{probe.name}.txt").write_text(notes)
    return {
        "verdict": answer, "why": why, "requests": len(state.log),
        "seconds": round(max(w.seconds for w in watched), 2), "peak_mib": round(max(w.peak_kib for w in watched) / 1024),
    }  # fmt: skip


def answers_of(name: str, script: Path, probes: list[Probe], jobs: int, keep: Path | None) -> dict[str, Any]:
    """Every probe's answer from one candidate."""
    argv, outside = command(script), script.stem.endswith(".http")

    def answer(probe: Probe) -> dict[str, Any]:
        if outside and not probe.in_http:
            return {"verdict": "not run", "why": "the spike runs this tool over plain HTTP on this machine"}
        return ask(argv, probe, certificates, keep and keep / name)

    with tempfile.TemporaryDirectory() as held:
        certificates = make_certificates(Path(held))
        # The cost of a large file is measured with nothing else running.
        quick, alone = [p for p in probes if p.name != "large"], [p for p in probes if p.name == "large"]
        with ThreadPoolExecutor(jobs) as pool:
            said = dict(zip([p.name for p in quick], pool.map(answer, quick), strict=True))
        return said | {p.name: answer(p) for p in alone}


def save(name: str, script: Path, answers: dict[str, Any]) -> None:
    packages, size = versions(script), size_mib(script)
    if program := script.stem.endswith(".http") and os.environ.get(f"SPIKE_{name.upper()}"):
        size = round(Path(program).stat().st_size / 2**20, 1)
    doc = {"candidate": name, "packages": packages, "installed_mib": size, "probes": answers}
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / f"{name}.json").write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")


def main() -> None:
    options = argparse.ArgumentParser(description=__doc__)
    options.add_argument("candidates", nargs="*", help="default: every script in spikes/candidates")
    options.add_argument(
        "--probe", action="append", help="only this probe; results are printed and not saved"
    )
    options.add_argument("--keep", type=Path, help="a folder for what each run said and asked for")
    options.add_argument("--jobs", type=int, default=4, help="probes at the same time")
    given = options.parse_args()
    known = {p.stem.removesuffix(".http"): p for p in sorted(CANDIDATES.glob("*.py")) if p.stem != "__init__"}
    probes = [p for p in PROBES if not given.probe or p.name in given.probe]
    for name in given.candidates or known:
        answers = answers_of(name, known[name], probes, given.jobs, given.keep)
        for probe, said in answers.items():
            print(f"{name:16} {probe:18} {said['verdict']:12} {said['why']}", flush=True)
        if not given.probe:
            save(name, known[name], answers)


if __name__ == "__main__":
    sys.exit(main())
