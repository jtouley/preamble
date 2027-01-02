# /// script
# requires-python = "==3.13.*"
# dependencies = [
#     "httpcore2==2.18.4", "protego==0.7.0", "pydantic==2.14.4", "pyyaml==6.0.5", "huggingface_hub==2.9.0",
# ]
# ///
"""Hugging Face itself as the store: `PYTHONPATH=. uv run --locked --script spikes/factory/live_hub.py [group …]`.
About 8 minutes for all of it.

It needs HF_TOKEN with the right to write. Each group makes one private dataset with a name of its own, puts made-up data
in it, and deletes that dataset at the end, whatever happened. The publishers are the local ones of the fixtures. Neither the
token nor the dataset's name or owner is printed or saved.
"""

import json
import os
import secrets
import signal
import statistics
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from importlib.metadata import version
from pathlib import Path
from typing import Any

from spikes.common.replay import Replay
from spikes.factory import runners
from spikes.factory.hub import Hub, client

RESULTS = Path(__file__).parents[1] / "results" / "live_hub.json"


def timed(work: Callable[[], Any]) -> float:
    began = time.monotonic()
    work()
    return time.monotonic() - began


def spread(times: list[float]) -> dict[str, float]:
    return {"n": len(times), "min": round(min(times), 2), "median": round(statistics.median(times), 2), "max": round(max(times), 2)}  # fmt: skip


