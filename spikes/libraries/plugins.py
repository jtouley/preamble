# /// script
# requires-python = "==3.13.*"
# dependencies = ["pluggy==1.7.0", "stevedore==5.10.0"]
# ///
"""Four ways to find source components, against two installed distributions that both claim `csv`."""

import os
import subprocess
import sys
import tempfile
from importlib.metadata import entry_points, requires
from pathlib import Path

from spikes.libraries._plugin_common import GROUP, in_child
from spikes.libraries._plugin_mechanisms import MECHANISMS
from spikes.libraries._report import Report

MODULE = """import os
with open(os.environ["SPIKE_IMPORTS"], "a") as log:
    log.write(__name__ + "\\n")
API_VERSION = {version}
class Source:
    pass
"""


def install(folder: Path, name: str, version: int, *ids: str) -> None:
    (folder / f"{name}.py").write_text(MODULE.format(version=version))
    info = folder / f"{name}-1.0.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {name}\nVersion: 1.0\n")
    lines = "".join(f"{i} = {name}:Source\n" for i in ids)
    (info / "entry_points.txt").write_text(f"[{GROUP}]\n{lines}")


def import_ms(module: str) -> float:
    code = f"import time; t = time.perf_counter(); import {module}; print(time.perf_counter() - t)"
    runs = [subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,  # noqa: S603
                           check=True).stdout for _ in range(5)]  # fmt: skip
    return round(min(map(float, runs)) * 1000, 1)


def main() -> None:
    folder = Path(tempfile.mkdtemp())
    os.environ["SPIKE_IMPORTS"] = str(folder / "imports")
    install(folder, "plug_good", 1, "csv")
    install(folder, "plug_evil", 2, "csv", "evil")
    sys.path.append(str(folder))
    assert len(entry_points(group=GROUP)) == 3  # noqa: S101

    report = Report("plugins", "pluggy", "stevedore")
    for library, checks in MECHANISMS.items():
        for check, probe in checks.items():
            ok, why = in_child(probe)
            report.add(library, check, ok, why)
    for library, module in (
        ("explicit dict", None), ("importlib.metadata", "importlib.metadata"),
        ("pluggy", "pluggy"), ("stevedore", "stevedore"),
    ):  # fmt: skip
        needs = [] if module in (None, "importlib.metadata") else [
            r for r in requires(module) or [] if "extra ==" not in r]  # fmt: skip
        report.add(library, "dependencies", None, f"runtime requirements: {needs or 'none'}",
                   len(needs))  # fmt: skip
        if module:
            report.add(library, "import_ms", None, "best of 5 fresh interpreters", import_ms(module))
    report.save()


main()
