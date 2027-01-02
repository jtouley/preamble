"""Writes the measured tables into the research documents: `python3 -m spikes.report`, or `--check` to compare.

A table in docs/ that stands between `<!-- spikes:NAME -->` and `<!-- /spikes:NAME -->` comes from the files
in spikes/results/ and is never edited by hand.
"""

import json
import random
import re
import sys
from fnmatch import fnmatch
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent
DOCS = HERE.parent / "docs"
NAMES = {
    "covenant_get": "Covenant", "health_get": "Health", "coffee_get": "Coffee", "composed": "Composed",
    "scrapy_spider": "Scrapy", "airbyte_manifest": "Airbyte CDK", "dlt_rest": "dlt", "singer_tap": "Singer SDK",
    "pooch_get": "Pooch", "bento": "Bento",
}  # fmt: skip
PROJECTS = {
    "health": "Health", "coffee": "Coffee", "covenant": "Covenant", "wine": "Wine Registry", "quantflux": "QuantFlux",
}  # fmt: skip
SIGNS = {"pass": "✓", "fail": "✗", "unsupported": "–", "not run": "·", "blocked": "⊘"}


def read(name: str) -> dict[str, Any]:
    return dict(json.loads((HERE / "results" / f"{name}.json").read_text()))


def table(head: list[str], rows: list[list[str]]) -> str:
    lines = [head, ["---"] * len(head), *rows]
    return "\n".join("| " + " | ".join(cell.replace("|", "\\|") for cell in line) + " |" for line in lines)


def grid(results: dict[str, dict[str, Any]]) -> str:
    """Every question against every candidate."""
    from .common.probes import PROBES

    rows, area = [], ""
    for probe in PROBES:
        if probe.area != area:
            area = probe.area
            rows.append([f"**{area}**", *[""] * len(results)])
        rows.append([probe.question, *(SIGNS[r["probes"][probe.name]["verdict"]] for r in results.values())])
    counts = [sum(p["verdict"] == "pass" for p in r["probes"].values()) for r in results.values()]
    rows.append(["**Passed, of 24**", *map(str, counts)])
    return table(["", *(NAMES[name] for name in results)], rows)


def causes(results: dict[str, dict[str, Any]]) -> str:
    """What was seen for each question that a candidate did not pass."""
    return "\n\n".join(
        f"**{NAMES[name]}**\n\n"
        + "\n".join(
            f"- `{probe}`: {said['why']}"
            for probe, said in result["probes"].items()
            if said["verdict"] == "fail"
        )
        for name, result in results.items()
        if any(said["verdict"] == "fail" for said in result["probes"].values())
    )


def cost(results: dict[str, dict[str, Any]]) -> str:
    """One small file and the 100 MiB file: time, peak memory, and what was installed."""
    rows = []
    for name, result in results.items():
        small, large = result["probes"]["csv_bytes"], result["probes"]["large"]
        measured = [
            f"{said['seconds']:.1f} s, {said['peak_mib']} MiB"
            if said["verdict"] == "pass"
            else "not kept whole"
            for said in (small, large)
        ]
        rows.append(
            [
                NAMES[name],
                str(len(result["packages"]) or "1 program"),
                f"{result['installed_mib']:.0f} MiB",
                *measured,
            ]
        )
    return table(["", "Packages", "Installed", "13 KB file", "100 MiB file"], rows)


def checks(said: list[dict[str, str]]) -> str:
    return table(
        ["Question", "", "What was seen"], [[c["question"], SIGNS[c["verdict"]], c["why"]] for c in said]
    )


def handoff() -> str:
    """Each question against the three ways into Covenant."""
    answers: dict[str, dict[str, str]] = {}
    for said in read("handoff")["scenarios"]:
        route = said["name"].partition("[")[2].rstrip("]")
        answers.setdefault(said["question"], {})[route] = SIGNS[said["verdict"]]
    ways = ("load", "land", "proposed")
    rows = [[q, *(got[way] for way in ways)] for q, got in answers.items() if set(ways) <= set(got)]
    rows.append([f"**Passed, of {len(rows)}**", *(str(sum(r[n] == "✓" for r in rows)) for n in (1, 2, 3))])
    return table(["Question", "`ingest.load`", "`Landing` and `reparse`", "`load_fetches`, proposed"], rows)


