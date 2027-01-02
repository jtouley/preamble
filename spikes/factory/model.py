"""What a project writes, and the plan that follows from it, with the place where each value came from.

Values come in levels: what is built in, the project, a profile, the catalog, the source. Two rules join them.

    an option   the most specific level wins
    a limit     a level may tighten it. One that tries to loosen it is refused, and told which line stands in the way
"""

import hashlib
import json
import re
from collections.abc import Callable, Mapping
from datetime import date
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import parse_qsl, urlsplit

import yaml
from pydantic import Field, ValidationError, create_model, model_validator

from spikes.composed.config import _Unique, credential

from .parts import PARTS, Registered, Strict

ENGINE = "1.0"  # the first number changes when a checkpoint of the old engine can't be read by the new


class Refused(ValueError):
    """The configuration can't be used. Nothing was asked for."""


class Paid(Strict):
    """Each request costs, so each is written down before it's sent."""

    price: float = Field(gt=0)
    per_month: float = Field(gt=0)


class Settings(Strict):
    """What can stand at any level. Everything is optional, and None says nothing."""

    # limits
    hosts: frozenset[str] | None = None
    max_bytes: int | None = Field(default=None, gt=0)
    max_seconds: float | None = Field(default=None, gt=0)  # for one answer, from its first byte to its last
    max_requests: int | None = Field(default=None, gt=0)
    requests_per_second: float | None = Field(default=None, gt=0)
    max_wait_s: float | None = Field(default=None, ge=0)
    robots: Literal["obey", "ignore"] | None = None
    robots_unreadable: Literal["stop", "fetch"] | None = None
    may_store: bool | None = None  # what the publisher's terms say
    keep: Literal["bytes", "fingerprint"] | None = None
    keep_days: float | None = Field(default=None, gt=0)
    stays: Literal["anywhere", "machine"] | None = None  # `machine`: no byte of it goes to a shared store
    echoed_secret: Literal["strip", "refuse"] | None = None
    reacquire: int | None = Field(default=None, ge=0)  # how often a lost part may be fetched again
    # options
    user_agent_env: str | None = None
    deletion: Literal["ours", "every_copy"] | None = (
        None  # `every_copy`: the publisher wants all copies gone in time
    )
    quota_group: str | None = None
    time_limit_s: float | None = Field(default=None, gt=0)
    retry_waits_s: tuple[Annotated[float, Field(ge=0, le=3600)], ...] | None = None
    resume_within_s: float | None = Field(default=None, gt=0, le=86400)


# As Covenant has them, so that an entry that says nothing means the same to both.
BUILT_IN = Settings(
    max_bytes=32 * 2**20, max_seconds=60, max_requests=500, requests_per_second=1, max_wait_s=300, robots="obey",
    robots_unreadable="stop", may_store=True, keep="bytes", stays="anywhere", deletion="ours", echoed_secret="refuse", reacquire=1,  # noqa: S106
    time_limit_s=18000, retry_waits_s=(300, 900), resume_within_s=3600,
)  # fmt: skip


def _ordered(*strictest_last: Any) -> Callable[[Any, Any], Any]:
    return lambda a, b: max(a, b, key=strictest_last.index)


# How two values of a limit become one. Whatever isn't here is an option.
LIMITS: dict[str, Callable[[Any, Any], Any]] = {
    "hosts": lambda a, b: a & b,
    "max_bytes": min, "max_seconds": min, "max_requests": min, "requests_per_second": min, "max_wait_s": min, "keep_days": min,
    "reacquire": min,
    "robots": _ordered("ignore", "obey"),
    "robots_unreadable": _ordered("fetch", "stop"),
    "may_store": _ordered(True, False),
    "keep": _ordered("bytes", "fingerprint"),
    "stays": _ordered("anywhere", "machine"),
    "deletion": _ordered("ours", "every_copy"),
    "echoed_secret": _ordered("strip", "refuse"),
}  # fmt: skip

# What a control plane may say: the limits, and no option.
Limits = create_model(
    "Limits", __base__=Strict,
    **{name: (Settings.model_fields[name].rebuild_annotation(), None) for name in LIMITS},  # type: ignore[call-overload]
)  # fmt: skip


