"""State and files in one private Hugging Face dataset, for platforms whose disks are wiped.

A commit names its parent, and the Hub refuses it if anybody committed in between (412). That makes `change` whole: read
at one revision, decide, commit on top of it, and start again after a refusal. A commit takes seconds, so what can wait
(`soon`) is collected, and goes with the next change that can't. Files travel in the same commit as the notes on them.

    state/<key>.json      one document each
    objects/<sha256>      the files
"""

import json
import random
import shutil
import tempfile
import threading
import time
import uuid
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from .state import NAMED, Decide, Doc, Unavailable

TRIES = 12
ANSWER_S = 45  # without a byte. Live, slow answers often came just after 30
# Every file goes to the Hub's store for large ones, however small it is: only what is there can be deleted for good.
ATTRIBUTES = b"objects/** filter=lfs diff=lfs merge=lfs -text\n"


class NotPrivate(Exception):
    pass


def client() -> Any:
    """Hugging Face's client, with an end to its patience. By itself it waits for the answer to a commit without one, and
    live one worker waited for over two minutes. Afterwards nobody knows whether the commit went through. The next look
    shows it, and each `decide` knows its own work again."""
    import httpx2
    from huggingface_hub import HfApi, set_client_factory

    set_client_factory(
        lambda: httpx2.Client(follow_redirects=True, timeout=httpx2.Timeout(ANSWER_S, connect=10))
    )
    return HfApi()


