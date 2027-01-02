"""Synthetic publisher files, made the same way every time. Nothing here was copied from a publisher or a project.

Each one has the shape of something the five projects read, and the details that a parser would quietly change:
number spellings, key order, spacing, line endings, a byte-order mark.
"""

import gzip
import hashlib
import io
import json
import random
import zipfile
import zlib

CIK = "0000320193"  # the example in the specification; every value below is made up
OTHER_CIK = "0000000042"
LARGE_BYTES = 100 * 1024 * 1024


def company_facts(cik: str) -> bytes:
    """QuantFlux: one JSON document per company. Two spaces after a colon, 1.50, and 17 significant digits."""
    rng = random.Random(int(cik))  # noqa: S311 - test data, not a secret
    rows = ",\n".join(
        f'      {{"end":  "2026-{m:02d}-28", "val": {rng.randint(1, 10**12)}, "ratio": 1.50, '
        f'"precise": 12345678901234567.89, "accn": "0000000000-26-{m:06d}", "form": "10-Q"}}'
        for m in range(1, 13)
    )
    text = (
        f'{{"cik": {int(cik)}, "entityName": "Example Issuer \\u00e9 é",\n'
        f' "facts": {{"us-gaap": {{"Assets": {{"units": {{"USD": [\n{rows}\n]}}}}}}}}}}\n'
    )
    return text.encode()


ORDERS_CSV = b"order_id,order_date,amount\nA1,2026-01-02,1.10\nA2,2026-01-03,2.20\n"


def rates_csv(rows: int = 400) -> bytes:
    """Health: a CSV with a byte-order mark, CRLF, padded values and a suppression mark."""
    rng = random.Random(7)  # noqa: S311
    out = ["State,County,Year,Rate \r\n"]
    out += [
        f'MI,"Wayne, part {i}",{2000 + i % 25},{"*" if i % 17 == 0 else f"{rng.random() * 100:07.3f}"}\r\n'
        for i in range(rows)
    ]
    return b"\xef\xbb\xbf" + "".join(out).encode()


def feed_page(number: int, total: int, next_link: str | None) -> bytes:
    """Health: an OData page. The spacing and the spelling of 2.0 are the publisher's."""
    values = ", ".join(f'{{"Id": {number * 10 + i}, "NumericValue": {i}.0}}' for i in range(3))
    link = f',\n "@odata.nextLink": "{next_link}"' if next_link else ""
    return f'{{"@odata.count": {total * 3}, "value": [{values}]{link}}}\n'.encode()


def products_page(number: int) -> bytes:
    """Coffee: one page of a storefront's products."""
    items = [
        {"id": number * 100 + i, "title": f"Coffee {number}-{i}", "variants": [{"price": "18.00"}]}
        for i in range(3)
    ]
    return json.dumps({"products": items}, indent=1).encode()


def large_block() -> bytes:
    """A megabyte that does not compress, repeated to make the large file."""
    return random.Random(99).randbytes(1024 * 1024)  # noqa: S311


def large_sha256() -> str:
    digest, block = hashlib.sha256(), large_block()
    for _ in range(LARGE_BYTES // len(block)):
        digest.update(block)
    return digest.hexdigest()


def gzipped(data: bytes) -> bytes:
    return gzip.compress(data, mtime=0)


def export_zip(kind: str = "good") -> bytes:
    """The private project: an export a person picks by hand. Made up, and with no real message in it."""
    held = io.BytesIO()
    with zipfile.ZipFile(held, "w", zipfile.ZIP_DEFLATED) as archive:
        note = json.dumps([{"id": "m1", "text": "synthetic"}])
        archive.writestr(zipfile.ZipInfo("messages.json"), note)
        if kind == "traversal":
            archive.writestr(zipfile.ZipInfo("../../outside.json"), "{}")
        if kind == "bomb":
            info = zipfile.ZipInfo("zeros.bin")
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, bytes(64 * 1024 * 1024))
    data = bytearray(held.getvalue())
    if kind == "lying":  # the directory says the member is small; the data unpack to more
        data = bytearray(_lying_zip())
    return bytes(data)


def _lying_zip() -> bytes:
    real = zlib.compressobj(wbits=-15)
    body = real.compress(bytes(8 * 1024 * 1024)) + real.flush()
    held = io.BytesIO()
    with zipfile.ZipFile(held, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(zipfile.ZipInfo("messages.json"), "[]")
    made = held.getvalue()
    name = b"messages.json"
    local = made[:14] + zlib.crc32(b"[]").to_bytes(4, "little") + len(body).to_bytes(4, "little")
    local += (2).to_bytes(4, "little") + made[26:30] + name + body
    local = local[:8] + (8).to_bytes(2, "little") + local[10:]
    at = made.index(b"PK\x01\x02")
    central = bytearray(made[at:])
    central[10:12] = (8).to_bytes(2, "little")
    central[20:24] = len(body).to_bytes(4, "little")
    end = central.index(b"PK\x05\x06")
    central[end + 16 : end + 20] = len(local).to_bytes(4, "little")
    return local + bytes(central)
