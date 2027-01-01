# /// script
# requires-python = "==3.13.*"
# dependencies = ["httpx2==2.18.4", "httpcore2==2.18.4"]
# ///
"""Can the address guard go under httpx2 2.18.4? See _httpx_seams.py for the questions."""

import httpcore2
import httpx2

from spikes.libraries._httpx_seams import run
from spikes.libraries._report import Report

run(httpx2, httpcore2, Report("transport_httpx2", "httpx2", "httpcore2"))
