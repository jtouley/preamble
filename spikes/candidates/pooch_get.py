# /// script
# requires-python = "==3.13.*"
# dependencies = ["pooch==1.9.0"]
# ///
"""Pooch 1.9: `retrieve`, one file at a time, with the checksum where one is known. Its documented interface only."""

from spikes.common.candidate import Task, Unsupported, each, run


def handle(task: Task) -> None:
    import pooch

    if task.op != "get":
        raise Unsupported("downloads files it is given the address of; it has no pagination")
    download = pooch.HTTPDownloader(headers=task.sent_headers)
    each(
        task.urls,
        lambda url: pooch.retrieve(
            url, task.sha256, fname=task.file_for(url).name, path=task.out, downloader=download
        ),
    )


if __name__ == "__main__":
    run(handle)
