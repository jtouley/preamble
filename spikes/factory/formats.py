# /// script
# requires-python = "==3.13.*"
# dependencies = ["httpcore2==2.18.4", "protego==0.7.0", "pydantic==2.14.4", "pyyaml==6.0.5", "jsonschema==4.26.0"]
# ///
"""The six documents that others may rely on, as JSON Schemas: `PYTHONPATH=. uv run --locked --script spikes/factory/formats.py`.

    project      preamble.yaml                      the project writes, Preamble reads
    receipt      what was fetched                   Preamble writes, consumers read
    evaluation   what a consumer made of it         the project's bridge writes, the project and a control plane read
    offer        what there is to run and to choose Preamble writes, a control plane reads
    choices      what a person chose                a control plane writes, Preamble reads
    run          one change of one job              Preamble writes, a control plane reads

A version is one number. Within it, a document that tells (receipt, evaluation, offer, run) may gain fields, and its
reader passes over what it doesn't know. One that orders (project, choices) is refused when it holds a word that the
reader doesn't know, since it may be the word that says stop. `--write` writes the schemas; without it they are compared.
"""

import json
import os
import subprocess
import sys
from datetime import datetime
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, Any, Literal

import yaml
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, TypeAdapter, model_validator

from spikes.common.replay import Replay
from spikes.factory.model import Limits, Project, Settings
from spikes.factory.parts import Strict

HERE = Path(__file__).parent
SCHEMAS, FIXTURES = HERE / "schemas", HERE / "fixtures"
RESULTS = HERE.parent / "results" / "formats.json"
Sha = Annotated[str, Field(pattern="^[0-9a-f]{64}$")]
Partition = dict[str, str]


class Telling(BaseModel):
    """May gain fields within its version."""

    model_config = ConfigDict(extra="allow", frozen=True)


class Follows(Telling):
    """A request to fetch a lost part again. It isn't a document of its own: the project gives it to `run`, and it
    stands in the job, its lines and its receipt. A consumer's no is not among the reasons."""

    request: str = Field(
        min_length=1, description="The project's own number for it. The same twice counts once"
    )
    receipt: str = Field(description="The receipt that names the lost part")
    evaluation: str | None = Field(default=None, description="The evaluation that found it, where one did")
    reason: Literal["part_missing", "part_corrupt"]
    authorized_by: str = Field(
        min_length=1, description="A rule of the project or the role of a person, and no name"
    )


class Part(Telling):
    ordinal: int = Field(ge=1)
    url: str = Field(description="As asked, without our key")
    served_from: str | None = Field(description="Host and path of the last redirect, without its query")
    sha256: Sha
    sent_sha256: Sha | None = Field(
        description="Set only where our key was taken out: the checksum of what was sent"
    )
    byte_length: int = Field(ge=0)
    media_type: str
    retrieved_at: AwareDatetime
    object_ref: str | None = Field(
        pattern="^objects/[0-9a-f]{64}$", description="Null where no copy may be kept"
    )
    robots: Literal["obeyed", "unreadable", "not asked for"]
    marks: dict[str, str] = Field(description="The publisher's own: ETag, Last-Modified")


class Range(Telling):
    since: Any
    until: Any


class Completion(Telling):
    by: str
    part_count: int = Field(ge=1)


class Receipt(Telling):
    """Exists only for a read that is whole. It's never changed, and outlives its files."""

    version: Literal[1]
    receipt_id: str
    project: str
    source: str
    partition: Partition = Field(
        description="What the files are about, such as a company and a day. Not when they were fetched"
    )
    run: str
    job: str
    plan_digest: Sha
    engine: str
    source_revision: Sha = Field(
        description="Over the checksums of the parts in order: the same content has the same"
    )
    acquired_at: AwareDatetime
    expires_at: AwareDatetime | None
    keep: Literal["bytes", "fingerprint"]
    stays: Literal["anywhere", "machine"]
    deletion: Literal["ours", "every_copy"] = Field(
        description="`every_copy`: a consumer that keeps one has to delete it too when `expires_at` has come"
    )
    range: Range | None
    completion: Completion
    follows: Follows | None
    choice: str | None
    parts: list[Part] = Field(min_length=1)

    @model_validator(mode="after")
    def whole(self) -> "Receipt":
        if [p.ordinal for p in self.parts] != list(range(1, self.completion.part_count + 1)):
            raise ValueError("the parts aren't the ones that were counted")
        if any((p.object_ref is None) != (self.keep == "fingerprint") for p in self.parts):
            raise ValueError("a file where none may be kept, or none where there should be one")
        return self