class Parameter(Strict):
    """A slot that a run fills in. Nothing else of a source can be given from outside."""

    type: Literal["text", "digits", "date"] = "text"
    width: int | None = None  # digits are filled up with zeros, as the SEC's company numbers are
    pattern: str = r"[0-9A-Za-z._-]{1,64}"

    def read(self, given: str) -> str:
        if self.type == "date":
            return date.fromisoformat(given).isoformat()
        if self.type == "digits":
            if not re.fullmatch("[0-9]+", given) or len(given) > (self.width or 64):
                raise ValueError("not a number of that width")
            return given.zfill(self.width or 0)
        if not re.fullmatch(self.pattern, given):
            raise ValueError("does not match its pattern")
        return given


class Choice(Strict):
    """A part, by its ID, and its settings."""

    type: str
    settings: dict[str, Any] = {}

    @model_validator(mode="before")
    @classmethod
    def flat(cls, said: Any) -> Any:
        """In YAML the settings stand beside the type."""
        if isinstance(said, Mapping) and "settings" not in said:
            return {"type": said.get("type"), "settings": {k: v for k, v in said.items() if k != "type"}}
        return said


class Source(Settings):
    profile: str | None = None
    format: Literal["json", "bytes"] = "bytes"
    parameters: dict[str, Parameter] = {}
    partition_by: tuple[str, ...] = ()
    headers: dict[str, str] = {}
    secret_headers: dict[str, str] = {}  # header -> environment variable
    secret_parameters: dict[str, str] = {}
    paid: Paid | None = None
    request: Choice | None = None  # without one, the catalog's endpoint_template
    pages: Choice = Choice(type="single")
    discovery: Choice | None = None
    incremental: Choice | None = None
    completion: Choice = Choice(type="ended")


class Crawl(Strict):
    """As covenant.yaml spells it, in the same units."""

    time_limit_s: float | None = None
    retry_waits_s: tuple[float, ...] | None = None
    resume_within_s: float | None = None


class Ingest(Strict):
    crawl: Crawl = Crawl()


class Project(Strict):
    """preamble.yaml. `version`, `name`, `catalog`, `lake_env` and `ingest.crawl` are spelled as in covenant.yaml."""

    version: Literal[1]
    name: str = Field(pattern="^[a-z][a-z0-9_-]*$")
    catalog: str | None = None
    lake_env: str | None = None
    extensions: dict[str, int] = {}  # the parts of its own that the project counts on, with their versions
    ingest: Ingest = Ingest()
    defaults: Settings = Settings()
    profiles: dict[str, Settings] = {}
    sources: dict[str, Source]


class Plan(Strict):
    """Everything that decides what is asked and kept. It names secrets, and never holds one."""

    project: str
    source: str
    partition: dict[str, str]
    parameters: dict[str, str]
    settings: Settings
    format: str
    headers: dict[str, str]
    secret_headers: dict[str, str]
    secret_parameters: dict[str, str]
    paid: Paid | None
    parts: dict[str, dict[str, Any]]  # kind -> its ID, version and settings
    engine: str
    origins: dict[str, list[str]] = Field(exclude=True)

    @property
    def digest(self) -> str:
        said = self.model_dump(mode="json")
        said["settings"]["hosts"] = sorted(said["settings"]["hosts"])
        said["engine"] = said["engine"].partition(".")[0]
        return hashlib.sha256(json.dumps(said, sort_keys=True).encode()).hexdigest()

    def made(self, kind: str) -> Any:
        chosen = self.parts[kind]
        return PARTS[kind, chosen["type"]].made.model_validate(chosen["settings"])

    def explain(self) -> dict[str, dict[str, Any]]:
        said = self.model_dump(mode="json")["settings"]
        return {
            name: {"value": sorted(said[name]) if name == "hosts" else said[name],
                   "from": where[-1], "over": where[:-1]}
            for name, where in sorted(self.origins.items())
        }  # fmt: skip


def read_yaml(path: Path) -> Any:
    return yaml.load(path.read_text(encoding="utf-8"), Loader=_Unique)  # noqa: S506 - a SafeLoader


def load(root: Path) -> Project:
    """preamble.yaml, where an unknown word, a word given twice or a missing extension is refused."""
    try:
        project = Project.model_validate(read_yaml(root / "preamble.yaml"))
    except ValidationError as exc:
        # The input is left out of the message, since somebody may have pasted a key in the wrong place.
        said = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())
        raise Refused(f"preamble.yaml: {said}") from None
    except yaml.YAMLError as exc:
        raise Refused(f"preamble.yaml: {' '.join(str(exc).split())}") from None
    have = {f"{kind}.{name}": held.version for (kind, name), held in PARTS.items()}
    for name, version in project.extensions.items():
        if have.get(name) != version:
            raise Refused(f"preamble.yaml counts on {name} version {version}, and this has {have.get(name)}")
    return project


