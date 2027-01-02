"""The one operation that everything shared rests on: a change that two machines can't both win."""

import hashlib
import json
import sys
import types
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from spikes import report
from spikes.factory.hub import Hub, NotPrivate
from spikes.factory.state import Sqlite


class Refusal(Exception):
    def __init__(self, status: int) -> None:
        self.response = types.SimpleNamespace(status_code=status)


class Pretend:
    """The Hub and its client as far as they were seen to behave (spikes/results/live_hub.json): a commit on top of an
    old parent is refused, and one that changes nothing is skipped by the client, which says it went well."""

    def __init__(self, folder: Path) -> None:
        self.folder, self.private, self.revisions = folder, True, [{".gitattributes": b""}]
        self.meanwhile: Callable[[], None] = lambda: None
        self.commits: list[set[str]] = []

    def repo_info(self, *_: Any, **__: Any) -> Any:
        return types.SimpleNamespace(private=self.private, sha=str(len(self.revisions) - 1))

    def list_repo_files(self, *_: Any, revision: str, **__: Any) -> list[str]:
        return list(self.revisions[int(revision)])

    def hf_hub_download(self, _: str, name: str, *, revision: str, **__: Any) -> str:
        file = self.folder / f"{revision}-{hashlib.sha256(name.encode()).hexdigest()}"
        file.write_bytes(self.revisions[int(revision)][name])
        return str(file)

    def create_commit(self, _: str, work: list[Any], *, parent_commit: str, **__: Any) -> None:
        first, self.meanwhile = self.meanwhile, lambda: None
        first()
        head = self.revisions[-1]
        new = {name: body for name, body in work if head.get(name) != body}
        if not new:
            return
        if parent_commit != str(len(self.revisions) - 1):
            raise Refusal(412)
        self.revisions.append(head | new)
        self.commits.append(set(new))


@pytest.fixture
def hub(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[[str], Hub]:
    def added(name: str, body: bytes | str) -> tuple[str, bytes]:
        return name, body if isinstance(body, bytes) else Path(body).read_bytes()

    client = types.ModuleType("huggingface_hub")
    client.CommitOperationAdd = added  # type: ignore[attr-defined]
    client.CommitOperationDelete = client.HfApi = None  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "huggingface_hub", client)
    monkeypatch.setattr("spikes.factory.hub.time.sleep", lambda _: None)
    there = Pretend(tmp_path)
    return lambda who: Hub("o/d", tmp_path / who, every_s=0, api=there)


def one_more(held: Any) -> dict[str, Any]:
    return {"count": {"n": (held["count"] or {"n": 0})["n"] + 1}}


@pytest.mark.smoke
def test_two_writers_of_the_same_content_both_count(hub: Callable[[str], Hub]) -> None:
    """The live run lost four of sixteen changes here: both writers made the same file out of the same start."""
    a, b = hub("a"), hub("b")
    a.api.meanwhile = lambda: b.change(["count"], one_more)
    a.change(["count"], one_more)
    assert a.read("count") == b.read("count") == {"n": 2}
    assert a.refused == 1


def test_a_late_writer_decides_again_on_what_is_there_now(hub: Callable[[str], Hub]) -> None:
    a, b = hub("a"), hub("b")

    def take(who: str) -> Callable[[Any], dict[str, Any]]:
        return lambda held: {"turn": held["turn"] or {"who": who}}

    a.api.meanwhile = lambda: b.change(["turn"], take("b"))
    assert a.change(["turn"], take("a"))["turn"] == {"who": "b"}


def test_a_cancelled_run_can_still_say_that_it_ended(hub: Callable[[str], Hub], tmp_path: Path) -> None:
    """Live, a run that was cancelled stayed `running` until its lease was over: the note of a page that still waited
    objected, and the change that ended the run was thrown away with it."""
    a, b = hub("a"), hub("b")
    a.every_s = 60
    a.change([], lambda _: {"job": {"state": "running", "cancel": False}})
    (tmp_path / "page").write_bytes(b"a page")
    ref = a.put(tmp_path / "page", hashlib.sha256(b"a page").hexdigest())

    def note(held: Any) -> dict[str, Any]:
        if held["job"]["cancel"]:
            raise LookupError
        return {"part": {"object_ref": ref}}

    a.change(["job"], note, soon=True)
    b.change(["job"], lambda held: {"job": {**held["job"], "cancel": True}})
    a.change(["job"], lambda held: {"job": {**held["job"], "state": "cancelled"}})
    assert b.read("job") == {"state": "cancelled", "cancel": True}
    assert b.read("part") is None
    assert ref not in a.api.revisions[-1], "a file went to the store, and no note names it"


def test_nothing_is_read_or_sent_where_others_can_see_it(hub: Callable[[str], Hub]) -> None:
    a = hub("a")
    a.api.private = False
    with pytest.raises(NotPrivate):
        a.change(["count"], one_more)
    assert all("state/count.json" not in files for files in a.api.revisions)


def test_sqlite_takes_all_of_a_change_or_none(tmp_path: Path) -> None:
    state = Sqlite(tmp_path / "state.db")
    state.change(["count"], one_more)

    def broken(_: Any) -> dict[str, Any]:
        raise LookupError

    with pytest.raises(LookupError):
        state.change(["count"], broken)
    state.change(["count"], one_more)
    assert state.read("count") == {"n": 2}


def test_the_decision_rests_on_what_passed() -> None:
    """One failure is known, and it's Covenant's. Any other, and anything blocked or not run, has to be looked at."""
    rows = json.loads((Path(report.__file__).parent / "evidence.json").read_text())
    found = {
        c["name"] for row in rows if "checks" in row for c in report.named(row) if c["verdict"] != "pass"
    }
    assert found == {"memory_covenant"}


def test_every_fault_that_was_found_has_a_check_that_passes() -> None:
    """The list goes along to the package: what replaces a part of the prototype passes the same checks."""
    folder = Path(report.__file__).parent
    here = {name for name in globals() if name.startswith("test_")}
    for fault in json.loads((folder / "regressions.json").read_text()):
        assert fault["checks"], fault["fault"]
        for check in fault["checks"]:
            where, _, name = check.partition(":")
            if where == "tests":
                assert name in here, check
            else:
                assert {c["verdict"] for c in report.named({"checks": [check]})} == {"pass"}, check
