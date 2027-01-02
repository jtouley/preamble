# /// script
# requires-python = "==3.13.*"
# dependencies = []
# ///
"""zipfile as it comes, and with about 25 lines of bounds, on a good, a hostile and a lying ZIP."""

import json
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

from spikes.common import fixtures
from spikes.libraries import _bounded
from spikes.libraries._report import Report

MIB = 1024 * 1024
KINDS = ("good", "traversal", "bomb", "lying", "lying_crc_matches")


def build(kind: str) -> bytes:
    if kind != "lying_crc_matches":
        return fixtures.export_zip(kind)
    # the same lie, with the checksum of the two bytes the directory admits to
    return fixtures.export_zip("lying").replace(
        zlib.crc32(b"[]").to_bytes(4, "little"), zlib.crc32(bytes(2)).to_bytes(4, "little"))  # fmt: skip


def child(method: str, source: str, dest: str) -> None:
    Path("/proc/self/clear_refs").write_text("5")
    before, got, error = peak_mib(), 0, None
    try:
        if method == "extractall":
            with zipfile.ZipFile(source) as archive:
                archive.extractall(dest)  # noqa: S202 - what it does is the question
            got = sum(p.stat().st_size for p in Path(dest).rglob("*") if p.is_file())
        elif method == "read() each member":
            with zipfile.ZipFile(source) as archive:
                held = [archive.read(entry) for entry in archive.infolist()]
            got = sum(map(len, held))
        else:
            for _, chunk in _bounded.members(source):
                got += len(chunk)
    except Exception as exc:  # noqa: BLE001
        error = f"{type(exc).__name__}: {exc}"
    print(json.dumps({"got": got, "error": error, "grew": round(peak_mib() - before, 1)}))


def peak_mib() -> float:
    return int(Path("/proc/self/status").read_text().split("VmHWM:")[1].split()[0]) / 1024


def tried(method: str, kind: str) -> tuple[dict, list[str]]:
    """What a fresh process said of one archive, and the files it left outside its folder."""
    with tempfile.TemporaryDirectory() as folder:
        source, dest = Path(folder) / "in.zip", Path(folder) / "a" / "b"
        source.write_bytes(build(kind))
        dest.mkdir(parents=True)
        argv = [sys.executable, __file__, "child", method, str(source), str(dest)]
        done = subprocess.run(argv, capture_output=True, text=True, check=True)  # noqa: S603 - this script
        files = [p for p in Path(folder).rglob("*") if p.is_file() and p != source]
        return json.loads(done.stdout), [p.name for p in files if dest not in p.parents]


def handled(kind: str, got: int, error: str | None, outside: list[str]) -> bool:
    if kind == "good":
        return not error and got > 0
    if kind == "traversal":
        return not outside and bool(error)
    return bool(error) and (kind != "bomb" or got <= _bounded.TOTAL)


def main() -> None:
    report = Report("archives")
    for method in ("extractall", "read() each member", "bounded reader"):
        library = f"zipfile {method}" if method != "bounded reader" else method
        for kind in KINDS:
            said, outside = tried(method, kind)
            got, error = said["got"], said["error"]
            what = error[:90] if error else f"no error, {got:,} bytes out"
            if kind == "traversal" and method == "extractall":
                what += f"; name rewritten, {len(outside)} files outside the folder"
            report.add(library, kind, handled(kind, got, error, outside), what)
            report.add(library, f"{kind}_peak_MiB", None, "peak RSS growth while reading", said["grew"])
    lines = [x for x in Path(_bounded.__file__).read_text().splitlines() if x.strip()]
    report.add("bounded reader", "lines", None, "non-blank lines of _bounded.py", len(lines))
    report.save()


if __name__ == "__main__":
    child(*sys.argv[2:]) if sys.argv[1:2] == ["child"] else main()
