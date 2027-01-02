"""The same questions of a BagIt bag and of the short pydantic receipt."""

import inspect
import shutil

import bagit

from spikes.libraries import _receipt
from spikes.libraries._payload import BODY, CUSTOM, DIGEST, SOURCE, alter, fresh
from spikes.libraries._report import Report


def bagit_checks(report: Report) -> None:
    folder = fresh()
    info = {"External-Identifier": SOURCE["path"], "License": "CC0-1.0", **CUSTOM}
    bagit.make_bag(str(folder), info, checksums=["sha256"])
    bag = bagit.Bag(str(folder))
    manifest = (folder / "manifest-sha256.txt").read_text().split()
    held = manifest == [DIGEST, "data/rates.csv"]
    lost = sorted(k for k, v in info.items() if bag.info.get(k) != v)
    report.add("bagit", "bag_info_labels_round_trip", not lost,
               f"lost: {lost}; read back as {bag.info.get('preamble')!r} under 'preamble'"
               if lost else "all kept")  # fmt: skip
    report.add("bagit", "carries_the_receipt", False, "path and hash per file; size only as a total "
               f"(Payload-Oxum {bag.info['Payload-Oxum']}); sources, licenses and custom properties "
               f"only for the whole bag (manifest as expected: {held})")  # fmt: skip
    moved = not (folder / "rates.csv").exists() and (folder / "data/rates.csv").read_bytes() == BODY
    report.add("bagit", "payload_unchanged", False,
               f"same bytes, but make_bag moved the file into data/ (moved: {moved})")  # fmt: skip
    (folder / "data/extra.csv").write_text("x\n")
    report.add("bagit", "notices_an_unlisted_file", not bag.is_valid(), "a second file in data/")
    (folder / "data/extra.csv").unlink()
    good = bagit.Bag(str(folder)).is_valid()
    alter(folder / "data/rates.csv")
    report.add("bagit", "altered_byte_caught", good and not bagit.Bag(str(folder)).is_valid(),
               "Bag.is_valid(); hashes only")  # fmt: skip
    report.add("bagit", "checks_without_reading_a_table", True, "it never parses a payload")


def pydantic_checks(report: Report) -> None:
    folder = fresh()
    out = _receipt.write(folder / "rates.csv", [_receipt.Source(**SOURCE)], ["CC0-1.0"], CUSTOM)
    good = _receipt.verify(out)
    report.add("pydantic receipt", "payload_unchanged", (folder / "rates.csv").read_bytes() == BODY,
               "written beside the file")  # fmt: skip
    alter(folder / "rates.csv")
    report.add("pydantic receipt", "altered_byte_caught", good and not _receipt.verify(out), "verify()")
    report.add("pydantic receipt", "checks_without_reading_a_table", True, "it never parses a payload")
    report.add("pydantic receipt", "carries_the_receipt", True, "the model is the receipt")
    report.add("pydantic receipt", "notices_an_unlisted_file", False, "it looks at its own file only")
    lines = [x for x in inspect.getsource(_receipt).splitlines() if x.strip()]
    report.add("pydantic receipt", "lines", None, "non-blank lines of _receipt.py", len(lines))
    shutil.rmtree(folder)
