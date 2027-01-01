# /// script
# requires-python = "==3.13.*"
# dependencies = [
#   "health-data-registry @ git+https://github.com/jtouley/health-data-registry@b62702af9fbf7683e885efc0bd18e5915fce81d2",
#   "httpcore2==2.18.4", "protego==0.7.0", "pydantic==2.14.4", "pyyaml==6.0.5",
# ]
# ///
"""Every source the public projects really have, written as the prototype's configuration. Nothing is fetched.

    SPIKE_PROJECTS=<folder with the four checkouts> PYTHONPATH=. uv run --locked --script spikes/real_sources.py

It reads the catalogs at the commits named in docs/research/landscape.md. An entry is either turned into a source and
planned, or counted under what the prototype would lack. Whether the publisher would answer isn't asked.
"""

import csv
import json
import os
import re
from collections import Counter
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

from spikes.common import offline
from spikes.composed.config import load, plan
from spikes.composed.engine import _first

PROJECTS = Path(os.environ.get("SPIKE_PROJECTS", ""))
RESULT = Path(__file__).parent / "results" / "real_sources.json"
ONE, EACH = {"type": "single"}, "one file, or one for each of a list"
FITS = {
    "single": "one file", "each": EACH, "link": "pages by link", "offset": "pages by offset",
    "cursor": "pages by cursor", "number": "pages by number",
}  # fmt: skip
BROWSER, POST = "needs a browser", "sends a POST with a body"
LINKS, PROJECT = "address is found on a page", "asks with IDs from the project's other data"
BARRED = "its terms allow no stored copy"
SOCRATA = {"type": "offset", "parameter": "$offset", "size_parameter": "$limit", "size": 1000}


def source(url: str, pages: dict[str, Any] = ONE, **more: Any) -> dict[str, Any]:
    names = dict.fromkeys(re.findall(r"\{(\w+)\}", url), ".+")
    return {
        "url": url,
        "pages": pages,
        "parameters": names,
        "policy": {"hosts": [urlsplit(url).hostname]},
        **more,
    }


def health_lacks(said: dict[str, Any], kind: str, own: dict[str, Any]) -> str | None:
    """What the prototype would lack for an entry, or None."""
    hooks = {use.get("hook") for use in said.get("extensions", [])}
    if said.get("browser") or kind == "tableau":
        return BROWSER
    if kind == "dashboard_export" or "request" in own:
        return POST
    if kind == "pdf_table" or "linked" in own or "resolve" in hooks:
        return LINKS
    return PROJECT if kind in ("openalex", "eutils") else None


