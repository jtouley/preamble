"""The one payload, the receipt fields, and a one-byte change."""

import hashlib
import tempfile
from pathlib import Path

from spikes.common import fixtures

BODY = fixtures.rates_csv()
DIGEST = hashlib.sha256(BODY).hexdigest()
CUSTOM = {"preamble:etag": "abc", "preamble:fetched_at": "2027-01-01T00:00:00Z"}
SOURCE = {"title": "Example rates", "path": "https://health.example/files/rates.csv"}


def fresh() -> Path:
    folder = Path(tempfile.mkdtemp())
    (folder / "rates.csv").write_bytes(BODY)
    return folder


def alter(path: Path) -> None:
    data = bytearray(path.read_bytes())
    data[100] ^= 1
    path.write_bytes(bytes(data))