# What a catalog entry says about asking. Everything else in it is the project's own, and is left alone.
CATALOG = ("max_bytes", "max_seconds", "requests_per_second")


def catalogued(root: Path, project: Project, name: str) -> tuple[Settings, str | None]:
    """The limits and the address in a source's catalog entry, which Covenant reads too."""
    if project.catalog is None:
        return Settings(), None
    path = root / project.catalog / f"{name}.yaml"
    if not path.is_file():
        return Settings(), None
    entry = read_yaml(path)
    if entry.get("id") != name:
        raise Refused(f"{path.name} is about {entry.get('id')}")
    said = {name: entry[name] for name in CATALOG if name in entry}
    if gap := entry.get("min_interval_seconds"):  # the same limit, said the other way round
        said["requests_per_second"] = min(said.get("requests_per_second", 1), 1 / gap)
    if (terms := entry.get("terms")) and "may_store" in terms:
        said["may_store"] = terms["may_store"]
    if host := entry.get("host") or urlsplit(entry.get("endpoint_template", "")).hostname:
        said["hosts"] = [host]
    return Settings.model_validate(said), entry.get("endpoint_template")


def joined(levels: list[tuple[str, Settings]]) -> tuple[Settings, dict[str, list[str]]]:
    """One value for each setting, and the line that it came from, last in its list."""
    values: dict[str, Any] = {}
    origins: dict[str, list[str]] = {}
    for where, level in levels:
        for name in Settings.model_fields:
            if (new := getattr(level, name)) is not None:
                values[name], origins[name] = _tightened(
                    name, where, new, values.get(name), origins.get(name, [])
                )
    return Settings(**values), origins


def _tightened(name: str, where: str, new: Any, held: Any, lines: list[str]) -> tuple[Any, list[str]]:
    shown = f"{where}: {sorted(new) if isinstance(new, frozenset) else new}"
    if name not in LIMITS or held is None or lines[-1].startswith("built in"):
        return new, [*lines, shown]
    both = LIMITS[name](held, new)
    # The catalog tells what a publisher allows, and a choice what a person wants. Neither can ask for more than there
    # is, so a wider value there changes nothing.
    if both != new and where not in ("catalog", "choice"):
        raise Refused(f"{name}: {shown} is looser than {lines[-1]}")
    if name == "hosts" and not both:
        raise Refused(f"hosts: {shown} has nothing in common with {lines[-1]}")
    return both, [*lines, shown] if both == new else [*lines[:-1], shown, lines[-1]]


def chosen(kind: str, choice: Choice) -> tuple[Registered, Any]:
    held = PARTS.get((kind, choice.type))
    if held is None:
        raise Refused(f"{kind}: nothing is registered as {choice.type}")
    try:
        return held, held.made.model_validate(choice.settings)
    except ValidationError as exc:
        said = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())
        raise Refused(f"{kind}.{choice.type}: {said}") from None


# Pairs that can't work, beyond what a part says it needs. Each is refused before the first request.
RULES: list[tuple[str, Callable[[Settings, Source], bool]]] = [
    ("the terms allow no copy, so `keep: fingerprint` has to be said",
     lambda s, _: s.may_store is False and s.keep == "bytes"),
    ("every copy has to be deleted, so `keep_days` has to say when",
     lambda s, _: s.deletion == "every_copy" and s.keep == "bytes" and not s.keep_days),
    ("a paid request is never sent again by itself, so `retry_waits_s` has to be []",
     lambda s, source: source.paid is not None and bool(s.retry_waits_s)),
    ("a paid answer that isn't kept would be bought again",
     lambda s, source: source.paid is not None and s.keep == "fingerprint"),
    ("a POST is sent once, so it can't be paged by changing its address",
     lambda _, source: source.request is not None and source.request.settings.get("method") == "POST"
     and not PARTS["pages", source.pages.type].gives & {"one_file", "after_post"}),
    ("a field for a secret holds the name of a variable",
     lambda _, source: any(not re.fullmatch("[A-Z][A-Z0-9_]*", env)
                           for env in (*source.secret_headers.values(), *source.secret_parameters.values()))),
    ("a header is named like a secret, so it belongs in `secret_headers`",
     lambda _, source: any(map(credential, source.headers))),
    ("`partition_by` names something that isn't a parameter",
     lambda _, source: not set(source.partition_by) <= set(source.parameters)),
    ("a file that a person picked is read once, so it has no pages and no next time",
     lambda _, source: source.request is not None and source.request.type == "handle"
     and (source.pages.type != "single" or source.incremental is not None)),
]  # fmt: skip


