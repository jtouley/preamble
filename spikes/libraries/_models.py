"""The source catalog, written three ways: pydantic models, msgspec structs, a JSON Schema."""

from typing import Annotated, Any, Literal

import msgspec
import pydantic


class Strict(pydantic.BaseModel):
    model_config = pydantic.ConfigDict(extra="forbid")


class Get(Strict):
    component: Literal["http_get"]
    id: str
    url: str
    interval_s: float = 0


class Paged(Strict):
    component: Literal["paged"]
    id: str
    url: str
    next: str


class Catalog(Strict):
    sources: list[Annotated[Get | Paged, pydantic.Field(discriminator="component")]]


class MGet(msgspec.Struct, forbid_unknown_fields=True, tag_field="component", tag="http_get"):
    id: str
    url: str
    interval_s: float = 0


class MPaged(msgspec.Struct, forbid_unknown_fields=True, tag_field="component", tag="paged"):
    id: str
    url: str
    next: str


class MCatalog(msgspec.Struct, forbid_unknown_fields=True):
    sources: list[MGet | MPaged]


def branch(component: str, required: list[str], **extra: str) -> dict[str, Any]:
    kinds = {"id": "string", "url": "string", **extra}
    properties = {k: {"type": v} for k, v in kinds.items()}
    return {"type": "object", "additionalProperties": False,
            "required": ["component", "id", "url", *required],
            "properties": {"component": {"const": component}, **properties}}  # fmt: skip


SCHEMA = {"type": "object", "additionalProperties": False, "required": ["sources"],
          "properties": {"sources": {"type": "array", "items": {"oneOf": [
              branch("http_get", [], interval_s="number"),
              branch("paged", ["next"], next="string")]}}}}  # fmt: skip

# The same rules written for better messages: pick the branch with if/then instead of oneOf.
BRANCHES = SCHEMA["properties"]["sources"]["items"]["oneOf"]
IF_THEN = {**SCHEMA, "properties": {"sources": {"type": "array", "items": {
    "type": "object", "required": ["component"],
    "properties": {"component": {"enum": ["http_get", "paged"]}},
    "allOf": [{"if": {"properties": {"component": b["properties"]["component"]}}, "then": b}
              for b in BRANCHES]}}}}  # fmt: skip