def handoff_other() -> str:
    return checks([c for c in read("handoff")["scenarios"] if not c["name"].endswith("]")])


def library(*names: str) -> str:
    """Each check against each library of one topic."""
    said = [c for name in names for c in read(f"lib_{name}")["checks"] if c["verdict"] != "n/a"]
    columns = list(dict.fromkeys(c["library"] for c in said))
    found = {(c["check"], c["library"]): SIGNS[c["verdict"]] for c in said}
    rows = [
        [check.replace("_", " "), *(found.get((check, column), "·") for column in columns)]
        for check in dict.fromkeys(c["check"] for c in said)
    ]
    return table(["", *columns], rows)


def spend() -> str:
    said = [c for c in read("lib_spend")["checks"] if c["verdict"] != "n/a"]
    return checks([{**c, "question": c["check"].split(" ", 1)[1]} for c in said])


def scorecard() -> str:
    """The judgements in spikes/scores.json, 0 to 3 each, and their weighted total out of 100."""
    held = json.loads((HERE / "scores.json").read_text())
    weights = list(held["weights"].values())

    def total(scores: list[int]) -> int:
        return round(sum(weight * score / 3 for weight, score in zip(weights, scores, strict=True)))

    ranked = sorted(held["scores"].items(), key=lambda item: -total(item[1]))
    head = ["", "**Total**", *(f"{name} ({weight})" for name, weight in held["weights"].items())]
    return table(head, [[NAMES[name], f"**{total(s)}**", *map(str, s)] for name, s in ranked])


def weighing(draws: int = 5000) -> str:
    """Where each candidate comes when every weight is drawn between a third and three times its own."""
    held = json.loads((HERE / "scores.json").read_text())
    weights, scores = list(held["weights"].values()), held["scores"]
    places: dict[str, list[int]] = {name: [] for name in scores}
    draw = random.Random(1)  # noqa: S311 - the same draws each time, and nothing secret
    for _ in range(draws):
        drawn = [weight * 3 ** draw.uniform(-1, 1) for weight in weights]
        total = {name: sum(w * s for w, s in zip(drawn, said, strict=True)) for name, said in scores.items()}
        for place, name in enumerate(sorted(total, key=lambda name: -total[name]), 1):
            places[name].append(place)
    ranked = sorted(places.items(), key=lambda item: sum(item[1]))
    rows = []
    for name, got in ranked:
        usual = max(set(got), key=got.count)
        rows.append([NAMES[name], f"{usual} ({got.count(usual) / draws:.0%})", f"{min(got)} to {max(got)}"])
    return table(["", "Most frequent place", "Places seen"], rows)


def real() -> str:
    """What the projects' real sources need, and how many of them configuration alone can say."""
    held = read("real_sources")
    projects = {name: said for name, said in held.items() if "kinds" in said}
    kinds = list(dict.fromkeys(kind for said in projects.values() for kind in said["kinds"]))
    fits = [k for k in kinds if k.startswith(("one file", "pages"))]
    rows = [["**Fit**", *(f"**{said['fits']} of {said['sources']}**" for said in projects.values())]]
    for name, group in (("Fits", fits), ("Doesn't", [k for k in kinds if k not in fits])):
        rows += [
            [f"{name}: {kind}", *(str(said["kinds"].get(kind, "")) for said in projects.values())]
            for kind in group
        ]
    return table(["", *projects], rows)


def moving() -> str:
    """The lines of each project's code that would move, by the part of Preamble that they become."""
    held = read("census")
    totals = {
        part: sum(said["parts"].get(part, 0) for said in held.values())
        for said in held.values()
        for part in said["parts"]
    }
    rows = [
        [part.capitalize(), *(f"{said['parts'].get(part, 0):,}" for said in held.values()), f"{total:,}"]
        for part, total in sorted(totals.items(), key=lambda item: -item[1])
        if part != "control"
    ]
    control = [said["parts"].get("control", 0) for said in held.values()]
    ingestion = [said["lines"]["moves"] - n for said, n in zip(held.values(), control, strict=True)]
    stays = [said["lines"]["stays"] for said in held.values()]
    for name, lines in (
        ("**To Preamble**", ingestion),
        ("**To a control plane**", control),
        ("**Stays**", stays),
    ):
        rows.append([name, *(f"{n:,}" for n in lines), f"{sum(lines):,}"])
    return table(["Lines of code", *(PROJECTS[name] for name in held), "All"], rows)


