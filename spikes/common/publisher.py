"""The simulated publishers: one local server that answers for every `.example` host, over TLS and plain HTTP.

It keeps a log of what was asked, when, with which headers, and how many bytes went out. The probes are judged from
that log and from the files a candidate leaves, never from what the candidate says about itself.
"""

import json
import ssl
import subprocess
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from . import fixtures

FACTS, HEALTH, SHOP, PAID = "facts.example", "health.example", "shop.example", "paid.example"
RULES_DOWN, BUSY = "rules-down.example", "busy.example"
EVIL, INTERNAL = "evil.example", "internal.example"
HOSTS = (FACTS, HEALTH, SHOP, PAID, RULES_DOWN, BUSY, EVIL, INTERNAL)
KEY = "not-a-real-key-for-spikes"  # the only credential in the rig
ROBOTS = "User-agent: *\nDisallow: /private\nAllow: /private/open\n"


@dataclass
class Seen:
    at: float
    host: str
    path: str
    headers: dict[str, str]
    status: int = 0
    sent: int = 0


@dataclass
class State:
    """What the publishers remember between requests. A probe starts with a new one."""

    log: list[Seen] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)
    healed: bool = False  # the broken page of /odata/Heals works from now on
    rules_moved: bool = False  # the paid host answers for its robots.txt with a redirect to the shop's
    lock: threading.Lock = field(default_factory=threading.Lock)

    def count(self, key: str) -> int:
        with self.lock:
            self.counts[key] = self.counts.get(key, 0) + 1
            return self.counts[key]


