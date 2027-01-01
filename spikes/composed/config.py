"""A YAML project file becomes a plan: defaults, then project, profile and source, where policy can only tighten."""

import hashlib
import json
import re
from typing import Annotated, Any, Literal
from urllib.parse import parse_qsl, urlsplit

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

CREDENTIAL = re.compile("key|token|secret|password|signature|auth", re.IGNORECASE)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Policy(Strict):
    """What a request may do. A level can lower a ceiling or add a duty, and never lift one."""

    hosts: frozenset[str] | None = None
    max_bytes: int = Field(default=200 * 2**20, gt=0)
    max_pages: int = Field(default=500, gt=0)
    interval_s: float = Field(default=0, ge=0)
    max_wait_s: float = Field(default=300, ge=0)
    robots: bool = False
    may_store: bool = True  # False where the publisher's terms allow no copy

    def tightened(self, by: "Policy") -> "Policy":
        given = [p.hosts for p in (self, by) if p.hosts is not None]
        hosts = frozenset.intersection(*given) if given else None
        if given and not hosts:
            raise ValueError("no host is allowed by every level of the configuration")
        return Policy(
            hosts=hosts,
            max_bytes=min(self.max_bytes, by.max_bytes),
            max_pages=min(self.max_pages, by.max_pages),
            interval_s=max(self.interval_s, by.interval_s),
            max_wait_s=min(self.max_wait_s, by.max_wait_s),
            robots=self.robots or by.robots,
            may_store=self.may_store and by.may_store,
        )


class Single(Strict):
    type: Literal["single"] = "single"


class Link(Strict):
    """The next page's address stands in a field of this one."""

    type: Literal["link"]
    field: str


class Number(Strict):
    """Pages are counted up from 1, until `items` is empty, or the answer is where it is a bare list."""

    type: Literal["number"]
    parameter: str
    items: str | None = None


class Offset(Strict):
    """Rows are counted up from 0. The answer is a bare list, and a short one is the last."""

    type: Literal["offset"]
    parameter: str
    size_parameter: str
    size: int = Field(gt=0)


class Cursor(Strict):
    """Each page names the next by a mark, at a dotted path, which goes back in the address."""

    type: Literal["cursor"]
    parameter: str
    first: str | None = "*"  # None where the first page takes no mark
    field: str


Pages = Single | Link | Number | Offset | Cursor


class Source(Strict):
    profile: str | None = None
    url: str
    parameters: dict[str, str] = {}  # name -> the pattern its value must match
    headers: dict[str, str] = {}
    secret_headers: dict[str, str] = {}  # header -> environment variable
    pages: Annotated[Pages, Field(discriminator="type")] = Single()
    sha256: str | None = Field(default=None, pattern="^[0-9a-f]{64}$")
    policy: Policy = Policy()

    @model_validator(mode="after")
    def no_credential(self) -> "Source":
        named = [name for name, _ in parse_qsl(urlsplit(self.url).query) if CREDENTIAL.search(name)]
        if named or "@" in urlsplit(self.url).netloc:
            # hide_input below keeps the address itself out of the message
            raise ValueError("the address carries a credential; name an environment variable instead")
        return self

    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)


class Project(Strict):
    version: Literal[1]
    name: str
    user_agent: str
    policy: Policy = Policy()
    profiles: dict[str, Policy] = {}
    sources: dict[str, Source]

    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)


class Plan(Strict):
    """Everything a run depends on, with the names of secrets and never their values."""

    project: str
    source: str
    inputs: dict[str, str]
    url: str
    headers: dict[str, str]
    secret_headers: dict[str, str]
    pages: Pages
    sha256: str | None
    policy: Policy

    @property
    def digest(self) -> str:
        said = self.model_dump(mode="json")
        said["policy"]["hosts"] = sorted(said["policy"]["hosts"])
        return hashlib.sha256(json.dumps(said, sort_keys=True).encode()).hexdigest()


class _Unique(yaml.SafeLoader):
    """PyYAML keeps the last of two equal keys without a word."""


def _mapping(loader: _Unique, node: yaml.MappingNode, deep: bool = False) -> dict[Any, Any]:
    keys = [loader.construct_object(key, deep=True) for key, _ in node.value]
    if twice := {str(k) for k in keys if keys.count(k) > 1}:
        raise yaml.constructor.ConstructorError(
            None, None, f"{sorted(twice)} stands here twice", node.start_mark
        )
    return yaml.SafeLoader.construct_mapping(loader, node, deep)


_Unique.add_constructor("tag:yaml.org,2002:map", _mapping)


def load(text: str) -> Project:
    return Project.model_validate(yaml.load(text, Loader=_Unique))  # noqa: S506 - a subclass of SafeLoader


def plan(project: Project, name: str, inputs: dict[str, str] | None = None) -> Plan:
    source, inputs = project.sources[name], inputs or {}
    if inputs.keys() != source.parameters.keys():
        raise ValueError(f"{name} takes {sorted(source.parameters)}, and was given {sorted(inputs)}")
    for key, pattern in source.parameters.items():
        if not re.fullmatch(pattern, inputs[key]):
            raise ValueError(f"{name}: {key} does not match {pattern}")
    policy = project.policy
    if source.profile is not None:
        policy = policy.tightened(project.profiles[source.profile])
    policy = policy.tightened(source.policy)
    if not policy.may_store:
        raise ValueError(f"{name}: its publisher's terms allow no stored copy")
    url = re.sub(r"\{(\w+)\}", lambda m: inputs[m[1]], source.url)
    if policy.hosts is None or urlsplit(url).hostname not in policy.hosts:
        raise ValueError(f"{name}: its host is not in the hosts the configuration allows")
    return Plan(
        project=project.name, source=name, inputs=inputs, url=url, pages=source.pages, sha256=source.sha256,
        headers={"User-Agent": project.user_agent, **source.headers}, secret_headers=source.secret_headers,
        policy=policy,
    )  # fmt: skip
