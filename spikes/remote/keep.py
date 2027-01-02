"""Keep a run somewhere that outlives the machine, and bring it back to an empty one.

The store is Covenant's own interface (`covenant.lake.remote.Store`), which has a class for Hugging Face datasets and one
for a folder. Nothing that is sent is ever changed there, so two machines can't undo each other's work:

    objects/<sha256>                          a file as the publisher sent it
    parts/<plan>/<run>/<ordinal>-<hash>.json  the note that says so, which is the checkpoint
    receipts/<plan>/<run>.json                written once, when the last part is in

The files go in one commit and the notes in the next, so no note is there without its file.
"""

import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Protocol

from spikes.composed.engine import Runner

TRIES = 5


class Store(Protocol):
    def state(self, dataset: str) -> tuple[bool, str]: ...
    def files(self, dataset: str, state: str) -> set[str]: ...
    def commit(self, dataset: str, files: dict[str, Path], message: str, after: str) -> str: ...
    def fetch(self, dataset: str, name: str, state: str, folder: Path) -> Path: ...


class NotPrivate(ValueError):
    pass


def _private(store: Store, dataset: str) -> str:
    private, state = store.state(dataset)
    if private is not True:
        raise NotPrivate(f"{dataset} is not private, so nothing was sent or read")
    return state


def _add(store: Store, dataset: str, files: dict[str, Path]) -> int:
    """Send what is missing there. Another machine may commit in between, and then this looks again."""
    for attempt in range(1, TRIES + 1):
        state = _private(store, dataset)
        there = store.files(dataset, state)
        missing = {name: path for name, path in files.items() if name not in there}
        if not missing:
            return 0
        try:
            store.commit(dataset, missing, "preamble", state)
        except ValueError:  # Covenant's RemoteError is one
            if attempt == TRIES:
                raise
            continue
        return len(missing)
    raise AssertionError


def push(runner: Runner, store: Store, dataset: str, plan: str, run: str) -> int:
    rows = runner.db.execute(
        "SELECT ordinal, said FROM part WHERE plan = ? AND run = ?", (plan, run)
    ).fetchall()
    receipts = runner.db.execute(
        "SELECT id, said FROM receipt WHERE plan = ? AND run = ?", (plan, run)
    ).fetchall()
    hashes = {json.loads(said)["sha256"] for _, said in rows}
    with TemporaryDirectory() as held:
        notes = {}
        for ordinal, said in rows:
            name = f"parts/{plan}/{run}/{ordinal}-{hashlib.sha256(said.encode()).hexdigest()[:16]}.json"
            notes[name] = json.dumps({"ordinal": ordinal, "said": json.loads(said)})
        for receipt, said in receipts:
            notes[f"receipts/{plan}/{run}.json"] = json.dumps({"id": receipt, "said": json.loads(said)})
        paths = {}
        for number, (name, text) in enumerate(notes.items()):
            paths[name] = Path(held) / str(number)
            paths[name].write_text(text)
        sent = _add(store, dataset, {f"objects/{sha}": runner.objects / sha for sha in hashes})
        return sent + _add(store, dataset, paths)


def pull(runner: Runner, store: Store, dataset: str, plan: str, run: str) -> int:
    """What one run needs, and nothing else of the dataset. A file that isn't what its name says is left there."""
    state = _private(store, dataset)
    names = sorted(store.files(dataset, state))
    brought = 0
    with TemporaryDirectory() as held:

        def read(name: str) -> Any:
            return json.loads(store.fetch(dataset, name, state, Path(held)).read_bytes())

        notes = [read(name) for name in names if name.startswith(f"parts/{plan}/{run}/")]
        for note in sorted(notes, key=lambda note: note["said"]["retrieved_at"]):
            sha = note["said"]["sha256"]
            got = store.fetch(dataset, f"objects/{sha}", state, Path(held))
            brought += 1
            if hashlib.sha256(got.read_bytes()).hexdigest() != sha:
                continue
            got.replace(runner.objects / sha)
            row = (plan, run, note["ordinal"], json.dumps(note["said"]))
            runner.db.execute("REPLACE INTO part VALUES (?, ?, ?, ?)", row)
        if f"receipts/{plan}/{run}.json" in names:
            receipt = read(f"receipts/{plan}/{run}.json")
            text = json.dumps(receipt["said"], indent=1, sort_keys=True)
            runner.db.execute(
                "INSERT OR IGNORE INTO receipt VALUES (?, ?, ?, ?)", (receipt["id"], plan, run, text)
            )
    return brought
