# /// script
# requires-python = "==3.13.*"
# dependencies = ["httpx==0.28.1", "httpcore==1.0.9"]
# ///
"""Can the address guard go under httpx 0.28.1? See _httpx_seams.py for the questions."""

import httpcore
import httpx

from spikes.libraries._httpx_seams import run
from spikes.libraries._report import Report

run(httpx, httpcore, Report("transport_httpx028", "httpx", "httpcore"))
