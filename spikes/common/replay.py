"""A publisher made of a project's own fixtures: `fixtures/answers.yaml` says what each address answers.

So a project can be tried with no code at all, also not in the rig. An address that isn't there gets a 404 and is noted,
and a test can ask that there were none.
"""

import json
import os
import ssl
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import yaml

from .publisher import make_certificates


@dataclass
class Asked:
    at: float
    method: str
    url: str
    headers: dict[str, str]
    body: bytes
    known: bool


@dataclass
class Replay:
    """Answers by `METHOD url`. An entry with `answers` gives them one after another, and then the last again."""

    folder: Path
    entries: dict[str, dict[str, Any]] = field(default_factory=dict)
    log: list[Asked] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def add(self, fixtures: Path) -> "Replay":
        for entry in yaml.safe_load((fixtures / "answers.yaml").read_text()):
            self.entries[entry["ask"]] = {**entry, "at": fixtures}
        return self

    @property
    def hosts(self) -> tuple[str, ...]:
        return tuple(sorted({key.split("/")[2] for key in self.entries}))

    def answer(self, asked: Asked) -> tuple[int, dict[str, str], bytes]:
        key = f"{asked.method} {asked.url}"
        with self.lock:
            entry = self.entries.get(key)
            asked.known = entry is not None or key.endswith("/robots.txt")
            self.log.append(asked)
            number = self.counts[key] = self.counts.get(key, 0) + 1
        if entry is None:
            return 404, {}, b"there is no fixture for this"
        said = entry["answers"][min(number, len(entry["answers"])) - 1] if "answers" in entry else entry
        headers = {name: str(value) for name, value in said.get("headers", {}).items()}
        if "file" in said:
            return said.get("status", 200), headers, (entry["at"] / said["file"]).read_bytes()
        if "json" in said:
            return (
                said.get("status", 200),
                {"Content-Type": "application/json", **headers},
                json.dumps(said["json"]).encode(),
            )
        return said.get("status", 200), headers, str(said.get("text", "")).encode()

    def start(self, work: Path) -> "Replay":
        """Listens, and tells this process and its children where. Call it before `offline` is imported."""
        ca, leaf = make_certificates(work, self.hosts)
        if given := os.environ.get("SSL_CERT_FILE"):  # so that a live experiment can still reach its store
            ca.write_text(ca.read_text() + Path(given).read_text())
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(leaf)
        server = ThreadingHTTPServer(("127.0.0.1", 0), _handler(self))
        server.daemon_threads = True
        server.handle_error = lambda *_: None  # type: ignore[method-assign] # a client that hangs up is no fault
        server.socket = context.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        os.environ |= {
            "SPIKE_TLS_PORT": str(server.server_port), "SPIKE_CONNECTS": str(work / "connects"),
            "SSL_CERT_FILE": str(ca), "SPIKE_NAMES": ",".join(self.hosts),
        }  # fmt: skip
        return self

    def asked(self, since: int = 0) -> list[Asked]:
        """Without the robots.txt of each host."""
        return [a for a in self.log[since:] if not a.url.endswith("/robots.txt")]


def _handler(replay: Replay) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_: Any) -> None:
            return None

        def do_GET(self) -> None:
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            host = (self.headers.get("Host") or "").partition(":")[0]
            said = {name.lower(): value for name, value in self.headers.items()}
            asked = Asked(time.time(), self.command, f"https://{host}{self.path}", said, body, False)
            status, headers, content = replay.answer(asked)
            try:
                self.send_response(status)
                for name, value in {
                    "Content-Type": "text/plain",
                    "Content-Length": str(len(content)),
                    **headers,
                }.items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(content)
            except OSError:
                self.close_connection = True

        do_POST = do_GET

    return Handler
