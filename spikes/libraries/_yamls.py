"""Three YAML readers on the things a hand-written catalog gets wrong, or an attacker sends."""

import multiprocessing
import time
from typing import Any

import strictyaml
import yaml
from ruamel.yaml import YAML

from spikes.libraries._report import Report

WORDS = "a: no\nb: on\nc: 2026-01-01\nd: 010\n"
LAUGHS = "a0: &a0 [x,x,x,x,x,x,x,x,x]\n" + "".join(
    f"a{n}: &a{n} [{','.join([f'*a{n - 1}'] * 9)}]\n" for n in range(1, 10))  # fmt: skip
CATALOG = "sources:\n  - id: a\n    interval_s: 1\n  - id: b\n    interval_s: soon\n"
LOADERS = {
    "PyYAML safe_load": yaml.safe_load,
    "ruamel.yaml (round trip)": lambda text: YAML().load(text),
    "strictyaml (no schema)": lambda text: strictyaml.load(text).data,
}


def outcome(load: Any, text: str) -> tuple[Any, Exception | None]:
    try:
        return load(text), None
    except BaseException as exc:  # noqa: BLE001 - RecursionError counts too
        return None, exc


def leaves(node: Any, seen: dict[int, int]) -> int:
    """How many values a walk over the loaded object would visit, without walking them all."""
    if not isinstance(node, list | dict):
        return 1
    if id(node) not in seen:
        values = node.values() if isinstance(node, dict) else node
        seen[id(node)] = sum(leaves(v, seen) for v in values)
    return seen[id(node)]


def laughs(load: Any, queue: Any) -> None:
    start = time.perf_counter()
    got, error = outcome(load, LAUGHS)
    seconds = time.perf_counter() - start
    queue.put((type(error).__name__ if error else None, seconds, 0 if error else leaves(got, {})))


def line_of_value(library: str) -> int | None:
    """The 1-based line of sources[1].interval_s, by whatever the library offers."""
    if library.startswith("PyYAML"):
        node = yaml.compose(CATALOG).value[0][1].value[1]
        return next(v.start_mark.line + 1 for k, v in node.value if k.value == "interval_s")
    if library.startswith("ruamel"):
        return YAML().load(CATALOG)["sources"][1].lc.value("interval_s")[0] + 1
    return strictyaml.load(CATALOG)["sources"][1]["interval_s"].start_line


def checks(report: Report) -> None:
    for library, load in LOADERS.items():
        _, dup = outcome(load, "url: https://a.example\nurl: https://b.example\n")
        report.add(library, "duplicate_keys_refused", dup is not None,
                   type(dup).__name__ if dup else "the second value silently won")  # fmt: skip
        words, _ = outcome(load, WORDS)
        kept = dict(words) == {"a": "no", "b": "on", "c": "2026-01-01", "d": "010"}
        report.add(library, "no_on_dates_stay_strings", kept, str(dict(words)))
        got, error = outcome(load, "a: &x [1]\nb: *x\n")
        report.add(library, "anchors", None, f"refused ({type(error).__name__})" if error
                   else "resolved")  # fmt: skip
        context = multiprocessing.get_context("fork")
        queue = context.Queue()
        child = context.Process(target=laughs, args=(load, queue))
        child.start()
        refused, seconds, size = queue.get(timeout=20)
        child.join()
        report.add(library, "billion_laughs_refused", refused is not None,
                   f"refused: {refused}" if refused else f"loaded in {seconds:.3f} s; a copy or a "
                   f"dump of it would visit {size:,} values", size)  # fmt: skip
        _, deep = outcome(load, "- " * 5000 + "x")  # 10 kB of block style, which every reader allows
        report.add(library, "deep_nesting_is_a_yaml_error", deep is not None
                   and not isinstance(deep, RecursionError), type(deep).__name__)  # fmt: skip
        _, broken = outcome(load, "a: 1\nb: [1, 2\nc: 3\n")
        report.add(library, "syntax_error_has_a_line", "line " in str(broken),
                   " ".join(str(broken).split())[:160])  # fmt: skip
        line = line_of_value(library)
        how = {"PyYAML": "compose() and walk the nodes", "ruamel": ".lc on the loaded map",
               "strictyaml": ".start_line on the value"}[library.split()[0].split(".")[0]]  # fmt: skip
        report.add(library, "line_of_a_value", line == 5, f"{how}; line {line}, truth 5", line)
