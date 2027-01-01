# /// script
# requires-python = "==3.13.*"
# dependencies = ["httpcore2==2.18.4", "protego==0.7.0", "pydantic==2.14.4", "pyyaml==6.0.5"]
# ///
"""The prototype fetches one file from the local publisher into <folder>, with its receipt: run by run.py."""

import json
import os
import sys
import tempfile
from pathlib import Path

from spikes.common import offline
from spikes.common.publisher import Publishers, State, make_certificates

CONFIGURATION = """
version: 1
name: handoff_spike
user_agent: spike admin@example.com
policy: {hosts: [shop.example], robots: true}
sources:
  shop-orders:
    url: https://shop.example/exports/orders-{as_of}.csv
    parameters: {as_of: "[0-9]{4}-[0-9]{2}"}
"""


def main(folder: Path, work: Path) -> None:
    from spikes.composed.config import load, plan
    from spikes.composed.engine import Runner

    ca, leaf = make_certificates(work)
    server = Publishers(State(), leaf).start()
    os.environ |= {
        "SPIKE_TLS_PORT": str(server.server_port), "SPIKE_CONNECTS": str(work / "connects"), "SSL_CERT_FILE": str(ca),
    }  # fmt: skip
    offline.install()
    fetch = plan(load(CONFIGURATION), "shop-orders", {"as_of": "2026-01"})
    receipt = Runner(work, folder / "objects").run(fetch, "monthly-1")
    (folder / f"{receipt['receipt_id']}.json").write_text(json.dumps(receipt, indent=1))
    print(receipt["receipt_id"])


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as held:
        main(Path(sys.argv[1]), Path(held))
