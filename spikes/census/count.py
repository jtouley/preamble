"""List every code and settings file of the projects, and check that each ends with exactly one verdict.

`SPIKE_PROJECTS=<folder of read-only checkouts> python -m spikes.census.count list health` prints what has to be judged.
`... count check` compares the verdicts in `spikes/census/*.json` with the files, and writes `results/census.json`. It
fails when a file or a function has no verdict, has two, or doesn't exist. The list is made by this script. The verdicts
come from reading the code, by agents that were given the same instructions. Nothing of the projects was run.
"""

import ast
import json
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any

FOLDERS = {
    "health": "health-data-registry", "coffee": "coffee-data-tracker", "wine": "wine-registry",
    "quantflux": "quantflux", "covenant": "covenant",
}  # fmt: skip
CODE = {".py", ".sh", ".tf", ".js", ".mjs", ".ts"}
SETTINGS = re.compile(r"^(\.github/workflows|config|control_plane|admin|configs?)/.*\.(ya?ml|toml|json|sql)$")
TESTS = re.compile(r"(^|/)(tests?|fuzz|compat|fixtures)/|(^|/)conftest\.py$")
LONG = 300
STARTS = {
    ".sql": re.compile(r"(?:create table|alter table|insert into) ([\w.]+)"),
    ".tf": re.compile(r"(resource|module|variable|locals|data)(?: \"([\w-]+)\")?(?: \"([\w-]+)\")?"),
}  # fmt: skip
VERDICTS = {
    "moves",
    "split",
    "stays",
}  # the file goes to Preamble, some of its units do, or it is the project's own
PARTS = {
    "connections", "rules and pace", "state", "runs", "control", "schedule", "configuration", "readers", "crawlers",
    "browser", "paid calls", "storage", "reporting",
}  # fmt: skip


def blocks(text: str, start: re.Pattern[str]) -> dict[str, int]:
    """The lines from each match of `start` to the next one. Those above the first are left over."""
    rows = text.splitlines()
    at = [
        (n, " ".join(filter(None, found.groups())))
        for n, row in enumerate(rows)
        if (found := start.match(row))
    ]
    sizes: dict[str, int] = {}
    if not at:
        return sizes
    for (n, name), (end, _) in zip(at, [*at[1:], (len(rows), "")], strict=True):
        sizes[name] = sizes.get(name, 0) + end - n
    return sizes


def python(text: str) -> dict[str, int]:
    """Functions and classes. A class longer than `LONG` is taken by method, or its larger half would speak for it."""
    found: dict[str, int] = {}
    todo = [("", node) for node in ast.parse(text).body]
    while todo:
        within, node = todo.pop(0)
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            first = min([node.lineno, *(d.lineno for d in node.decorator_list)])
            size = (node.end_lineno or first) - first + 1
            if isinstance(node, ast.ClassDef) and size > LONG:
                todo += [(f"{node.name}.", child) for child in node.body]
            else:
                found[within + node.name] = found.get(within + node.name, 0) + size
    return found


def units(path: Path) -> dict[str, int]:
    """The parts of a file that can have a verdict of their own, with their lines. What is left over is `(rest)`."""
    text = path.read_text(errors="replace")
    if path.suffix == ".py":
        found = python(text)
    elif path.parent.name == "workflows":
        found = blocks(text.partition("\njobs:\n")[2], re.compile(r"  ([\w-]+):\s*(?:#.*)?$"))
    elif path.suffix in STARTS:
        found = blocks(text, STARTS[path.suffix])
    else:
        found = {}
    return found | {"(rest)": len(text.splitlines()) - sum(found.values())}


def files(project: str) -> tuple[str, dict[str, dict[str, int]], Counter[str]]:
    root = Path(os.environ["SPIKE_PROJECTS"]) / FOLDERS[project]
    git = ["git", "-C", str(root)]
    commit = subprocess.check_output([*git, "rev-parse", "--short=7", "HEAD"], text=True).strip()  # noqa: S603
    names = subprocess.check_output([*git, "ls-files"], text=True).splitlines()  # noqa: S603 - fixed words
    listed, left = {}, Counter[str]()
    for name in names:
        path = root / name
        if TESTS.search(name):
            left["tests"] += 1
        elif path.suffix == ".csv":
            left["lists in CSV files"] += 1
        elif path.is_file() and (path.suffix in CODE or SETTINGS.search(name)):
            listed[name] = units(path)
        else:
            left["not code: models, contracts, documents, data"] += 1
    return commit, listed, left


def verdicts(said: dict[str, Any]) -> list[tuple[str, str | None]]:
    """Every unit that a split file names, with the part it goes to, or None if it stays."""
    return [(unit, part) for part, units in said["moves"].items() for unit in units] + [
        (unit, None) for unit in said["stays"]
    ]


def faults(listed: dict[str, dict[str, int]], judged: dict[str, Any]) -> list[str]:
    """What stands between the verdicts and a list that adds up."""
    wrong = [f"{name}: no verdict" for name in listed.keys() - judged.keys()]
    wrong += [f"{name}: no such file" for name in judged.keys() - listed.keys()]
    for name in listed.keys() & judged.keys():
        said = judged[name]
        if said["verdict"] not in VERDICTS or not said.get("why"):
            wrong.append(f"{name}: needs one of {sorted(VERDICTS)} and a reason")
            continue
        parts = {said["part"]} if said["verdict"] == "moves" else set()
        if said["verdict"] == "split":
            units = Counter(unit for unit, _ in verdicts(said))
            differ = units.keys() ^ listed[name].keys() | {unit for unit, times in units.items() if times > 1}
            wrong += [f"{name}: {unit} needs one verdict" for unit in differ]
            parts = set(said["moves"])
        wrong += [f"{name}: {part} is no part" for part in parts - PARTS]
    return sorted(wrong)


def tally(listed: dict[str, dict[str, int]], judged: dict[str, Any]) -> dict[str, Any]:
    lines, parts = Counter[str](), Counter[str]()
    for name, sizes in listed.items():
        said = judged[name]
        rows = verdicts(said) if said["verdict"] == "split" else [(unit, said.get("part")) for unit in sizes]
        for unit, part in rows:
            lines["moves" if part else "stays"] += sizes[unit]
            if part:
                parts[part] += sizes[unit]
    files_by = Counter(said["verdict"] for said in judged.values())
    return {"files": dict(files_by), "lines": dict(lines), "parts": dict(parts)}


def main() -> None:
    if sys.argv[1] == "list":
        print(json.dumps(files(sys.argv[2])[1], indent=1))
        return
    result, bad = {}, []
    for project in FOLDERS:
        commit, listed, left = files(project)
        judged = json.loads((Path(__file__).parent / f"{project}.json").read_text())
        wrong = faults(listed, judged)
        bad += [f"{project}: {fault}" for fault in wrong]
        if not wrong:
            result[project] = {"commit": commit, "not_listed": dict(left), **tally(listed, judged)}
    if bad:
        raise SystemExit("\n".join(bad))
    results = Path(__file__).parents[1] / "results" / "census.json"
    results.write_text(json.dumps(result, indent=1, sort_keys=True) + "\n")
    print(json.dumps(result, indent=1, sort_keys=True))


if __name__ == "__main__":
    main()