def words() -> str:
    """The words of the specification, and how many needs of each project they answer."""
    needs = json.loads((HERE / "census" / "needs.json").read_text())
    rows = []
    for group, said in json.loads((HERE / "census" / "words.json").read_text()).items():
        rows.append([f"**{group}**", *[""] * (len(needs) + 1)])
        for word, meaning in said.items():
            uses = [len(project.get(word, [])) for project in needs.values()]
            rows.append([f"`{word}`", meaning, *(str(n or "") for n in uses)])
    return table(["Word", "What it says", *(PROJECTS[name] for name in needs)], rows)


def live() -> list[dict[str, str]]:
    return [check for group in read("live_hub")["groups"].values() for check in group["checks"]]


def named(said: dict[str, Any]) -> list[dict[str, str]]:
    """The checks that a decision rests on. A name that fits none is a mistake here, and not a pass."""
    found = []
    for name in said["checks"]:
        file, _, pattern = name.partition(":")
        held = live() if file == "live_hub" else read(file)["checks"]
        got = [c for c in held if fnmatch(c["name"], pattern) and c["name"] not in said.get("except", [])]
        assert got, f"{name} names no check"
        found += got
    return found


def evidence() -> str:
    """Each decision and what its experiments said. The outcome is counted here, so it can't be written more kindly."""
    rows = []
    for said in json.loads((HERE / "evidence.json").read_text()):
        if why := said.get("not run"):
            rows.append([said["decision"], "", "", f"**Not run:** {why}"])
            continue
        found = named(said)
        passed = sum(c["verdict"] == "pass" for c in found)
        words = [f"{passed} of {len(found)} passed"] if passed else []
        words += [
            f"**{c['verdict'].capitalize().replace('Fail', 'Failed')}:** {c['why']}"
            for c in found
            if c["verdict"] != "pass"
        ]
        rows.append(
            [
                said["decision"],
                f"`{said['run']}`",
                f"`{said['fixture']}`" if "/" in said["fixture"] else said["fixture"],
                ". ".join(words),
            ]
        )
    return table(["Decision", "Run", "Fixture", "What was seen"], rows)


def regressions() -> str:
    """What went wrong on the way, and the checks that would see it again."""
    rows = [
        [said["fault"], said["seen"], ", ".join(f"`{c}`" for c in said["checks"])]
        for said in json.loads((HERE / "regressions.json").read_text())
    ]
    return table(["Fault", "Found", "Caught by"], rows)


def illegal() -> str:
    said = [r for r in read("acceptance")["illegal"] if r["refused"]]
    return table(["Together", "Refused, because"], [[r["what"], r["why"].replace("\n", " ")] for r in said])


def runners() -> str:
    """One set of experiments on three kinds of shared state."""
    rows: dict[str, dict[str, str]] = {}
    for check in [*read("runners")["checks"], *live()]:
        rows.setdefault(check["question"], {})[check.get("on", "hub")] = SIGNS[check["verdict"]]
    shared = [
        [q, *(got.get(on, "·") for on in ("sqlite", "postgres", "hub"))]
        for q, got in rows.items()
        if "sqlite" in got
    ]
    return table(["Question", "SQLite", "Postgres 16", "Hugging Face, live"], shared)


def hub() -> str:
    ran = {c["name"] for c in read("runners")["checks"]}
    return checks([c for c in live() if c["name"] not in ran])


