# /// script
# requires-python = "==3.13.*"
# dependencies = ["fsspec==2026.9.0", "obstore==0.12.1"]
# ///
"""Publishing one object: all or nothing, only if absent, on disk, and in how much memory."""

import shutil

from spikes.libraries._report import Report
from spikes.libraries._storage_checks import measure
from spikes.libraries._stores import EVERY

S3 = {
    "fsspec local": "s3fs (the S3 side of fsspec): pipe_file(mode='create') and open('xb') send "
    "IfNoneMatch='*'; its docstring says that is only known to work on AWS S3; it also sends IfMatch",
    "obstore LocalStore": "put(mode='create') is a precondition; mode={'e_tag':...} updates only a "
    "matching version; S3Store settings conditional_put and copy_if_not_exists",
}


def main() -> None:
    report, scratch = Report("storage", "fsspec", "obstore"), []
    try:
        for name in EVERY:
            measure(report, name, scratch)
    finally:
        for folder in scratch:
            shutil.rmtree(folder, ignore_errors=True)
    for name, said in S3.items():
        report.add(name, "s3_conditional_writes", None, "read from the source, not measured "
                   f"(s3fs 2026.9.0, obstore 0.12.1): {said}")  # fmt: skip
    report.save()


if __name__ == "__main__":
    main()
