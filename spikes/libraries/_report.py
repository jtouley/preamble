"""Collects one script's checks and writes spikes/results/lib_<topic>.json."""

import json
import platform
from importlib.metadata import version
from pathlib import Path
from typing import Any

RESULTS = Path(__file__).parents[1] / "results"


class Report:
    def __init__(self, topic: str, *packages: str) -> None:
        self.topic = topic
        self.packages = {name: version(name) for name in packages}
        self.packages["python"] = platform.python_version()
        self.checks: list[dict[str, Any]] = []

    def add(self, library: str, check: str, ok: bool | None, why: str, value: Any = None) -> None:
        verdict = "n/a" if ok is None else "pass" if ok else "fail"
        row = {"library": library, "check": check, "verdict": verdict, "why": why}
        if value is not None:
            row["value"] = value
        self.checks.append(row)
        print(f"{verdict:4} {library} | {check} | {why}" + ("" if value is None else f" | {value}"))

    def save(self) -> None:
        RESULTS.mkdir(exist_ok=True)
        body = {"topic": self.topic, "packages": self.packages, "checks": self.checks}
        (RESULTS / f"lib_{self.topic}.json").write_text(json.dumps(body, indent=1) + "\n")
