"""A kind of source that Preamble has no words for: the publisher is asked to make a file, and hands it out when it's done.

The first request is a POST. Each answer then names where to look, until one names the file. Only the file is kept.
"""

from typing import Any

from spikes.factory.parts import Ask, Page, Strict, at, part


@part("pages", "export_job", version=1, gives=("one_file", "after_post"))
class ExportJob(Strict):
    status_at: str  # where the answer says where to look again
    file_at: str  # where it says where the file is, once there is one
    every_s: float = 5

    def after(self, page: Page, first: Ask, place: Any) -> tuple[Ask, Any] | None:
        if place == "file":
            return None
        said = page.json()
        if file := at(said, self.file_at):
            return Ask(file), "file"
        return Ask(at(said, self.status_at) or page.url, wait_s=self.every_s, keep=False), "waiting"
