"""Preamble's side of the plug: three documents, each with a version, and turns that it keeps by itself.

Out goes `offer`, what there is to run and to choose. In come the choices. Out goes one line for each run. Whoever makes
the choices is a program of its own (`plane.py` is one, a file written by hand another), and Preamble runs without any.
"""

import hashlib
import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from spikes.composed.config import Plan, Policy, Project, plan


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Choice(Strict):
    id: str
    paused: bool = False
    policy: Policy = Policy()


class Choices(Strict):
    version: Literal[1]
    sources: dict[str, Choice]


class Held(Exception):
    """This may not start now."""


def offer(project: Project) -> dict[str, Any]:
    """What a page or a command can show, without reading Preamble's code or its configuration."""
    return {
        "version": 1,
        "sources": {name: {"plan": plan(project, name).digest} for name in project.sources},
        "choice": Choice.model_json_schema(),
    }  # fmt: skip


def read(body: bytes, digest: str, last_good: Path) -> Choices:
    """The choices, or the last ones that could be read. With neither, nothing may start: a pause might be among them."""
    try:
        if hashlib.sha256(body).hexdigest() != digest:
            raise ValueError("not its digest")
        said = Choices.model_validate_json(body)
    except (ValidationError, ValueError) as exc:
        if not last_good.exists():
            raise Held("the choices can't be read, and there is no earlier copy") from exc
        return Choices.model_validate_json(last_good.read_bytes())
    last_good.write_bytes(body)
    return said


def admitted(project: Project, name: str, choices: Choices | None) -> Plan:
    """The plan for a source after the choices. They can stop a source or tighten its limits, and never loosen one."""
    made = plan(project, name)
    chosen = choices.sources.get(name) if choices else None  # None where no control plane is set up
    if chosen is None:
        return made
    if chosen.paused:
        raise Held(f"{name} is paused by choice {chosen.id}")
    policy = made.policy.tightened(chosen.policy)
    if not policy.may_store:
        raise Held(f"{name} may not be stored, by choice {chosen.id}")
    if policy.robots_unreadable == "fetch":  # the project's to allow, and never a choice's
        policy = policy.model_copy(update={"robots_unreadable": made.policy.robots_unreadable})
    return made.model_copy(update={"policy": policy})


class Turns:
    """One run of a source at a time, whoever starts it. A run that died stops counting when its time is up."""

    def __init__(self, path: Path) -> None:
        self.path = path
        with closing(self._open()) as db:
            db.execute("create table if not exists running (source text primary key, run text, until real)")

    def _open(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=10, isolation_level=None)

    def take(self, source: str, run: str, seconds: float) -> None:
        now = time.time()
        with closing(self._open()) as db:
            db.execute("begin immediate")
            db.execute("delete from running where until < ?", [now])
            other = db.execute("select run from running where source = ?", [source]).fetchone()
            if not other:
                db.execute("insert into running values (?, ?, ?)", [source, run, now + seconds])
            db.execute("commit")
        if other:
            raise Held(f"{source} is already being read by {other[0]}")


def report(path: Path, run: str, source: str, outcome: str, reason: str = "") -> None:
    line = {"version": 1, "run": run, "source": source, "outcome": outcome, "reason": reason}
    with path.open("a") as log:
        log.write(json.dumps(line) + "\n")
