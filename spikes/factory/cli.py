"""The one way in, for a person, a scheduler and a workflow: `python -m spikes.factory.cli <command> ...`.

Where it runs decides three arguments and nothing else: where the state is, where the files go, and which disk to use.
"""

import argparse
import importlib
import json
import sys
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from .formats import Choices, offer
from .model import Refused, load, plan
from .state import Folder, Postgres, Sqlite, Unavailable
from .work import Runner, Stopped


def opened(where: str, disk: Path, files: Path | None = None, every_s: float = 60) -> tuple[Any, Any]:
    """State and files: `here`, `sqlite:<path>`, a Postgres address, or `hub:<dataset>`."""
    disk.mkdir(parents=True, exist_ok=True)
    if where.startswith("hub:"):
        from .hub import Hub

        hub = Hub(where.removeprefix("hub:"), disk, every_s=every_s)
        return hub, hub
    objects = Folder(files, shared=True) if files else Folder(disk / "objects")
    if where.startswith("sqlite:"):
        return Sqlite(Path(where.removeprefix("sqlite:"))), objects
    return (Postgres(where) if where.startswith("postgresql:") else Sqlite(disk / "state.db")), objects


def chosen(path: Path | None, state: Any, stand_s: float = 7 * 86_400) -> dict[str, Any]:
    """A person's choices. Ones that can't be read, or say a word we don't know, are never passed over: the last good
    ones stand for a week, and after that, or without any, nobody is asked. Ones from before also stand when this start names no file, so that a
    pause isn't lifted by leaving an argument out. A file without sources lifts them."""
    if path is None:
        return dict((state.read("choices") or {"sources": {}})["sources"])
    try:
        said = Choices.model_validate_json(path.read_text()).model_dump(mode="json", exclude_none=True)
    except (OSError, ValueError):
        last = state.read("choices")
        if last is None or time.time() - last["read_at"] > stand_s:
            old = "none from before" if last is None else "the ones from before are too old"
            raise Stopped("held", "choices_unreadable", f"the choices can't be read, and there are {old}") from None  # fmt: skip
        return dict(last["sources"])
    now = time.time()

    def noted(held: Mapping[str, Any]) -> dict[str, Any]:
        was = held["choices"] or {"read_at": 0}
        new = was.get("sources") != said["sources"] or now - was["read_at"] > stand_s / 7
        return {"choices": {**said, "read_at": now}} if new else {}

    state.change(["choices"], noted)
    return dict(said["sources"])


def done(given: argparse.Namespace) -> int:
    """One command, and its answer as JSON."""
    project = load(given.project)
    if given.command in ("check", "offer"):
        said = offer(given.project, project)
        print(
            json.dumps(
                said
                if given.command == "offer"
                else {"name": project.name, "sources": sorted(project.sources)},
                sort_keys=True,
            )
        )
        return 0
    inputs = dict(one.split("=", 1) for one in given.set)
    if given.command == "plan":
        made = plan(given.project, project, given.source, inputs)
        print(json.dumps({"digest": made.digest, "plan": made.model_dump(mode="json"), "values": made.explain()}, indent=1, sort_keys=True, default=sorted))  # fmt: skip
        return 0
    state, objects = opened(given.state, given.disk, given.files, given.every)
    choices = chosen(given.choices, state, given.choices_stand * 86_400)
    runner = Runner(state, objects, given.disk, choices=choices, lease_s=given.lease)
    if given.command in ("runs", "unclear", "settle", "expire"):
        return looked_after(given, runner, state)
    made = plan(given.project, project, given.source, inputs)
    receipt = (
        {"state": runner.cancel(made, given.run)}
        if given.command == "cancel"
        else runner.run(made, given.run)
    )
    print(json.dumps(receipt, sort_keys=True))
    return 0


def looked_after(given: argparse.Namespace, runner: Runner, state: Any) -> int:
    if given.command == "runs":
        for name in state.names("runs/"):
            print(json.dumps(state.read(name), sort_keys=True))
    elif given.command == "settle":
        runner.settle(given.source, given.what[0], charged=given.what[1] == "charged")
    else:
        print(json.dumps(runner.expire() if given.command == "expire" else runner.unclear(given.source)))
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="preamble")
    parser.add_argument(
        "command", choices=["check", "offer", "plan", "run", "cancel", "runs", "expire", "unclear", "settle"]
    )
    parser.add_argument("source", nargs="?")
    parser.add_argument("what", nargs="*")
    parser.add_argument("--project", type=Path, default=Path())
    parser.add_argument("--with", dest="extensions", action="append", default=[], help="a module with the project's own parts; a real one is found by its package's entry point")  # fmt: skip
    parser.add_argument("--set", action="append", default=[], metavar="NAME=VALUE")
    parser.add_argument("--run", default="by-hand")
    parser.add_argument("--state", default="here")
    parser.add_argument("--disk", type=Path, default=Path(".preamble"))
    parser.add_argument(
        "--files", type=Path, help="a folder that the machines share, where the state is in Postgres"
    )
    parser.add_argument("--choices", type=Path)
    parser.add_argument(
        "--choices-stand",
        type=float,
        default=7,
        metavar="DAYS",
        help="how long the last good choices hold when new ones can't be read",
    )
    parser.add_argument(
        "--every", type=float, default=60, help="seconds between two checkpoints, where one is slow"
    )
    parser.add_argument("--lease", type=float, default=300)
    given = parser.parse_args(argv)
    for module in given.extensions:
        importlib.import_module(module)
    try:
        return done(given)
    except Stopped as exc:
        # waiting and held are no fault, so a scheduler doesn't raise an alarm: 75 is "try again later".
        print(json.dumps({"state": exc.state, "reason": exc.reason, "said": str(exc)}), file=sys.stderr)
        return 75 if exc.state in ("waiting", "held") else 1
    except Unavailable as exc:
        print(json.dumps({"state": "held", "reason": "state_unavailable", "said": str(exc)}), file=sys.stderr)
        return 75
    except Refused as exc:
        print(json.dumps({"state": "refused", "reason": "configuration", "said": str(exc)}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