def hub_numbers() -> str:
    names = {
        "commit_one_note_s": "Commit of one note", "commit_50_notes_s": "Commit of 50 notes", "commit_5_MB_file_s": "Commit of a 5 MB file",
        "commit_50_MB_file_s": "Commit of a 50 MB file", "look_at_head_s": "Ask whether anything changed", "read_one_note_s": "Read one note",
        "four_writers": "16 changes to one note, by 4 writers at once", "squash_s": "Squash the history", "purge_s": "Delete a file for good",
    }  # fmt: skip
    rows = []
    for name, value in read("live_hub")["groups"]["numbers"]["numbers"].items():
        if name == "four_writers":
            value = {**value["each_s"]}
        shown = (
            f"{value['median']:g} ({value['min']:g} to {value['max']:g}, of {value['n']})"
            if isinstance(value, dict)
            else f"{value:g}"
        )
        rows.append([names[name], shown])
    return table(["On the real Hub", "Seconds"], rows)


def trace() -> str:
    rows = []
    for n, step in enumerate(read("boundary")["trace"], 1):
        answer = " ".join(filter(None, (step["outcome"], f"({step['reason']})" if step.get("reason") else f"({step['assurance']})" if step.get("assurance") else "")))  # fmt: skip
        rows.append(
            [
                str(n),
                step["step"],
                str(step["requests"]),
                answer,
                str(step["loads"]),
                ", ".join(step["gaps"]) or "none",
            ]
        )
    return table(["", "What happens", "Requests", "Evaluation", "Loads in Covenant", "Gaps"], rows)


def names() -> str:
    """December's file before and after the contract was corrected, each name cut to what tells it apart."""
    short = [
        [what, *(v if len(v) < 24 else v[:8] + "…" for v in said)]
        for what, said in read("boundary")["names"].items()
    ]
    return table(
        ["December's file", "Rejected", "Accepted"],
        [[*row[:2], "the same" if row[1] == row[2] else f"**{row[2]}**"] for row in short],
    )


def quantflux_words() -> str:
    rows = [
        [f"`{w['word']}`", w["file"], w["where"], w["here"]]
        for w in read("quantflux")["words"]
        if w["where"] != "stays in Covenant"
    ]
    stays = ", ".join(
        f"`{w['word']}`" for w in read("quantflux")["words"] if w["where"] == "stays in Covenant"
    )
    return table(["Word", "File", "", "In Preamble"], [*rows, [stays, "both", "stays in Covenant", ""]])


def tables() -> dict[str, str]:
    results = {name: read(name) for name in NAMES}
    return {
        "grid": grid(results), "causes": causes(results), "cost": cost(results),
        "factory": checks(read("factory")["checks"]), "handoff": handoff(), "handoff-other": handoff_other(),
        "transport": library("transport_httpx2", "transport_others"), "retry": library("retry"),
        "limits": library("limits_shared"), "config": library("config"), "plugins": library("plugins"),
        "robots": library("robots"), "spend": spend(), "scorecard": scorecard(), "real": real(), "weighing": weighing(),
        "storage": library("storage"), "descriptor": library("descriptor"), "archives": library("archives"),
        "moving": moving(), "words": words(), "control": checks(read("control")["checks"]), "remote": checks(read("remote")["checks"]),
        "evidence": evidence(), "acceptance": checks(read("acceptance")["checks"]), "illegal": illegal(), "regressions": regressions(), "runners": runners(), "hub": hub(),
        "hub-numbers": hub_numbers(), "formats": checks(read("formats")["checks"]), "trace": trace(), "names": names(), "boundary": checks(read("boundary")["checks"]),
        "quantflux": checks(read("quantflux")["checks"]), "quantflux-words": quantflux_words(),
    }  # fmt: skip


def filled(text: str, made: dict[str, str]) -> str:
    for name, body in made.items():
        marks = re.compile(rf"(<!-- spikes:{name} -->\n).*?(<!-- /spikes:{name} -->)", re.DOTALL)
        text = marks.sub(lambda m, body=body: f"{m[1]}\n{body}\n\n{m[2]}", text)
    return text


def main() -> int:
    made, stale = tables(), list[str]()
    for path in sorted(DOCS.rglob("*.md")):
        text = path.read_text()
        if (new := filled(text, made)) != text:
            stale.append(path.name)
            if "--check" not in sys.argv:
                path.write_text(new)
    print(f"{'out of date' if '--check' in sys.argv else 'written'}: {', '.join(stale) or 'none'}")
    return int("--check" in sys.argv and bool(stale))


if __name__ == "__main__":
    sys.exit(main())
