# /// script
# requires-python = "==3.13.*"
# dependencies = ["frictionless==5.21.0", "bagit==1.9.0", "pydantic==2.14.4"]
# ///
"""Can a Data Package or a BagIt bag be the receipt? Compared with a short pydantic one."""

import json
import re
import subprocess
import sys
from importlib.metadata import PackageNotFoundError, requires
from pathlib import Path

from frictionless import Package

from spikes.libraries._descriptor_others import bagit_checks, pydantic_checks
from spikes.libraries._payload import BODY, CUSTOM, DIGEST, SOURCE, alter, fresh
from spikes.libraries._report import Report

FRICTIONLESS = str(Path(sys.executable).parent / "frictionless")


def validate(folder: Path, **extra: str) -> tuple[bool, str, dict]:
    """`frictionless validate`: (valid, what it did, the resource written)."""
    resource = {"name": "rates", "path": "rates.csv", "bytes": len(BODY), "hash": f"sha256:{DIGEST}",
                "sources": [SOURCE], "licenses": [{"name": "CC0-1.0"}], **CUSTOM, **extra}  # fmt: skip
    (folder / "datapackage.json").write_text(json.dumps({"name": "x", "resources": [resource]}))
    done = subprocess.run([FRICTIONLESS, "validate", "datapackage.json", "--json"], cwd=folder,  # noqa: S603
                          capture_output=True, text=True, check=False)  # fmt: skip
    told = json.loads(done.stdout)
    task = told["tasks"][0]
    errors = [e["type"] for e in task["errors"]]
    read = f"{task['type']} task, rows read: {task['stats'].get('rows', 'none')}, errors {errors}"
    return told["valid"], read, resource


def frictionless_checks(report: Report) -> None:
    for library, extra in (("frictionless", {}), ("frictionless, type=file", {"type": "file"})):
        folder = fresh()
        good, how, resource = validate(folder, **extra)
        unchanged = (folder / "rates.csv").read_bytes() == BODY
        alter(folder / "rates.csv")
        bad, how_bad, _ = validate(folder, **extra)
        report.add(library, "altered_byte_caught", good and not bad, how_bad)
        report.add(library, "checks_without_reading_a_table", "file task" in how, how)
        report.add(library, "payload_unchanged", unchanged, "the file stays where and as it was")
        (folder / "extra.csv").write_text("x\n")
        (folder / "rates.csv").write_bytes(BODY)
        report.add(library, "notices_an_unlisted_file", not validate(folder, **extra)[0],
                   "a second file beside the listed one")  # fmt: skip
    kept = Package({"name": "x", "resources": [resource]}).to_descriptor()["resources"][0]
    lost = [k for k in ("path", "bytes", "hash", "sources", "licenses", *CUSTOM)
            if kept.get(k) != resource[k]]  # fmt: skip
    report.add("frictionless", "carries_the_receipt", not lost,
               f"per resource, custom properties kept through a load; lost: {lost or 'none'}")  # fmt: skip


def closure(name: str, seen: set[str]) -> set[str]:
    for line in requires(name) or []:
        needed = re.match(r"[A-Za-z0-9_.-]+", line).group(0).lower().replace("_", "-")
        if "extra ==" not in line and needed not in seen:
            try:
                requires(needed)
            except PackageNotFoundError:
                continue  # a marker left it out on this platform
            seen.add(needed)
            closure(needed, seen)
    return seen


def main() -> None:
    report = Report("descriptor", "frictionless", "bagit", "pydantic")
    frictionless_checks(report)
    bagit_checks(report)
    pydantic_checks(report)
    for library, module in (("frictionless", "frictionless"), ("bagit", "bagit"),
                            ("pydantic receipt", "pydantic")):  # fmt: skip
        needed = closure(module, set())
        report.add(library, "dependencies", None, f"distributions it pulls in: {sorted(needed)}",
                   len(needed))  # fmt: skip
        imports = "from pydantic import BaseModel" if module == "pydantic" else f"import {module}"
        code = f"import time; t = time.perf_counter(); {imports}; print(time.perf_counter() - t)"
        best = min(float(subprocess.run([sys.executable, "-c", code], capture_output=True,  # noqa: S603
                                        text=True, check=True).stdout) for _ in range(5))  # fmt: skip
        report.add(library, "import_ms", None, "best of 5 fresh interpreters", round(best * 1000, 1))
    report.save()


main()
