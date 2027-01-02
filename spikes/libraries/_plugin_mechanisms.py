"""What each mechanism does when asked. The config asks for "evil"; two distributions claim "csv"."""

from collections.abc import Callable
from importlib.metadata import entry_points

import pluggy

from spikes.libraries._plugin_allow import (
    dict_allow,
    eps_allow,
    pluggy_allow,
    stevedore_allow,
    stevedore_source,
)  # fmt: skip
from spikes.libraries._plugin_common import (
    ALLOWED,
    GROUP,
    DriverManager,
    ExtensionManager,
    NamedExtensionManager,
    attempt,
    imported,
    listing,
    manager,
    no_version,
)  # fmt: skip


# Two distributions register "csv".
def dict_duplicate() -> tuple[bool, str]:
    registry = eval("{'csv': 1, 'csv': 2}")  # noqa: S307 - the literal a merge could produce
    return False, f"kept {registry} silently; only a linter sees a repeated key"


def eps_duplicate() -> tuple[bool, str]:
    first = entry_points(group=GROUP)["csv"].value
    return False, f"lists both, and ['csv'] takes {first} without a word"


def pluggy_duplicate() -> tuple[bool, str]:
    pm = manager()
    count, error = attempt(lambda: pm.load_setuptools_entrypoints(GROUP, name="csv"))
    return bool(error), error or f"loaded {count} of 2, imported {imported()}, the other skipped"


def stevedore_duplicate() -> tuple[bool, str]:
    _, error = attempt(lambda: DriverManager(GROUP, "csv"))
    _, named = attempt(lambda: NamedExtensionManager(GROUP, names=ALLOWED).names())
    return bool(error), f"DriverManager: {error}; both were imported first: {imported()}"


def dict_version() -> tuple[bool, str]:
    return False, "nothing checks it; one comparison of your own"


def pluggy_signature() -> tuple[bool, str]:
    spec, impl = pluggy.HookspecMarker("spike"), pluggy.HookimplMarker("spike")

    class Spec:
        @spec
        def fetch(self, url: str) -> None: ...

    class Newer:
        @impl
        def fetch(self, url: str, receipt: str) -> None: ...

    pm = manager()
    pm.add_hookspecs(Spec)
    _, error = attempt(lambda: pm.register(Newer()))
    return bool(error), f"{error or 'accepted'} for a hook with an argument the host lacks"


MECHANISMS: dict[str, dict[str, Callable[[], tuple[bool, str]]]] = {
    "explicit dict": {
        "listing_does_not_import": listing(lambda: ["csv"]),
        "config_names_only_allowlisted": dict_allow,
        "duplicate_ids_detected": dict_duplicate, "api_version_checked": dict_version,
    },
    "importlib.metadata": {
        "listing_does_not_import": listing(lambda: [e.name for e in entry_points(group=GROUP)]),
        "config_names_only_allowlisted": eps_allow, "duplicate_ids_detected": eps_duplicate,
        "api_version_checked": no_version(lambda: entry_points(group=GROUP)["evil"].load()),
    },
    "pluggy": {
        "listing_does_not_import": listing(
            lambda: (pm := manager(), pm.load_setuptools_entrypoints(GROUP),
                     [n for n, _ in pm.list_name_plugin()])[2]),
        "config_names_only_allowlisted": pluggy_allow, "duplicate_ids_detected": pluggy_duplicate,
        "api_version_checked": no_version(
            lambda: manager().load_setuptools_entrypoints(GROUP, name="evil")),
        "incompatible_hook_signature_refused": pluggy_signature,
    },
    "stevedore": {
        "listing_does_not_import": listing(lambda: ExtensionManager(GROUP).entry_points_names()),
        "listing_with_empty_names_does_not_import": listing(
            lambda: NamedExtensionManager(GROUP, names=[]).entry_points_names()),
        "config_names_only_allowlisted": stevedore_allow,
        "allowlisted_id_runs_only_one_package": stevedore_source,
        "duplicate_ids_detected": stevedore_duplicate,
        "api_version_checked": no_version(lambda: DriverManager(GROUP, "evil")),
    },
}  # fmt: skip
