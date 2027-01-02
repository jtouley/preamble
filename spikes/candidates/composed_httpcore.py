# /// script
# requires-python = "==3.13.*"
# dependencies = ["certifi==2026.11.20", "httpcore==1.0.9", "protego==0.7.0", "pydantic==2.14.4", "pyyaml==6.0.5"]
# ///
"""The way back from a young fork: the same prototype, with httpcore 1.0.9 answering to httpcore2's name."""

import sys

from spikes.common.candidate import run

if __name__ == "__main__":
    import httpcore

    sys.modules["httpcore2"] = httpcore
    from spikes.candidates.composed import handle

    run(handle)