def measured(api: Any, name: str, work: Path) -> tuple[dict[str, Any], list[dict[str, str]]]:
    from huggingface_hub import CommitOperationAdd, CommitOperationDelete

    numbers: dict[str, Any] = {}
    place = runners.Place("hub", "", work, None)  # type: ignore[arg-type]

    def commit(files: dict[str, bytes], **more: Any) -> Any:
        return api.create_commit(name, [CommitOperationAdd(n, b) for n, b in files.items()],
                                 commit_message="spike", repo_type="dataset", **more)  # fmt: skip

    def head() -> str:
        return str(api.repo_info(name, repo_type="dataset").sha)

    def read(path: str, revision: str) -> bytes:
        with tempfile.TemporaryDirectory() as held:
            return Path(
                api.hf_hub_download(name, path, repo_type="dataset", revision=revision, cache_dir=held)
            ).read_bytes()

    numbers["commit_one_note_s"] = spread(
        [timed(lambda n=n: commit({f"raw/{n}.json": b"%d" % n})) for n in range(10)]
    )
    numbers["commit_50_notes_s"] = round(
        timed(lambda: commit({f"raw/many/{n}.json": b"%d" % n for n in range(50)})), 2
    )
    numbers["commit_5_MB_file_s"] = round(
        timed(lambda: commit({"raw/five.bin": secrets.token_bytes(5 * 10**6)})), 2
    )
    numbers["commit_50_MB_file_s"] = round(
        timed(lambda: commit({"raw/fifty.bin": secrets.token_bytes(5 * 10**7)})), 2
    )
    numbers["look_at_head_s"] = spread([timed(head) for _ in range(5)])
    numbers["read_one_note_s"] = spread([timed(lambda n=n: read(f"raw/{n}.json", "main")) for n in range(5)])

    seen = []
    for n in range(5):
        commit({"raw/fresh.json": b"%d" % n})
        seen.append(read("raw/fresh.json", head()) == b"%d" % n)
    place.check(
        "seen_at_once",
        "Does a reader see a commit as soon as it's done?",
        all(seen),
        f"{sum(seen)} of 5 at the first look",
    )

    old = head()
    with ThreadPoolExecutor(2) as pool:
        both = list(pool.map(lambda n: _status(lambda: commit({"raw/one.json": b"%d" % n})), (1, 2)))
    place.check("blind_commits", "Two write the same note at once, and name no parent. Is one of them told?",
                "412" in both, f"answers {both}: both are accepted and one note is lost, so Preamble always names a parent"
                if both == ["ok", "ok"] else f"answers {both}")  # fmt: skip
    place.check("stale_parent", "Is a commit on top of an old revision refused?",
                _status(lambda: commit({"raw/one.json": b"3"}, parent_commit=old)) == "412", "412")  # fmt: skip

    hubs = [Hub(name, work / f"hub{n}", api=api) for n in range(4)]

    def count(hub: Hub) -> list[float]:
        return [timed(lambda: hub.change(["raw-count"], lambda held: {"raw-count": {"n": (held["raw-count"] or {"n": 0})["n"] + 1}})) for _ in range(4)]  # fmt: skip

    began = time.monotonic()
    with ThreadPoolExecutor(4) as pool:
        waited = [one for some in pool.map(count, hubs) for one in some]
    took = time.monotonic() - began
    final = (Hub(name, work / "reader", api=api).read("raw-count") or {})["n"]
    numbers["four_writers"] = {"changes": 16, "total_s": round(took, 1), "each_s": spread(waited), "refused_412": sum(h.refused for h in hubs)}  # fmt: skip
    place.check("four_writers", "Four machines add 1 to one number, four times each. Is it 16?", final == 16,
                f"{final}, in {took:.0f} s, after {sum(h.refused for h in hubs)} refusals")  # fmt: skip

    # Two files of a few words: one where the Hub decides how it's kept, and one where Preamble's rule does.
    place.check("files_ruled", "Is even a small file kept in the store for large ones, where it can be deleted for good?",
                _kept_apart(api, name, hubs[0], work), "yes, by one line in .gitattributes")  # fmt: skip
    (ref,) = [f for f in hubs[0].files_put]
    with_it = head()
    api.create_commit(name, [CommitOperationDelete(ref)], commit_message="spike", repo_type="dataset")
    place.check("deleted_by_commit", "Is a file that a commit deletes gone from the dataset?", _status(lambda: read(ref, with_it)) != "ok",
                "no: whoever knows the older revision can still download it, so Preamble doesn't stop there")  # fmt: skip
    numbers["squash_s"] = round(timed(lambda: api.super_squash_history(name, repo_type="dataset")), 2)
    place.check("deleted_by_squash", "And after the history is squashed?", _status(lambda: read(ref, with_it)) != "ok",
                "no: the older revision still answers, and the stored copy is still listed")  # fmt: skip
    numbers["purge_s"] = round(timed(lambda: hubs[0].drop({ref})), 2)
    later = _status(lambda: read(ref, with_it))
    left = [f for f in api.list_lfs_files(name, repo_type="dataset") if f.filename == ref]
    place.check("deleted_by_expiry", "And after Preamble's own deletion, which also deletes the stored copy?",
                not left and later != "ok", f"the older revision answers {later}, and {len(left)} stored copies are listed")  # fmt: skip
    after = hubs[1].change(
        ["raw-count"], lambda held: {"raw-count": {"n": (held["raw-count"] or {"n": 0})["n"] + 1}}
    )
    place.check(
        "state_after_expiry",
        "Is the state whole after that?",
        (after["raw-count"] or {})["n"] == 17,
        str(after["raw-count"]),
    )
    return numbers, place.checks


def _kept_apart(api: Any, name: str, hub: Hub, work: Path) -> bool:
    import hashlib

    words = b"a few words that will have to go"
    (work / "words").write_bytes(words)
    hub.files_put = [hub.put(work / "words", hashlib.sha256(words).hexdigest())]  # type: ignore[attr-defined]
    hub.change([], lambda _: {"raw-words": {"object_ref": hub.files_put[0]}})  # type: ignore[attr-defined]
    return hub.files_put[0] in [f.filename for f in api.list_lfs_files(name, repo_type="dataset")]  # type: ignore[attr-defined]


def _status(work: Callable[[], Any]) -> str:
    try:
        work()
    except Exception as exc:  # noqa: BLE001 - the status is the answer
        return str(getattr(getattr(exc, "response", None), "status_code", None) or type(exc).__name__)
    return "ok"


def _place(name: str, work: Path) -> runners.Place:
    return runners.Place(
        "hub", f"hub:{name}", work, Replay(work).add(runners.PROJECT / "fixtures").start(work), lease=60
    )