class Evaluation(Telling):
    """One consumer's answer about one receipt, under one binding and one contract. Written once for its key."""

    version: Literal[1]
    evaluation_id: Sha = Field(
        description="Over consumer, receipt, binding_revision, contract_revision and load_key"
    )
    consumer: str
    receipt: str
    binding_revision: Sha
    contract_revision: Sha
    load_key: str
    asked: Literal["load", "delete"]
    outcome: Literal["accepted", "rejected", "unavailable", "deleted", "kept"]
    assurance: Literal["received", "loaded", "validated"] | None = Field(
        description="received: the bytes are the receipt's. loaded: the consumer took them. validated: it judged every value"
    )
    reason: str | None = Field(
        pattern="^[a-z_]+$", description="From a list, and never the consumer's own words"
    )
    accepted_version: str | None
    evaluated_at: AwareDatetime

    @model_validator(mode="after")
    def fits(self) -> "Evaluation":
        if (self.outcome in ("deleted", "kept")) != (self.asked == "delete"):
            raise ValueError("that is no answer to what was asked")
        if (self.outcome == "accepted") != (self.accepted_version is not None):
            raise ValueError("an accepted version belongs to `accepted`, and to nothing else")
        if self.outcome in ("rejected", "unavailable") and self.reason is None:
            raise ValueError("a no has a reason")
        if self.assurance in ("loaded", "validated") and self.outcome != "accepted":
            raise ValueError("what wasn't taken wasn't loaded")
        return self


class Offered(Telling):
    parameters: dict[str, Any]
    paid: bool
    limits: dict[str, Any] = Field(description="The limits in effect. A choice can tighten them")


class Offer(Telling):
    version: Literal[1]
    project: str
    sources: dict[str, Offered]
    choice: dict[str, Any] = Field(
        description="The JSON Schema of one choice, so that a page can draw its form"
    )


class Chosen(Strict):
    id: str = Field(min_length=1)
    paused: bool = False
    limits: Limits = Limits()  # type: ignore[valid-type]


class Choices(Strict):
    version: Literal[1]
    sources: dict[str, Chosen]


class Run(Telling):
    version: Literal[1]
    job: str
    run: str
    source: str
    partition: Partition
    plan_digest: Sha
    state: Literal["running", "waiting", "succeeded", "failed", "denied", "cancelled"]
    reason: str | None = Field(pattern="^[a-z_]+$")
    attempt: int = Field(ge=1)
    at: AwareDatetime
    lease_until: AwareDatetime | None = Field(
        description="A `running` line past this moment is a run that died"
    )
    follows: Follows | None
    receipt: str | None


FORMATS: dict[str, Any] = {
    "project": Project, "receipt": Receipt, "evaluation": Evaluation, "offer": Offer, "choices": Choices, "run": Run,
}  # fmt: skip


MOMENT = r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?(Z|[+-]\d\d:\d\d)$"  # with its zone
# What JSON Schema can't say, so that every reader has to check it beside the schema. Each stands in the schema file too.
BEYOND = {
    "receipt": "`parts` holds `completion.part_count` parts, and their `ordinal` counts 1, 2, 3 in order"
}


def _when(given: dict[str, Any], then: dict[str, Any]) -> dict[str, Any]:
    return {"if": {"properties": given}, "then": {"properties": then}}


# Rules between two fields, in the schema files as well, so that a reader in another language has them too.
ONE, SOME, NONE = {"const": "accepted"}, {"type": "string"}, {"type": "null"}
BETWEEN: dict[str, list[dict[str, Any]]] = {
    "receipt": [
        _when({"keep": {"const": "fingerprint"}}, {"parts": {"items": {"properties": {"object_ref": NONE}}}}),
        _when({"keep": {"const": "bytes"}}, {"parts": {"items": {"properties": {"object_ref": SOME}}}}),
    ],
    "evaluation": [
        _when({"asked": {"const": "delete"}}, {"outcome": {"enum": ["deleted", "kept"]}}),
        _when({"asked": {"const": "load"}}, {"outcome": {"enum": ["accepted", "rejected", "unavailable"]}}),
        {"if": {"properties": {"outcome": ONE}}, "then": {"properties": {"accepted_version": SOME}},
         "else": {"properties": {"accepted_version": NONE, "assurance": {"enum": ["received", None]}}}},
        _when({"outcome": {"enum": ["rejected", "unavailable"]}}, {"reason": SOME}),
    ],
}  # fmt: skip