def plan(root: Path, project: Project, name: str, given: Mapping[str, str] | None = None) -> Plan:
    """One partition of one source. Reads files of the project, and neither a secret nor the network."""
    if name not in project.sources:
        raise Refused(f"there is no source {name}")
    source, given = project.sources[name], dict(given or {})
    if given.keys() != source.parameters.keys():
        raise Refused(f"{name} takes {sorted(source.parameters)}, and was given {sorted(given)}")
    filled = {}
    for key, parameter in source.parameters.items():
        try:
            filled[key] = parameter.read(given[key])
        except ValueError as exc:
            raise Refused(f"{name}: {key}: {exc}") from None
    limits, endpoint = catalogued(root, project, name)
    levels = [("built in", BUILT_IN), ("ingest.crawl", Settings(**project.ingest.crawl.model_dump())),
              ("defaults", project.defaults)]  # fmt: skip
    if source.profile is not None:
        if source.profile not in project.profiles:
            raise Refused(f"{name}: there is no profile {source.profile}")
        levels.append((f"profiles.{source.profile}", project.profiles[source.profile]))
    own = Settings(**{field: getattr(source, field) for field in Settings.model_fields})
    settings, origins = joined([*levels, ("catalog", limits), (f"sources.{name}", own)])
    if settings.hosts is None:
        settings, origins = (
            settings.model_copy(update={"hosts": frozenset()}),
            {**origins, "hosts": ["nowhere"]},
        )
    source = source if source.request else source.model_copy(update={"request": _template(name, endpoint)})
    parts = _parts(name, project, source, settings)
    return Plan(
        project=project.name, source=name, parameters=filled, settings=settings, origins=origins,
        partition={key: filled[key] for key in source.partition_by}, format=source.format, headers=source.headers,
        secret_headers=source.secret_headers, secret_parameters=source.secret_parameters, paid=source.paid,
        parts=parts, engine=ENGINE,
    )  # fmt: skip


def _template(name: str, endpoint: str | None) -> Choice:
    if endpoint is None:
        raise Refused(f"{name}: neither its `request` nor its catalog entry says where it is")
    return Choice(type="template", settings={"url": endpoint})


def _parts(name: str, project: Project, source: Source, settings: Settings) -> dict[str, dict[str, Any]]:
    """Every part there is for this source, if together they make sense."""
    gives = {source.format} | ({"kept"} if settings.keep == "bytes" else set())
    found: dict[str, tuple[Registered, Any]] = {}
    for kind in ("request", "pages", "incremental", "completion"):
        if (choice := getattr(source, kind)) is not None:
            found[kind] = chosen(kind, choice)
            gives |= found[kind][0].gives
    for kind, (held, _) in found.items():
        if lacking := held.needs - gives:
            raise Refused(
                f"{name}: {kind}.{held.name} needs {sorted(lacking)}, and this source has {sorted(gives)}"
            )
    for why, breaks in RULES:
        if breaks(settings, source):
            raise Refused(f"{name}: {why}")
    _address(name, found["request"][1], settings)
    if source.discovery is not None:
        found["discovery"] = chosen("discovery", source.discovery)
        _no_circle(name, project)
    return {
        kind: {"type": held.name, "version": held.version, "settings": made.model_dump(mode="json", by_alias=True)}
        for kind, (held, made) in found.items()
    }  # fmt: skip


def _address(name: str, request: Any, settings: Settings) -> None:
    url = urlsplit(getattr(request, "url", "") or "")
    if url.netloc and url.hostname not in (settings.hosts or ()):
        raise Refused(f"{name}: {url.hostname} is not in `hosts`")
    if "@" in url.netloc or any(credential(key) for key, _ in parse_qsl(url.query)):
        raise Refused(f"{name}: the address carries a credential. Name its variable in `secret_parameters`")


def _no_circle(name: str, project: Project) -> None:
    """A source that gives another its parameters must exist, be kept, and not wait for that other."""
    seen = [name]
    while (choice := project.sources[seen[-1]].discovery) is not None:
        before = choice.settings.get("source")
        if before not in project.sources:
            raise Refused(f"{seen[-1]}: its list comes from {before}, which isn't a source")
        if project.sources[before].format != "json":
            raise Refused(f"{seen[-1]}: its list comes from {before}, which isn't JSON")
        if before in seen:
            raise Refused(f"{' needs '.join([*seen, before])}")
        seen.append(before)
