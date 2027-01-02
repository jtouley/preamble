# The prototype behind ADR 0001

A small engine, built to be measured and not to be used yet. Once the [ADR](../../docs/adr/0001-acquisition-architecture.md) is accepted, it moves into the
package [part by part](../../docs/adr/0001-prototype-to-package.md), and each part has to pass the same checks there.

## Run it

From the repository root, on Linux, with [uv](https://docs.astral.sh/uv/). Everything but the last runs offline, in about a minute each:

```bash
export PYTHONPATH=.
uv run --locked --script spikes/factory/run.py           # configuration, parts, secrets, archives, expiry
uv run --locked --script spikes/factory/runners.py       # who owns a run: SQLite, and a Postgres that it starts itself
uv run --locked --script spikes/factory/formats.py       # the six schemas and their examples
uv run --locked --script spikes/boundary/run.py          # the five traces, with the real Covenant
SPIKE_PROJECTS=<folder> uv run --locked --script spikes/boundary/quantflux.py   # needs a checkout of QuantFlux in it
HF_TOKEN=<token> uv run --locked --script spikes/factory/live_hub.py            # Hugging Face itself, about 10 minutes
```

- **They write `spikes/results/`.** With `--check` the first two and `boundary/run.py` compare their verdicts instead. CI does that.
- **Postgres:** `runners.py` looks for a local installation of it, and says `not run` when there is none.
- **`live_hub.py`** makes private datasets named `preamble-spike-…` in the token's account, with made-up data, and deletes each when its group is done. It touches no other. A name on its
  command line (`jobs`, `shares`, `money`, `numbers`) runs one group.

## See a plan

```bash
uv run --no-project --with httpcore2==2.18.4,protego==0.7.0,pydantic==2.14.4,pyyaml==6.0.5 \
  python -m spikes.factory.child plan gauges --project spikes/factory/projects/rivers --set as_of=2027-01-02
```

It prints each value with the line that it came from, and asks nobody.

## What is where

| File | What it does |
|---|---|
| [model.py](model.py) | Configuration, the rules for joining levels, the plan |
| [parts.py](parts.py) | The six interfaces and the built-in parts |
| [work.py](work.py) | The engine: leases, turns, requests, payments, receipts, expiry |
| [state.py](state.py), [hub.py](hub.py) | The one atomic operation, in SQLite, Postgres and a Hugging Face dataset |
| [secret.py](secret.py), [unpack.py](unpack.py) | Finding a key in an answer, and opening an archive with limits |
| [cli.py](cli.py) | The command line |
| [projects/](projects/) | `rivers` is the sixth project, in YAML alone. `rivers-history` adds one part. `trials` and `edges` are there to break things |
| [formats.py](formats.py), [schemas/](schemas/), [fixtures/](fixtures/) | The six documents |
| [../boundary/](../boundary/) | The project's bridge, and Covenant behind it |

What was seen is in [spike-results.md](../../docs/research/spike-results.md#the-prototype-of-the-design).
