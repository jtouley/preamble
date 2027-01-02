# The experiments

Each script here tries one tool, or one kind of library, on made-up files. Nothing contacts a publisher. One script talks to
Hugging Face, and only when it's started by hand: [factory/live_hub.py](factory/live_hub.py). Nothing in
`src/` may import from here. What they measured is in [results/](results/), and what it means is in
[docs/research/spike-results.md](../docs/research/spike-results.md).

## Run them

From the repository root, on Linux, with uv, `openssl`, `strace` and Python 3.11 or later:

```bash
python3 -m spikes.run                      # every tool, about 8 minutes
python3 -m spikes.run scrapy_spider        # one tool
python3 -m spikes.run scrapy_spider --probe truncated --keep /tmp/seen   # one question; what it did is kept there

export PYTHONPATH=.
uv run --locked --script spikes/composed/factory.py    # what configuration alone can do
uv run --locked --script spikes/handoff/run.py         # receipts handed to the real Covenant
uv run --locked --script spikes/remote/run.py          # runs on machines that are wiped
uv run --locked --script spikes/real_sources.py        # the projects' real sources as configuration
uv run --locked --script spikes/control/run.py         # schedules from one file, and a control plane that plugs in
python3 -m spikes.census.count check                   # every code file of the projects, moves or stays
python3 -m spikes.extraction                           # how much of its project each ingestion file brings along
for s in spikes/libraries/[a-z]*.py; do uv run --locked --script "$s"; done

# the prototype behind ADR 0001 has a page of its own: factory/README.md

python3 -m spikes.report                   # write the measured tables into docs/
```

**A run without `--probe` overwrites that tool's file in `results/`** with your machine's times, and then `make check` says
that the documents are out of date. `git checkout spikes/results` puts the published ones back.

Some need something from outside:

- **Bento** is a Go program. Build 1.22.0 as [candidates/bento.http.py](candidates/bento.http.py) says, and put its path
  in `SPIKE_BENTO`. Without it, each question is answered "unsupported", and that
  replaces the published answers too.
- **real_sources.py**, **control/run.py**, **census** and **extraction.py** need a folder with checkouts of the four public projects and
  Covenant in `SPIKE_PROJECTS`, at the commits in `results/census.json`.
- **libraries/spend.py** needs a checkout of wine-registry in `WINE_REGISTRY_CHECKOUT`, because the package leaves its
  own configuration out.

## How a tool is judged

- [common/publisher.py](common/publisher.py) is a local server that plays every publisher: one that cuts a file short,
  one that says "wait two seconds", one that redirects to a stranger.
- [common/offline.py](common/offline.py) sends made-up names such as `health.example` to that server and refuses every
  other connection made through Python's `socket` module. The names get addresses that look public, except one, which
  leads to 10.0.0.5. It can't stop a program that isn't Python, so Bento is given the local server's address directly.
- [common/probes.py](common/probes.py) holds the 24 questions. Each answer comes from the files left behind, the
  server's log and the list of connections, and never from what the tool says about itself.
- [candidates/](candidates/) has one script for each tool. It uses the tool's own settings, and adds nothing for what
  the tool lacks.

`✓` passed, `✗` failed, `–` the tool has no such operation, `·` not asked.

## What is shared with the five projects

Only the shapes: one JSON document per company (QuantFlux), a CSV and a paged feed (Health), a shop's numbered pages
(Coffee), an API that wants a key and charges for a call (Wine Registry), and a ZIP that a person picks (a private project).
Every value is invented. The baselines install public code at a pinned commit: the fetchers of Health, Coffee and
Covenant, which is asked because QuantFlux uses it, and Wine Registry's client for paid calls.
