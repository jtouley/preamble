"""Helpers. Each probe runs in a forked child, so one probe's imports are not seen by the next."""

import multiprocessing
import os
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pluggy

# stevedore writes a cache of entry points, and would put it in the home folder
os.environ["XDG_CACHE_HOME"] = tempfile.mkdtemp()
from stevedore import DriverManager, ExtensionManager, NamedExtensionManager  # noqa: E402

__all__ = [
    "ALLOWED", "GROUP", "DriverManager", "ExtensionManager", "NamedExtensionManager", "attempt",
    "imported", "in_child", "listing", "manager", "no_version",
]  # fmt: skip
GROUP = "spike.sources"
ALLOWED = ["csv"]


def imported() -> list[str]:
    log = Path(os.environ["SPIKE_IMPORTS"])
    return sorted(set(log.read_text().split())) if log.exists() else []


def in_child(probe: Callable[[], tuple[bool, str]]) -> tuple[bool, str]:
    Path(os.environ["SPIKE_IMPORTS"]).write_text("")
    context = multiprocessing.get_context("fork")
    queue = context.Queue()
    child = context.Process(target=lambda: queue.put(probe()))
    child.start()
    got = queue.get(timeout=20)
    child.join()
    return got


def listing(call: Callable[[], Any]) -> Callable[[], tuple[bool, str]]:
    def probe() -> tuple[bool, str]:
        names = sorted(set(call()))
        return not imported(), f"listed {names}; imported {imported() or 'nothing'}"

    return probe


def attempt(call: Callable[[], Any]) -> tuple[Any, str | None]:
    try:
        return call(), None
    except Exception as exc:  # noqa: BLE001
        return None, type(exc).__name__


def manager() -> pluggy.PluginManager:
    return pluggy.PluginManager("spike")


def no_version(call: Callable[[], Any]) -> Callable[[], tuple[bool, str]]:
    def probe() -> tuple[bool, str]:
        _, error = attempt(call)
        return bool(error), error or "a component saying API_VERSION = 2 loaded into a host of 1"

    return probe