def health(entry: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
    said = entry["source"]
    kind, url = said.get("type") or said["portal"], said["api_url"]
    own = said.get(kind) if isinstance(said.get(kind), dict) else {}
    if lacks := health_lacks(said, kind, own):
        return lacks, None
    if kind == "socrata":
        return "offset", source(f"{url}{'&' if '?' in url else '?'}$order=:id", SOCRATA)
    if kind in ("odata", "who_gho"):
        return "link", source(url, {"type": "link", "field": "@odata.nextLink"})
    if kind == "doi":
        window = "?filter=from-pub-date:{start},until-pub-date:{end}&rows=1000"
        mark = {
            "type": "cursor",
            "parameter": "cursor",
            "field": "message.next-cursor",
            "items": "message.items",
        }
        return "cursor", source(url + window, mark)
    if "query_years" in own:
        return "each", source(f"{url}?{own['query_years']['param']}={{year}}")
    if listed := own.get("listing") or own.get("pages"):
        return "each", source(listed["url_template"].replace("{host}", said["host"]))
    return "single", source(url)


def quantflux(entry: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
    url, adapter = entry["endpoint_template"], entry["adapter"]
    if (entry.get("terms") or {}).get("may_store") is False:
        return BARRED, None
    if adapter == "sec_dataset":
        return LINKS, None
    if adapter == "massive" and "aggs" not in url:
        return "link", source(url, {"type": "link", "field": "next_url"})
    return ("each" if "{" in url else "single"), source(url)


def wine(entry: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
    first = next(iter(entry["source"]["files"].values()))
    if first["url"].endswith("/"):
        return LINKS, None
    return "each", source(first["url"], sha256=first["sha256"])


def shops() -> list[tuple[str, str, dict[str, Any] | None]]:
    """Coffee's list names the platform it found. A guess ("wix?") or an error isn't counted as one."""
    found = []
    for row in csv.DictReader((PROJECTS / "coffee-data-tracker/config/roasters.csv").open()):
        host, url = row["final_host"] or row["roaster_id"], None
        if row["platform"] == "shopify":
            url, items = f"https://{host}/products.json?limit=250", "products"
        elif row["platform"] == "woocommerce":
            url, items = f"https://{host}/wp-json/wc/store/v1/products?per_page=100", None
        if url is None:
            found.append((row["roaster_id"], "platform not settled, or its pages have to be crawled", None))
            continue
        found.append(
            (
                row["roaster_id"],
                "number",
                source(url, {"type": "number", "parameter": "page", "items": items}),
            )
        )
    return found


def catalog(project: str, read: Any) -> list[tuple[str, str, dict[str, Any] | None]]:
    import yaml

    files = sorted((PROJECTS / project / "catalog").glob("*.y*ml"))
    return [(path.stem, *read(yaml.safe_load(path.read_text()))) for path in files]


def planned(name: str, found: list[tuple[str, str, dict[str, Any] | None]]) -> dict[str, Any]:
    """Load every translated source as one project file, and plan each."""
    import yaml

    sources = {key: made for key, _, made in found if made}
    text = yaml.safe_dump(
        {"version": 1, "name": name, "user_agent": "spike admin@example.com", "sources": sources}
    )
    project = load(text)
    plans = {
        key: plan(project, key, dict.fromkeys(made.get("parameters", {}), "2024"))
        for key, made in sources.items()
    }
    return {"lines": len(text.splitlines()), "plans": plans}


def same_first_page(
    plans: dict[str, Any], found: list[tuple[str, str, dict[str, Any] | None]]
) -> tuple[int, int]:
    """Health's own Socrata adapter as the judge of the address the prototype would ask for first."""
    from health_data_registry.adapters.socrata import page_url

    mine = [plans[key] for key, kind, _ in found if kind == "offset"]
    asked = [(sorted(parse_qsl(urlsplit(_first(p)).query)), p.url.split("?")[0]) for p in mine]
    theirs = [page_url(p.url.replace("?$order=:id", ""), limit=1000, offset=0) for p in mine]
    return sum(
        a == (sorted(parse_qsl(urlsplit(t).query)), t.split("?")[0])
        for a, t in zip(asked, theirs, strict=True)
    ), len(mine)


def main() -> None:
    offline.install()
    entries = {
        "Health": catalog("health-data-registry", health), "QuantFlux": catalog("quantflux", quantflux),
        "Wine Registry": catalog("wine-registry", wine), "Coffee": shops(),
    }  # fmt: skip
    made, document = {name: planned(name.lower().split()[0], found) for name, found in entries.items()}, {}
    for name, found in entries.items():
        kinds = Counter(FITS.get(kind, kind) for _, kind, _ in found)
        fits = sum(1 for _, _, source in found if source)
        document[name] = {"sources": len(found), "fits": fits, "planned": len(made[name]["plans"]),
                          "lines_of_yaml": made[name]["lines"], "kinds": dict(kinds.most_common())}  # fmt: skip
        print(name, json.dumps(document[name]))
    same, asked = same_first_page(made["Health"]["plans"], entries["Health"])
    document["same_first_page"] = {"asked": asked, "same": same}
    print(f"first address as Health's own Socrata adapter would ask it: {same} of {asked}")
    RESULT.write_text(json.dumps(document, indent=1) + "\n")


if __name__ == "__main__":
    main()