def _with_times(said: Any) -> Any:
    """Many readers pass over `format` unless they're told not to. So a time has a pattern too."""
    if isinstance(said, list):
        return [_with_times(one) for one in said]
    if not isinstance(said, dict):
        return said
    made = {key: _with_times(value) for key, value in said.items()}
    return made | ({"pattern": MOMENT} if said.get("format") == "date-time" else {})


def schema(name: str) -> dict[str, Any]:
    made = _with_times(TypeAdapter(FORMATS[name]).json_schema())
    if name in BETWEEN:
        made["allOf"] = BETWEEN[name]
    if name in BEYOND:
        made["$comment"] = f"A reader also checks: {BEYOND[name]}."
    if name == "project":  # a part's settings stand beside its type, and each part has its own
        made["$defs"]["Choice"] = {
            "type": "object",
            "properties": {"type": {"type": "string"}},
            "required": ["type"],
        }
    return {"$schema": "https://json-schema.org/draft/2020-12/schema", "$id": f"preamble/{name}/v1", **made}


def offer(root: Path, project: Project) -> dict[str, Any]:
    """What a control plane may show, without reading Preamble's code or the project's files."""
    from spikes.factory.model import BUILT_IN, LIMITS, catalogued, joined

    sources = {}
    for name, source in project.sources.items():
        levels = [("built in", BUILT_IN), ("defaults", project.defaults)]
        levels += [("profile", project.profiles[source.profile])] if source.profile else []
        own = Settings(**{field: getattr(source, field) for field in Settings.model_fields})
        made, _ = joined([*levels, ("catalog", catalogued(root, project, name)[0]), ("source", own)])
        limits = {k: v for k, v in made.model_dump(mode="json").items() if k in LIMITS and v is not None}
        limits["hosts"] = sorted(limits.get("hosts", []))
        sources[name] = {"parameters": {k: p.model_dump() for k, p in source.parameters.items()}, "paid": source.paid is not None, "limits": limits}  # fmt: skip
    return {"version": 1, "project": project.name, "sources": sources, "choice": Chosen.model_json_schema()}


def problems(name: str, said: Any) -> tuple[str | None, str | None]:
    """What the schema file says of a document, as any reader would use it, and what Preamble's own model says."""
    from jsonschema import Draft202012Validator, FormatChecker
    from pydantic import ValidationError

    checker = FormatChecker()

    @checker.checks("date-time", raises=ValueError)
    def moment(value: Any) -> bool:
        return not isinstance(value, str) or datetime.fromisoformat(value).tzinfo is not None

    held = json.loads((SCHEMAS / f"{name}.v1.json").read_text())
    Draft202012Validator.check_schema(held)
    found = next(iter(Draft202012Validator(held, format_checker=checker).iter_errors(said)), None)
    try:
        FORMATS[name].model_validate(said)
        own = None
    except ValidationError as exc:
        own = exc.errors()[0]["msg"]
    return (found.message[:120] if found else None), own


def read_by_another(check: Any) -> None:
    """The same examples, read by the bridge, which has the schema files and no code of Preamble's."""
    from spikes.boundary.handover import Unresolved, checked

    wrong, alone = [], []
    for name in ("receipt", "evaluation", "offer", "run"):
        for path in sorted((FIXTURES / name).glob("*/*")):
            said = json.loads(path.read_text())
            try:
                took = bool(checked(name, said))
            except Unresolved:
                took = False
            good = path.parent.name == "valid"
            wrong += [path.stem] if took != good else []
            alone += [name] if not good and problems(name, said)[0] is None else []
    check("read_by_another", "Does a second reader, with the schema files and the rule beside them, tell every example apart as Preamble does?",
          not wrong, f"wrong: {wrong or 'none'}")  # fmt: skip
    check("beyond_named", "Is every rule that the schema files can't hold written down?",
          set(alone) == set(BEYOND), f"{len(alone)} examples need one, all in {sorted(set(alone))}")  # fmt: skip