class Hub:
    place = "store"
    turns_s = 30.0  # with a change of some seconds, a turn for each request would stand still

    def __init__(self, dataset: str, folder: Path, *, every_s: float = 60, api: Any = None) -> None:
        self.api, self.dataset, self.folder, self.every_s = api or client(), dataset, folder, every_s
        self.head, self.docs = "", {}  # type: ignore[var-annotated]
        self.waiting: list[tuple[list[str], Decide]] = []
        self.files: dict[str, Path] = {}
        self.flushed = time.monotonic()
        self.lock = threading.RLock()
        self.commits, self.refused, self.why = 0, 0, ""
        self._look()
        self._ruled()

    def _ruled(self) -> None:
        """Adds our line to the dataset's .gitattributes, where it isn't there yet."""
        from huggingface_hub import CommitOperationAdd

        for _ in range(TRIES):
            held = self._fetch(".gitattributes").read_bytes() if ".gitattributes" in self._names() else b""
            if ATTRIBUTES in held or self._committed(
                [CommitOperationAdd(".gitattributes", held + b"\n" + ATTRIBUTES)]
            ):
                return
            self._look()
        raise Unavailable("Hub: the dataset could not be prepared")

    # --- reading ---

    def _call(self, work: Callable[[], Any]) -> Any:
        """The Hub's answer, asked again for a while when it's busy. Its own words can hold a signed address."""
        for attempt in range(4):
            try:
                return work()
            except Exception as exc:
                status = getattr(getattr(exc, "response", None), "status_code", None)
                if status not in (None, 408, 429, 500, 502, 503, 504) or attempt == 3:
                    raise Unavailable(f"Hub: {type(exc).__name__} {status or ''}".strip()) from None
                time.sleep(2**attempt)
        raise AssertionError

    def _look(self) -> None:
        info = self._call(lambda: self.api.repo_info(self.dataset, repo_type="dataset"))
        if info.private is not True:
            raise NotPrivate("the dataset isn't private, so nothing was sent or read")
        if info.sha != self.head:
            self.head, self.docs = info.sha, {}
            self.there = None

    def _names(self) -> set[str]:
        if self.there is None:
            self.there = set(
                self._call(
                    lambda: self.api.list_repo_files(self.dataset, repo_type="dataset", revision=self.head)
                )
            )
        return self.there

    def _held(self, key: str) -> Doc | None:
        if key not in self.docs:
            name = f"state/{key}.json"
            self.docs[key] = json.loads(self._fetch(name).read_bytes()) if name in self._names() else None
        return self.docs[key]  # type: ignore[no-any-return]

    def _fetch(self, name: str) -> Path:
        return Path(
            self._call(
                lambda: self.api.hf_hub_download(
                    self.dataset,
                    name,
                    repo_type="dataset",
                    revision=self.head,
                    cache_dir=self.folder / "cache",
                )
            )
        )

    def read(self, key: str) -> Doc | None:
        with self.lock:
            self._look()
            over = self._over()
            return over[key] if key in over else self._held(key)

    def _over(self) -> dict[str, Doc | None]:
        """What the changes that wait will write, on top of what is there."""
        said: dict[str, Doc | None] = {}
        for keys, decide in self.waiting:
            said |= decide({key: said[key] if key in said else self._held(key) for key in keys})
        return said

    def names(self, prefix: str) -> list[str]:
        with self.lock:
            self._look()
            there = {
                n.removeprefix("state/").removesuffix(".json")
                for n in self._names()
                if n.startswith("state/")
            }
            over = self._over()
            there = (there | {k for k, v in over.items() if v is not None}) - {
                k for k, v in over.items() if v is None
            }
            return sorted(name for name in there if name.startswith(prefix))

    # --- writing ---

    def change(self, keys: list[str], decide: Decide, *, soon: bool = False) -> Mapping[str, Doc | None]:
        with self.lock:
            self.waiting.append((keys, decide))
            if soon and time.monotonic() - self.flushed < self.every_s:
                self._look()
                try:
                    return self._last()
                except BaseException:
                    if not self._objected():
                        raise
            return self._send()

    def _last(self) -> Mapping[str, Doc | None]:
        said: dict[str, Doc | None] = {}
        wrote: Mapping[str, Doc | None] = {}
        for keys, decide in self.waiting:
            wrote = decide({key: said[key] if key in said else self._held(key) for key in keys})
            said |= wrote
        return wrote

    def flush(self) -> None:
        with self.lock:
            if self.waiting:
                self._send()

    def _send(self) -> Mapping[str, Doc | None]:
        """Everything that waits, in one commit, or the first objection of a `decide`."""
        for attempt in range(TRIES):
            self._look()
            try:
                last, over = self._last(), self._over()
            except BaseException:
                if self._objected():
                    continue
                raise
            work = self._work(over)
            if work and not self._committed(work):
                time.sleep(random.uniform(0, min(8, 1.5**attempt)))  # noqa: S311 - only so that two don't meet again
                continue
            self.waiting.clear()
            self.files.clear()
            self.flushed = time.monotonic()
            return last
        raise Unavailable(f"Hub: {TRIES} tries, and the last ended in {self.why}")

    def _work(self, over: Mapping[str, Doc | None]) -> list[Any]:
        """What one commit holds: the documents that changed, and each file with the note that names it."""
        from huggingface_hub import CommitOperationAdd, CommitOperationDelete

        there, told = self._names(), json.dumps(list(over.values()))
        work: list[Any] = [
            CommitOperationAdd(n, str(p)) for n, p in self.files.items() if n not in there and n in told
        ]
        for key, said in over.items():
            name = f"state/{key}.json"
            if said is not None and said != self._held(key):
                work.append(CommitOperationAdd(name, json.dumps(said, indent=1, sort_keys=True).encode()))
            elif said is None and name in there:
                work.append(CommitOperationDelete(name))
        # The client skips a commit that changes nothing, says it went well, and never lets the Hub look at the parent.
        # Two writers of the same content would both think they were first. So each commit holds something of its own.
        own = CommitOperationAdd("last-change.json", json.dumps({"by": uuid.uuid4().hex}).encode())
        return [*work, own] if work else []

    def _objected(self) -> bool:
        """Something that waited can't be written any more. Whether the newest change is still to be tried: it is when
        an older one objects, as the notes of a run that was cancelled do. They go, and the newest speaks for itself."""
        newest = self.waiting.pop()
        try:
            self._last()
        except Exception:  # noqa: BLE001 - whatever it was, the run that wrote it has lost its place
            self.waiting = [newest]
            return True
        return False

    def _committed(self, work: list[Any]) -> bool:
        try:
            self.api.create_commit(
                self.dataset, work, commit_message="preamble", repo_type="dataset", parent_commit=self.head
            )
        except Exception as exc:
            status = getattr(getattr(exc, "response", None), "status_code", None)
            # After an answer that got lost, the next look shows whether it went through: `decide` then agrees.
            if status in (None, 409, 412, 429, 500, 502, 503, 504):
                self.refused += status in (409, 412)
                self.why = f"{type(exc).__name__} {status or ''}".strip()
                return False
            raise Unavailable(f"Hub: {type(exc).__name__} {status}") from None
        self.commits += 1
        return True

    # --- files ---

    def put(self, staged: Path, sha256: str) -> str:
        """Kept on this disk until the note on it is sent, and then the two go together."""
        kept = self.folder / "objects" / sha256
        kept.parent.mkdir(parents=True, exist_ok=True)
        staged.replace(kept)
        with self.lock:
            self.files[f"objects/{sha256}"] = kept
        return f"objects/{sha256}"

    def path(self, ref: str) -> Path | None:
        kept = self.folder / ref
        if not NAMED.fullmatch(ref):
            return None
        if kept.is_file():
            return kept
        with self.lock:
            if ref not in self._names():
                return None
            got = self._fetch(ref)
        kept.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=kept.parent, delete=False) as file, got.open("rb") as source:
            while chunk := source.read(2**20):
                file.write(chunk)
        return Path(file.name).replace(kept)

    def drop(self, refs: set[str]) -> str:
        """Gone from every revision. A commit alone leaves a file in the ones before it, and so does squashing them."""
        for ref in refs:
            (self.folder / ref).unlink(missing_ok=True)
        shutil.rmtree(self.folder / "cache", ignore_errors=True)
        stored = [f for f in self._call(lambda: list(self.api.list_lfs_files(self.dataset, repo_type="dataset"))) if f.filename in refs]  # fmt: skip
        if stored:
            self._call(
                lambda: self.api.permanently_delete_lfs_files(self.dataset, stored, repo_type="dataset")
            )
        self._look()
        if refs & self._names():
            raise Unavailable("Hub: a file that was to be deleted is still there")
        return "deleted"
