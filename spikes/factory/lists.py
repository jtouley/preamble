"""One source gives another its parameters: each row of a committed receipt is a partition to read."""

from pathlib import Path
from typing import Any

from .model import Choice, Project, Refused, chosen
from .parts import Page, Storage, shut
from .state import State


def targets(
    project: Project, name: str, receipt_id: str, state: State, objects: Storage
) -> list[dict[str, str]]:
    """Read from a receipt and not from the newest files, so that a list and what it led to stay together."""
    choice = project.sources[name].discovery
    receipt = state.read(f"receipt/{receipt_id}")
    if (
        choice is None
        or receipt is None
        or receipt["source"] != Choice.model_validate(choice).settings["source"]
    ):
        raise Refused(f"{name}: that receipt is not of the source that its list comes from")
    pages = []
    for part in receipt["parts"]:
        path = objects.path(part["object_ref"]) if part["object_ref"] else None
        if path is None:
            raise Refused(f"{name}: a file of the list is gone")
        pages.append(Page(part["url"], Path(path)))
    made: Any = chosen("discovery", choice)[1]
    with shut():
        return list(made.targets(pages))