def made_by_it(check: Any) -> None:
    """What the engine writes, held against the schema files, and what it does with choices that it can't read."""
    rivers = HERE / "projects" / "rivers"
    with TemporaryDirectory() as held:
        replay = Replay(Path(held)).add(rivers / "fixtures").start(Path(held))
        os.environ |= {"RIVERS_CONTACT": "rivers admin@example.com"}

        def call(*given: str) -> tuple[int, list[Any]]:
            done = subprocess.run([sys.executable, "-m", "spikes.factory.child", *given, "--project", str(rivers), "--disk", held], capture_output=True, text=True, check=False)  # noqa: S603 # fmt: skip
            return done.returncode, [json.loads(line) for line in (done.stdout or done.stderr).splitlines()]

        gauges = ("run", "gauges", "--set", "as_of=2027-01-02")
        choices = Path(held) / "choices.json"

        def choose(said: Any, run: str) -> tuple[int, Any, int]:
            before = len(replay.log)
            choices.write_text(json.dumps(said))
            code, got = call(*gauges, "--run", run, "--choices", str(choices))
            return code, got[-1], len(replay.log) - before

        new_word = {"version": 1, "sources": {"gauges": {"id": "41", "stop_after": 1}}}
        first = choose(new_word, "a")
        good = choose(
            {"version": 1, "sources": {"gauges": {"id": "42", "limits": {"requests_per_second": 4}}}}, "b"
        )
        later = choose(new_word, "c")
        offered, lines = call("offer")[1], call("runs")[1]
    wrong = [
        p
        for name, docs in (("receipt", [good[1]]), ("offer", offered), ("run", lines))
        for d in docs
        for p in problems(name, d)
        if p
    ]
    check("made_by_it", "Do the receipt, the lines and the offer that the engine writes fit the schema files?", not wrong and len(lines) >= 4,
          f"1 receipt, {len(lines)} lines and 1 offer; wrong: {wrong}")  # fmt: skip
    check("choices_unreadable", "Choices hold a word that the engine doesn't know. Is it passed over?",
          (first[0], first[1]["reason"], first[2], later[0], later[1].get("choice")) == (75, "choices_unreadable", 0, 0, "42"),
          "no: without earlier ones nobody is asked, and with them the last good ones stand")  # fmt: skip


def told_apart(name: str, check: Any) -> list[dict[str, Any]]:
    """Each example of one format, by the schema file alone and by Preamble's own model."""
    rows = []
    for path in sorted((FIXTURES / name).glob("*/*")):
        by_schema, by_model = problems(name, yaml.safe_load(path.read_text()))
        good = path.parent.name == "valid"
        right = (by_model is None and by_schema is None) if good else by_model is not None
        rows.append(
            {
                "format": name,
                "fixture": path.stem,
                "valid": good,
                "right": right,
                "schema": by_schema,
                "model": by_model,
            }
        )
    good_ones = sum(row["valid"] for row in rows)
    caught = sum(not row["valid"] and row["schema"] is not None for row in rows)
    check(f"fixtures_{name}", f"Are the valid and invalid examples of `{name}` told apart?", len(rows) >= 3 and all(r["right"] for r in rows),
          f"{good_ones} valid, {len(rows) - good_ones} invalid, of which the schema file alone catches {caught}")  # fmt: skip
    return rows


def main(write: bool) -> int:
    checks = []

    def check(name: str, question: str, ok: bool, why: str) -> None:
        checks.append({"name": name, "question": question, "verdict": "pass" if ok else "fail", "why": why})
        print(f"{name:28} {'pass' if ok else 'fail':5} {why}")

    SCHEMAS.mkdir(exist_ok=True)
    made = {name: json.dumps(schema(name), indent=1, sort_keys=True) + "\n" for name in FORMATS}
    if write:
        for name, text in made.items():
            (SCHEMAS / f"{name}.v1.json").write_text(text)
    same = [name for name, text in made.items() if (SCHEMAS / f"{name}.v1.json").read_text() == text]
    check(
        "schemas_current",
        "Are the schema files the ones that the code makes?",
        len(same) == len(FORMATS),
        f"{len(same)} of {len(FORMATS)}",
    )
    table = [row for name in FORMATS for row in told_apart(name, check)]
    read_by_another(check)
    made_by_it(check)
    packages = {name: version(name) for name in ("pydantic", "jsonschema")}
    if write:
        RESULTS.write_text(
            json.dumps({"packages": packages, "checks": checks, "fixtures": table}, indent=1) + "\n"
        )
    return int(any(c["verdict"] == "fail" for c in checks))


if __name__ == "__main__":
    sys.exit(main("--write" in sys.argv))