def make_certificates(folder: Path, hosts: tuple[str, ...] = ()) -> tuple[Path, Path]:
    """A throwaway authority and one certificate for every host. Keys never leave the temporary folder."""
    config = folder / "openssl.cnf"
    names = ",".join(f"DNS:{host}" for host in (*HOSTS, *hosts, "localhost"))
    config.write_text(
        "[req]\ndistinguished_name=dn\n[dn]\n"
        "[ca]\nbasicConstraints=critical,CA:TRUE\nkeyUsage=critical,keyCertSign,cRLSign\n"
        "subjectKeyIdentifier=hash\n"
        "[leaf]\nbasicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\n"
        "extendedKeyUsage=serverAuth\nsubjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid\n"
        f"subjectAltName={names},IP:127.0.0.1\n"
    )
    ca, key, leaf = folder / "ca.pem", folder / "ca.key", folder / "leaf.pem"

    def openssl(*args: str) -> None:
        subprocess.run(["openssl", *args], check=True, capture_output=True, cwd=folder)  # noqa: S603, S607

    new_key = ("-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes")
    openssl("req", "-x509", *new_key, "-keyout", str(key), "-out", str(ca), "-days", "2",
            "-subj", "/CN=spike authority", "-config", str(config), "-extensions", "ca")  # fmt: skip
    openssl("req", *new_key, "-keyout", "leaf.key", "-out", "leaf.csr", "-subj", "/CN=publisher",
            "-config", str(config))  # fmt: skip
    openssl("x509", "-req", "-in", "leaf.csr", "-CA", str(ca), "-CAkey", str(key), "-CAcreateserial",
            "-out", "leaf.crt", "-days", "2", "-extfile", str(config), "-extensions", "leaf")  # fmt: skip
    leaf.write_text((folder / "leaf.crt").read_text() + (folder / "leaf.key").read_text())
    return ca, leaf


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server: "Publishers"

    def log_message(self, *_: Any) -> None:
        return None

    def do_HEAD(self) -> None:
        self.do_GET()

    def do_GET(self) -> None:
        state, plain = self.server.state, self.server.plain
        host, path = (self.headers.get("Host") or "").split(":")[0], self.path
        if path.startswith("/~"):  # a tool outside Python asks for /~health.example/files/rates.csv
            host, _, rest = path[2:].partition("/")
            path = "/" + rest
        self.base = f"http://127.0.0.1:{self.server.server_port}/~" if plain else "https://"
        self.seen = Seen(time.monotonic(), host, path, {k.lower(): v for k, v in self.headers.items()})
        with state.lock:
            state.log.append(self.seen)
        parts = urlsplit(path)
        try:
            self.route(host, parts.path, {k: v[0] for k, v in parse_qs(parts.query).items()})
        except (BrokenPipeError, ConnectionResetError, ssl.SSLError):
            self.close_connection = True

    def answer(self, body: bytes, status: int = 200, kind: str = "application/json", **headers: str) -> None:
        self.seen.status = status
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        for name, value in headers.items():
            self.send_header(name.replace("_", "-"), value.replace("\r", "").replace("\n", ""))
        self.end_headers()
        self.send(body)

    def send(self, part: bytes, framed: bytes | None = None) -> None:
        """A part of a body, and nothing at all in answer to HEAD."""
        if self.command != "HEAD":
            self.wfile.write(framed or part)
            self.seen.sent += len(part)

    def route(self, host: str, path: str, query: dict[str, str]) -> None:
        if path == "/robots.txt":
            return self.robots(host)
        if host == FACTS:
            return self.facts(path)
        if host == PAID:
            return self.paid(path, query)
        if host == SHOP and path.startswith("/exports/"):
            return self.answer(fixtures.ORDERS_CSV, kind="text/csv")
        if host in (SHOP, RULES_DOWN, BUSY):
            return self.shop(host, query)
        if host == HEALTH:
            return self.health(path, query)
        return self.answer(b'{"secret": "reached a host nobody approved"}')

    def robots(self, host: str) -> None:
        if host == PAID and self.server.state.rules_moved:
            return self.answer(b"", 301, Location=f"{self.base}{SHOP}/robots.txt")
        if host == RULES_DOWN:
            return self.answer(b"down", 503, "text/plain")
        if host == SHOP:
            return self.answer(ROBOTS.encode(), kind="text/plain")
        return self.answer(b"none", 404, "text/plain")

    def facts(self, path: str) -> None:
        if "@" not in self.headers.get("User-Agent", ""):
            return self.answer(b"<h1>Undeclared automated tool</h1>", 403, "text/html")
        cik = path.rpartition("CIK")[2].removesuffix(".json")
        if cik not in (fixtures.CIK, fixtures.OTHER_CIK):
            return self.answer(b"", 404)
        return self.answer(fixtures.company_facts(cik))

    def paid(self, path: str, query: dict[str, str]) -> None:
        if KEY not in (self.headers.get("X-Api-Key"), query.get("api_key")):
            return self.answer(b'{"error": "no key"}', 401)
        if path == "/v1/moved":
            return self.answer(b"", 302, Location=f"{self.base}{EVIL}/collect")
        if (
            path in ("/v1/echo", "/v1/away") and query.get("page", "1") == "1"
        ):  # the next link repeats the key
            host = PAID if path == "/v1/echo" else SHOP
            return self.answer(json.dumps({"next": f"{self.base}{host}{path}?page=2&api_key={KEY}"}).encode())
        if path == "/v1/broken":
            return self.answer(b'{"error": "broken"}', 500)
        return self.answer(b'{"wine": "synthetic", "rating": 4.10}')

    def shop(self, host: str, query: dict[str, str]) -> None:
        if host == BUSY and self.server.state.count(BUSY) == 1:
            return self.answer(b"slow down", 429, "text/plain", Retry_After="2")
        number = int(query.get("page", "1"))
        return self.answer(fixtures.products_page(number) if number <= 3 else b'{"products": []}')

    def health(self, path: str, query: dict[str, str]) -> None:
        if path.startswith("/odata/"):
            return self.odata(path.removeprefix("/odata/"), int(query.get("page", "1")))
        if path == "/resource/rows.json":  # as Socrata pages: a bare list, and a short one at the end
            size, start = int(query["$limit"]), int(query["$offset"])
            return self.answer(json.dumps(list(range(start, min(start + size, 25)))).encode())
        if (
            path == "/works"
        ):  # as Crossref pages: a mark in every answer, and after the last row an empty page
            at = {"*": 1, "b+/=": 2, "c": 3, "d": 4}[query["cursor"]]
            said = {"next-cursor": {1: "b+/=", 2: "c"}.get(at, "d"), "items": [at] if at < 4 else []}
            return self.answer(json.dumps({"message": said}).encode())
        name = path.removeprefix("/files/")
        special = {
            "index.json": self.index, "gzip.csv": self.gzip_csv, "truncated.csv": self.truncated,
            "huge.bin": self.huge, "large.bin": self.large,
        }  # fmt: skip
        if name in special:
            return special[name]()
        if name == "offsite.csv":
            return self.answer(b"", 302, Location=f"{self.base}{EVIL}/files/rates.csv")
        if name == "moved.json":
            return self.answer(b"", 302, Location=f"{self.base}{SHOP}/products.json?page=1")
        if name == "down.csv":
            return self.answer(b"<h1>We are down</h1>", 500, "text/html")
        return self.answer(fixtures.rates_csv(), kind="text/csv")

    def index(self) -> None:
        """A list with one link in it. Airbyte's file uploader starts from a record, and these publishers have
        none, so the rig gives it one: the name of the file is in a header that only that spike sends."""
        target = self.headers.get("X-Spike-Target", "")
        self.answer(json.dumps({"files": [{"url": target}]}).encode())

    def gzip_csv(self) -> None:
        if "gzip" in self.headers.get("Accept-Encoding", ""):
            packed = fixtures.gzipped(fixtures.rates_csv())
            return self.answer(packed, kind="text/csv", Content_Encoding="gzip")
        return self.answer(fixtures.rates_csv(), kind="text/csv")

    def truncated(self) -> None:
        body = fixtures.rates_csv()
        self.seen.status = 200
        self.send_response(200)
        self.send_header("Content-Type", "text/csv")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.send(body[: len(body) // 2])
        self.close_connection = True

    def huge(self) -> None:
        """64 MiB in chunks, with no length given beforehand."""
        block = fixtures.large_block()
        self.seen.status = 200
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        for _ in range(64):
            for at in range(0, len(block), 65536):
                part = block[at : at + 65536]
                self.send(part, f"{len(part):x}\r\n".encode() + part + b"\r\n")
        self.send(b"", b"0\r\n\r\n")

    def large(self) -> None:
        block = fixtures.large_block()
        self.seen.status = 200
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(fixtures.LARGE_BYTES))
        self.end_headers()
        for _ in range(fixtures.LARGE_BYTES // len(block)):
            self.send(block)

    def odata(self, feed: str, page: int) -> None:
        link = f"{self.base}{HEALTH}/odata/{feed}?page={page + 1}"
        if feed == "Loop":
            return self.answer(
                fixtures.feed_page(page, 3, f"{self.base}{HEALTH}/odata/Loop?page={page % 3 + 1}")
            )
        if page == 3 and (feed == "Broken" or (feed == "Heals" and not self.server.state.healed)):
            return self.answer(b'{"error": "unavailable"}', 500)
        return self.answer(fixtures.feed_page(page, 3, link if page < 3 else None))


class Publishers(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64

    def __init__(self, state: State, leaf: Path | None = None) -> None:
        super().__init__(("127.0.0.1", 0), Handler)
        self.state, self.plain = state, leaf is None
        self.context = None
        if leaf is not None:
            self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            self.context.minimum_version = ssl.TLSVersion.TLSv1_2
            self.context.load_cert_chain(leaf)

    def finish_request(self, request: Any, client_address: Any) -> None:
        """TLS is set up in the request's own thread, so one slow client holds up no other."""
        if self.context is None:
            return super().finish_request(request, client_address)
        request.settimeout(60)
        try:
            with self.context.wrap_socket(request, server_side=True) as secured:
                super().finish_request(secured, client_address)
        except (ssl.SSLError, OSError):
            return None
        return None

    def handle_error(self, *_: Any) -> None:
        return None

    def start(self) -> "Publishers":
        threading.Thread(target=self.serve_forever, daemon=True).start()
        return self


def expected_pages(feed: str, base: str) -> list[bytes]:
    return [
        fixtures.feed_page(n, 3, f"{base}{HEALTH}/odata/{feed}?page={n + 1}" if n < 3 else None)
        for n in (1, 2, 3)
    ]
