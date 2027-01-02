"""What each platform would be told, made from one file, and the same facts read from where the projects state them now."""

import ast
import json
import re
from pathlib import Path
from typing import Any

import yaml

Facts = dict[str, Any]


def jobs(said: Facts) -> dict[str, Facts]:
    return {name: said["defaults"] | own for name, own in said["jobs"].items()}


def cloud_run(said: Facts) -> dict[str, Facts]:
    """Terraform's jobs, schedule and grants, and the settings that Coffee keeps in Python."""
    made: dict[str, Facts] = {"jobs": {}, "schedule": {}, "grants": {}, "code": {}}
    for name, job in jobs(said).items():
        place = {key: job[key] for key in ("exit", "memory", "retries")}
        made["jobs"][name] = place | {"args": ["crawl", "--connector", job["reads"]]}
        retry = job.get("retry_as", name)
        if retry != name:
            small = {"memory": said["defaults"]["memory"]}
            made["jobs"][retry] = place | small | {"args": [retry, "--connector", job["reads"]]}
        times = job["times"]
        made["schedule"] |= {name: [name, times["first"]], f"{name}-resume": [name, times["resume"]]}
        made["schedule"][retry if retry != name else f"{name}-retry"] = [retry, times["retry"]]
        _, hour, _, _, day = times["first"].split()
        source = said["sources"][job["reads"]]
        made["code"][job["reads"]] = {
            "weekday": int(day) - 1, "hour": int(hour), "rps": source.get("per_second"),
            "pause": source.get("pause_after_challenge_s", 0), "dedicated": job["exit"] != "default",
        }  # fmt: skip
    made["grants"] = dict.fromkeys(made["jobs"], True)
    return made


def days(cron: str) -> set[str]:
    """`17-23` in the day field, one line for each day, which is how Health writes it."""
    minute, hour, day, *rest = cron.split()
    first, _, last = day.partition("-")
    each = map(str, range(int(first), int(last) + 1)) if last else [day]
    return {" ".join([minute, hour, one, *rest]) for one in each}


def group(name: str | Facts | None) -> str | None:
    """A turn's name as GitHub writes it. `{source}` is the entry of the matrix, and `{ref}` the branch. A name for the
    schedule and another for the rest becomes a condition."""
    if isinstance(name, dict):
        return f"${{{{ github.event_name == 'schedule' && '{name['schedule']}' || '{name['other']}' }}}}"
    if name is None:
        return None
    return re.sub(
        r"\{(\w+)\}", lambda m: f"${{{{ {'github' if m[1] == 'ref' else 'matrix'}.{m[1]} }}}}", name
    )


def github(said: Facts) -> dict[str, Facts]:
    return {
        name: {
            "times": set().union(*map(days, job["times"].values())), "options": set(job["options"]),
            "own_turn": group(job["own_turn"]), "lock": set(map(group, job["lock"])), "cuts_short": False,
            "stop_after_min": job["stop_after_min"],
        }
        for name, job in jobs(said).items()
    }  # fmt: skip


def health_today(health: Path, names: list[str]) -> dict[str, Facts]:
    found = {}
    for name in names:
        # YAML 1.1 reads the key `on` as true.
        held = yaml.safe_load((health / ".github/workflows" / f"{name}.yml").read_text())
        starts, run = held[True], list(held["jobs"].values())
        own, turns = held.get("concurrency"), [job["concurrency"] for job in run if "concurrency" in job]
        found[name] = {
            "times": {line["cron"] for line in starts["schedule"]},
            "options": set((starts.get("workflow_dispatch") or {}).get("inputs", {})),
            "own_turn": own and own["group"],
            "lock": {turn["group"] for turn in turns},
            "cuts_short": any(turn["cancel-in-progress"] for turn in [*turns, *([own] if own else [])]),
            "stop_after_min": max(job["timeout-minutes"] for job in run),
        }
    return found


def coffee_today(coffee: Path) -> dict[str, Facts]:
    terraform = (coffee / "src/terraform/ingestion.tf").read_text()
    found = {
        name: {"exit": out, "memory": memory, "retries": int(retries), "args": json.loads(args)}
        for name, args, out, memory, retries in re.findall(
            r'^\s*"(crawl-[\w-]+)"\s*= \{ command.*?args = (\[.*?\]), egress = "(\w+)".*?memory = "(\w+)", retries = (\d)',
            terraform, re.MULTILINE,
        )
        if name != "crawl-shopify-default-egress"  # an experiment's job, which nothing schedules
    }  # fmt: skip
    times = re.findall(
        r'^\s*"(crawl-[\w-]+)"\s*= \{ job = "([\w-]+)", cron = "(.*?)"', terraform, re.MULTILINE
    )
    grants = (
        (coffee / "src/terraform/admin_control.tf")
        .read_text()
        .split("admin_jobs = toset([")[1]
        .split("])")[0]
    )
    return {
        "jobs": found, "schedule": {name: [runs, cron] for name, runs, cron in times},
        "grants": dict.fromkeys(re.findall(r'"(crawl-[\w-]+)"', grants), True),
        "code": connectors(coffee / "src/coffeedata"),
    }  # fmt: skip


def connectors(package: Path) -> Facts:
    numbers = {
        node.targets[0].id: node.value.value
        for node in ast.parse((package / "ratelimit.py").read_text()).body
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and isinstance(node.value, ast.Constant)
    }  # fmt: skip
    code = {}
    for node in ast.walk(ast.parse((package / "connectors.py").read_text())):
        if isinstance(node, ast.Call) and ast.unparse(node.func) == "Connector":
            name, day, hour = (ast.literal_eval(arg) for arg in node.args)
            given = {
                k.arg: numbers[k.value.id] if isinstance(k.value, ast.Name) else ast.literal_eval(k.value)
                for k in node.keywords
            }
            code[name] = {
                "weekday": day, "hour": hour, "rps": given.get("rps"), "pause": given.get("challenge_pause", 0),
                "dedicated": given.get("egress") == "dedicated",
            }  # fmt: skip
    return code
