"""What ingestion code do the projects have, and how much of its project does each file bring with it?

`SPIKE_PROJECTS=<folder of read-only checkouts> python -m spikes.extraction`. Nothing of theirs is run: this reads their
imports. A file whose own imports lead to little can move as it is. One that leads to most of its project has to be
split first. Where each file goes (`GOES`) is a proposal, made from reading the files. The lines are counted.
"""

import ast
import json
import os
import subprocess
from functools import cache
from pathlib import Path

PROJECTS = {
    "health": ("health-data-registry", "src", "health_data_registry"),
    "coffee": ("coffee-data-tracker", "src", "coffeedata"),
    "covenant": ("covenant", "src", "covenant"),
    "wine": ("wine-registry", "src", "wine_registry"),
    "quantflux": ("quantflux", "src", "quantflux_research"),
}
# part of Preamble: project: files. A name that ends in "?" holds other work too, which stays in the project.
GOES = {
    "Transport and address guard": {"health": ["fetch"], "coffee": ["netguard", "http?"], "covenant": ["lake.fetch"]},
    "Publisher's rules, pace, retry": {"health": ["access", "crawl?", "retries"], "coffee": ["ratelimit"]},
    "Checkpoints and saved state": {"health": ["checkpoint", "handoff?", "landing?"], "covenant": ["lake.checkpoint"]},
    "Jobs: what to read, resume, keep": {
        "health": ["ingest?"],
        "coffee": ["connectors?", "control?", "ingest?"],
        "covenant": ["lake.ingest?"],
        "quantflux": ["ingest?"],
    },
    "Configuration factory": {"health": ["source_config?", "adapters?", "adapters._types", "adapters.extensions?"]},
    "Readers of files and APIs": {
        "health": ["adapters.https_file?", "adapters.https_csv?", "adapters.odata?", "adapters.socrata?",
                   "adapters.archive", "doi_harvest?", "eutils_harvest?", "openalex_harvest?"],
        "covenant": ["adapters.file?", "adapters.json_api?", "adapters.periods"],
        "wine": ["enrichment.outside?", "enrichment.openfoodfacts?"],
    },
    "Crawlers": {
        "health": ["listing?", "site_crawl?", "sitemaps?", "crawl_jobs?", "editions?", "document_watch?"],
        "coffee": ["sitemap", "adapters.shopify?", "adapters.woocommerce?", "adapters.squarespace?",
                   "adapters.square_online?", "adapters.generic?", "importers?"],
    },
    "Browser reader": {"health": ["browser_fetch"]},
    "Paid calls": {"wine": ["enrichment.vivino?"]},
}  # fmt: skip


def checking(node: ast.stmt) -> bool:
    return isinstance(node, ast.If) and "TYPE_CHECKING" in ast.unparse(node.test)


class Package:
    def __init__(self, root: Path, name: str) -> None:
        self.name, self.files = name, {}
        for path in (root / name).rglob("*.py"):
            parts = path.relative_to(root).with_suffix("").parts
            self.files[".".join(parts[:-1] if parts[-1] == "__init__" else parts)] = path

    def lines(self, module: str) -> int:
        return len(self.files[module].read_text().splitlines())

    @cache  # noqa: B019 - one short run
    def imports(self, module: str) -> frozenset[str]:
        """Modules of its own package that are loaded with it. Those a function imports when called are left out."""
        here = module if self.files[module].name == "__init__.py" else module.rpartition(".")[0]
        found: set[str] = set()
        todo: list[ast.stmt] = list(ast.parse(self.files[module].read_text()).body)
        while todo:
            node = todo.pop()
            if isinstance(node, ast.If | ast.Try | ast.ClassDef) and not checking(node):
                todo += [child for child in ast.iter_child_nodes(node) if isinstance(child, ast.stmt)]
            elif isinstance(node, ast.Import):
                found |= {alias.name for alias in node.names}
            elif isinstance(node, ast.ImportFrom):
                base = (
                    ".".join(here.split(".")[: len(here.split(".")) - node.level + 1]) if node.level else ""
                )
                whole = ".".join(part for part in (base, node.module) if part)
                found |= {whole} | {f"{whole}.{alias.name}" for alias in node.names}
        return frozenset(name for name in found if name in self.files and name != module)

    def brings(self, module: str) -> set[str]:
        seen, todo = set(), [module]
        while todo:
            name = todo.pop()
            if name not in seen:
                seen.add(name)
                parents = [name.rsplit(".", n)[0] for n in range(1, name.count(".") + 1)]
                todo += [*self.imports(name), *parents]
        return seen - {module}


def main() -> None:
    base = Path(os.environ["SPIKE_PROJECTS"])
    packages, projects = {}, {}
    for project, (folder, source, name) in PROJECTS.items():
        packages[project] = Package(base / folder / source, name)
        git = ["git", "-C", str(base / folder), "rev-parse", "--short=7", "HEAD"]
        projects[project] = {"commit": subprocess.check_output(git, text=True).strip()}  # noqa: S603 - fixed words
    found = []
    for part, by_project in GOES.items():
        for project, names in by_project.items():
            package = packages[project]
            for name in names:
                module = f"{package.name}.{name.removesuffix('?')}"
                brought = package.brings(module)
                found.append({
                    "part": part, "project": project, "module": name.removesuffix("?"), "whole": not name.endswith("?"),
                    "lines": package.lines(module), "brings_files": len(brought),
                    "brings_lines": sum(map(package.lines, brought)),
                })  # fmt: skip
    for project, facts in projects.items():
        facts["lines"] = sum(line["lines"] for line in found if line["project"] == project)
    results = Path(__file__).parent / "results" / "extraction.json"
    results.write_text(json.dumps({"projects": projects, "modules": found}, indent=1) + "\n")
    for line in found:
        print(f"{line['part'][:30]:31}{line['project']:10}{line['module']:26}{'move' if line['whole'] else 'split':6}"
              f"{line['lines']:6} brings {line['brings_files']:3} files {line['brings_lines']:6} lines")  # fmt: skip
    print(projects, sum(line["lines"] for line in found))


if __name__ == "__main__":
    main()
