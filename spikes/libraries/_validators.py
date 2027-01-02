"""One source catalog, three validators."""

import contextlib
import json
from typing import Any

import jsonschema
import msgspec

from spikes.libraries._models import IF_THEN, SCHEMA, Catalog, MCatalog
from spikes.libraries._report import Report

GET = {"component": "http_get", "id": "a", "url": "https://facts.example/a", "interval_s": 1}
PAGED = {"component": "paged", "id": "b", "url": "https://health.example/b", "next": "@odata.nextLink"}


def with_pydantic(doc: Any) -> None:
    Catalog.model_validate(doc)


def with_jsonschema(doc: Any, schema: dict[str, Any] = SCHEMA) -> None:
    errors = jsonschema.Draft202012Validator(schema).iter_errors(doc)
    if said := "; ".join(f"{e.json_path}: {e.message}" for e in errors):
        raise ValueError(said)


def with_if_then(doc: Any) -> None:
    with_jsonschema(doc, IF_THEN)


def with_msgspec(doc: Any) -> None:
    msgspec.convert(doc, MCatalog)


def message(validate: Any, doc: Any) -> str:
    try:
        validate(doc)
    except Exception as exc:  # noqa: BLE001
        return " ".join(str(exc).split())
    return ""


def checks(report: Report) -> None:
    for library, validate, schema in (
        ("pydantic", with_pydantic, Catalog.model_json_schema),
        ("jsonschema oneOf", with_jsonschema, lambda: SCHEMA),
        ("jsonschema if/then", with_if_then, lambda: IF_THEN),
        ("msgspec", with_msgspec, lambda: msgspec.json.schema(MCatalog)),
    ):
        good = {"sources": [GET, PAGED]}
        report.add(library, "accepts_the_good_catalog", not message(validate, good), "")
        extra = message(validate, {"sources": [GET, {**PAGED, "retires": 3}]})
        report.add(library, "unknown_key_refused", "retires" in extra, extra[:200])
        unknown = message(validate, {"sources": [{**GET, "component": "ftp"}]})
        report.add(library, "unknown_component_named",
                   "ftp" in unknown and "component" in unknown
                   and "not valid under any" not in unknown, unknown[:200])  # fmt: skip
        bad = message(validate, {"sources": [GET, {**GET, "id": "c", "interval_s": "soon"}]})
        path = any(p in bad for p in ("sources.1.", "sources[1].interval_s"))
        report.add(library, "error_has_the_path_to_the_value", path and "interval_s" in bad, bad[:240])
        two = message(validate, {"sources": [{**GET, "url": 1}, {**PAGED, "next": 2}]})
        report.add(library, "reports_every_error", "next" in two and "url" in two, two[:240])
        quoted = message(validate, {"sources": [{**GET, "interval_s": "1"}]})
        report.add(library, "string_not_taken_for_a_number", bool(quoted),
                   "refused" if quoted else "accepted '1' for a number by default")  # fmt: skip
        with contextlib.suppress(Exception):
            exported = json.loads(json.dumps(schema()))
            check = jsonschema.Draft202012Validator(exported)
            ok = check.is_valid(good) and not check.is_valid({"sources": [{**GET, "x": 1}]})
            report.add(library, "json_schema_export", ok, "the exported schema accepts the good "
                       "catalog and refuses an unknown key" if ok else "export does not")  # fmt: skip