def jobs(name: str, work: Path) -> runners.Place:
    place = _place(name, work)
    runners.started_twice(place)
    runners.killed(place, kept_at_least=0)
    before = len(place.replay.log)
    place.do("run", "long", "--every", "0", run="each-page", die="noted:2")
    first = len(place.urls(before))
    time.sleep(place.lease)
    code, _ = place.do("run", "long", run="each-page")
    place.check("killed_each_page", "The same, when each page is its own checkpoint?",
                code == 0 and len(place.urls(before)) - first == 3, f"{len(place.urls(before)) - first} requests for the rest")  # fmt: skip
    runners.hung(place)
    return place


def shares(name: str, work: Path) -> runners.Place:
    place = _place(name, work)
    runners.cancelled(place)
    runners.shared_pace(place)
    runners.upgraded(place, runners.edits(Hub(name, work / "editor", every_s=0)))
    runners.anywhere(place)
    runners.unreachable(place, f"hub:{name}-none")
    return place


def money(name: str, work: Path) -> runners.Place:
    place = _place(name, work)
    runners.paid(place)
    return place


GROUPS = {"jobs": jobs, "shares": shares, "money": money}


def one(group: str) -> dict[str, Any]:
    """One group of experiments in a dataset of its own, which is deleted whatever happens."""
    api = client()
    name = f"{api.whoami()['name']}/preamble-spike-{secrets.token_hex(6)}"
    with tempfile.TemporaryDirectory() as held:
        try:
            try:  # the name is random, and not exist_ok: it must be ours
                api.create_repo(name, repo_type="dataset", private=True)
            except Exception as exc:
                if getattr(exc, "response", None) is not None:
                    raise
            # Without an answer it may be there all the same, and then it has to be deleted too.
            assert api.repo_info(name, repo_type="dataset").private is True
            if group == "numbers":
                numbers, checks = measured(api, name, Path(held))
            else:
                numbers, checks = {}, GROUPS[group](name, Path(held)).checks
        finally:
            api.delete_repo(name, repo_type="dataset", missing_ok=True)
            gone = not api.repo_exists(name, repo_type="dataset")
            print(f"{group}: the dataset is deleted: {gone}", flush=True)
    return {
        "group": group,
        "measured_on": time.strftime("%Y-%m-%d"),
        "numbers": numbers,
        "checks": checks,
        "deleted": gone,
    }


def main(wanted: list[str]) -> int:
    if not os.environ.get("HF_TOKEN"):
        print("blocked: HF_TOKEN is not set")
        return 2
    os.environ |= {"HF_HUB_DISABLE_PROGRESS_BARS": "1", "HF_HUB_DISABLE_TELEMETRY": "1",
                   "RIVERS_CONTACT": "rivers admin@example.com", "RIVERS_KEY": "Bearer made-up-key-0000"}  # fmt: skip
    if wanted[:1] == ["one"]:
        Path(wanted[2]).write_text(json.dumps(one(wanted[1])))
        return 0
    held_before = json.loads(RESULTS.read_text())["groups"] if RESULTS.exists() else {}
    wanted = wanted or [*GROUPS, "numbers"]
    with tempfile.TemporaryDirectory() as held:

        def start(group: str) -> dict[str, Any] | None:
            out = Path(held) / group
            subprocess.run([sys.executable, __file__, "one", group, str(out)], check=False)  # noqa: S603
            return json.loads(out.read_text()) if out.exists() else None

        # The groups side by side. What is timed comes after them, with the line to itself.
        with ThreadPoolExecutor(len(GROUPS)) as pool:
            found = list(pool.map(start, [g for g in wanted if g in GROUPS]))
        found += [start("numbers")] if "numbers" in wanted else []
    groups = held_before | {said["group"]: said for said in found if said}
    RESULTS.write_text(
        json.dumps({"packages": {"huggingface_hub": version("huggingface_hub")}, "groups": groups}, indent=1)
        + "\n"
    )
    return 0 if all(found) else 1


signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))  # so that a stop deletes the dataset too

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
