"""The config asks for "evil", which is installed and which the host does not allow."""

from importlib.metadata import entry_points

from spikes.libraries._plugin_common import (
    ALLOWED,
    GROUP,
    NamedExtensionManager,
    attempt,
    imported,
    manager,
)  # fmt: skip


def dict_allow() -> tuple[bool, str]:
    registry = {"csv": "plug_good:Source"}
    _, error = attempt(lambda: registry["evil"])
    return bool(error) and not imported(), f"{error}; the table is the allowlist"


def eps_allow() -> tuple[bool, str]:
    entry_points(group=GROUP)["evil"].load()
    return False, f"loaded on request, imported {imported()}; an allowlist is your own set"


def pluggy_allow() -> tuple[bool, str]:
    pm = manager()
    pm.load_setuptools_entrypoints(GROUP, name="evil")
    return False, f"loaded {imported()}; it has set_blocked (a denylist), no allowlist"


def stevedore_allow() -> tuple[bool, str]:
    loaded = NamedExtensionManager(GROUP, names=ALLOWED).names()
    return "evil" not in loaded, f"NamedExtensionManager(names={ALLOWED}) loaded ids {loaded}"


def stevedore_source() -> tuple[bool, str]:
    NamedExtensionManager(GROUP, names=ALLOWED)
    return "plug_evil" not in imported(), (
        f"asking for the allowed 'csv' imported {imported()}: names= filters ids, not packages"
    )
