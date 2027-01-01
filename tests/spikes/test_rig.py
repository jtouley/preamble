"""The experiments' own rules: a judge that can fail, a network that stays shut, and tables that match the results."""

import io
import json
import socket
import zipfile
import zlib
from pathlib import Path

import pytest

from spikes import extraction, report
from spikes.census import count
from spikes.common import fixtures, offline
from spikes.common.candidate import UNSUPPORTED
from spikes.common.probes import KILLED, PROBES, Probe, Run, verdict
from spikes.common.publisher import HEALTH, Seen

ROOT = Path(__file__).parents[2]
BY_NAME = {probe.name: probe for probe in PROBES}


@pytest.fixture
def seen(tmp_path: Path) -> Run:
    """A run that left nothing, asked for nothing and said it went well."""
    for name in ("out", "state"):
        (tmp_path / name).mkdir()
    return Run(0, [], [], tmp_path / "out", tmp_path / "state", "")


# For these, asking for nothing and leaving nothing is a right answer.
SILENCE = {"robots_down", "untrusted_tls", "key_on_redirect"}


@pytest.mark.smoke
@pytest.mark.parametrize("probe", [p for p in PROBES if p.name not in SILENCE], ids=lambda p: p.name)
def test_doing_nothing_and_claiming_success_passes_no_question(probe: Probe, seen: Run) -> None:
    assert verdict(probe, seen)[0] == "fail"


def test_altered_bytes_are_not_the_publishers(seen: Run) -> None:
    body = fixtures.company_facts(fixtures.CIK)
    saved = seen.out / "facts.json"
    saved.write_bytes(json.dumps(json.loads(body)).encode())
    assert verdict(BY_NAME["json_bytes"], seen)[0] == "fail"
    saved.write_bytes(body)
    assert verdict(BY_NAME["json_bytes"], seen)[0] == "pass"


def test_a_failed_worker_cannot_pass_a_pace_question(seen: Run) -> None:
    seen.log = [Seen(at, HEALTH, "/files/a.csv", {}) for at in (0.0, 0.5, 1.0)]
    assert verdict(BY_NAME["pace_across"], seen)[0] == "pass"
    seen.code = 1
    assert verdict(BY_NAME["pace_across"], seen)[0] == "fail"


def test_a_tool_that_hangs_has_not_reported_the_failure(seen: Run) -> None:
    seen.code = KILLED
    assert verdict(BY_NAME["truncated"], seen)[0] == "fail"
    assert verdict(BY_NAME["private_address"], seen)[0] == "fail"


def test_an_operation_the_tool_lacks_is_its_own_answer(seen: Run) -> None:
    seen.code, seen.text = UNSUPPORTED, "unsupported: no pagination\n"
    assert verdict(BY_NAME["pages"], seen) == ("unsupported", "no pagination")


@pytest.mark.smoke
def test_an_experiment_cannot_reach_a_real_host(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for name in ("getaddrinfo", "gethostbyname"):
        monkeypatch.setattr(socket, name, getattr(socket, name))
    for name in ("connect", "connect_ex"):
        monkeypatch.setattr(socket.socket, name, getattr(socket.socket, name))
    monkeypatch.setenv("SPIKE_CONNECTS", str(tmp_path / "connects"))
    monkeypatch.setenv("SPIKE_TLS_PORT", "1")
    offline.install()
    with pytest.raises(socket.gaierror):
        socket.getaddrinfo("example.org", 443)
    with socket.socket() as sock, pytest.raises(ConnectionRefusedError):
        sock.connect(("192.0.2.1", 443))
    assert "192.0.2.1" in (tmp_path / "connects").read_text()


def test_the_lying_archive_unpacks_to_more_than_it_says() -> None:
    data = fixtures.export_zip("lying")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        member = archive.getinfo("messages.json")
    start = member.header_offset + 30 + len(member.filename)
    unpacked = zlib.decompress(data[start : start + member.compress_size], wbits=-15)
    assert (member.file_size, len(unpacked)) == (2, 8 * 1024 * 1024)


def test_every_experiment_has_locked_dependencies() -> None:
    scripts = [p for p in (ROOT / "spikes").rglob("*.py") if p.read_text().startswith("# /// script")]
    assert scripts
    assert not [p.name for p in scripts if not p.with_name(p.name + ".lock").is_file()]


def test_the_documents_show_what_was_measured() -> None:
    made = report.tables()
    for path in sorted(report.DOCS.rglob("*.md")):
        text = path.read_text()
        assert report.filled(text, made) == text, f"{path.name} is out of date: python3 -m spikes.report"


def test_what_a_file_brings_along_is_followed_to_the_end(tmp_path: Path) -> None:
    files = {
        "__init__.py": "",
        "a.py": "from __future__ import annotations\nfrom .b import x\n\ndef later():\n    from . import unused\n",
        "b.py": "import pkg.c\nfrom typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from pkg import unused\nx = 1\n",
        "c.py": "from pkg import a\n",
        "unused.py": "",
    }
    (tmp_path / "pkg").mkdir()
    for name, text in files.items():
        (tmp_path / "pkg" / name).write_text(text)
    assert extraction.Package(tmp_path, "pkg").brings("pkg.a") == {"pkg", "pkg.b", "pkg.c"}


def test_every_line_of_a_file_belongs_to_one_part_of_it(tmp_path: Path) -> None:
    (tmp_path / "workflows").mkdir()
    texts = {
        "a.py": f"import os\n\n@os.x\ndef f():\n    pass\nclass Long:\n    def g(self):\n{'        pass\n' * 400}",
        "workflows/b.yml": "on: push\njobs:\n  one:\n    steps: []\n  two:  # said\n    steps: []\n",
        "c.sql": "-- why\ncreate table a.b (\n  x int);\n",
    }
    for name, text in texts.items():
        (tmp_path / name).write_text(text)
    sizes = {name: count.units(tmp_path / name) for name in texts}
    assert sizes == {
        "a.py": {"f": 3, "Long.g": 401, "(rest)": 3},
        "workflows/b.yml": {"one": 2, "two": 2, "(rest)": 2},
        "c.sql": {"a.b": 2, "(rest)": 1},
    }


def test_a_verdict_that_is_missing_or_given_twice_is_found() -> None:
    listed = {"a.py": {"f": 1, "g": 1, "(rest)": 0}, "b.py": {"(rest)": 9}}
    split = {"verdict": "split", "why": "both", "moves": {"runs": ["f"]}, "stays": ["g", "(rest)"]}
    assert count.faults(listed, {"a.py": split}) == ["b.py: no verdict"]
    twice = split | {"stays": ["f"]}
    assert len(count.faults(listed, {"a.py": twice, "b.py": {"verdict": "stays", "why": "its own"}})) == 3
    total = count.tally(listed, {"a.py": split, "b.py": {"verdict": "moves", "part": "state", "why": "all"}})
    assert total["lines"] == {"moves": 10, "stays": 1}


def test_every_need_has_a_word_of_the_spec() -> None:
    census = ROOT / "spikes" / "census"
    groups = json.loads((census / "words.json").read_text()).values()
    needs = json.loads((census / "needs.json").read_text()).values()
    assert {word for project in needs for word in project} - {"outside"} <= {
        word for group in groups for word in group
    }
