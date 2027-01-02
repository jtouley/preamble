# preamble

Preamble collects files from configured sources and records where each file came from.

It is meant for five projects by one maintainer that each download other people's data with their own code. Those five
downloaders disagree, and a mistake has to be found and fixed in each: one of them accepts a file that arrived cut short.

**Nothing here collects anything for real yet.** This repository holds a proposal to replace the five downloaders with one
shared program, a small prototype of it, and the experiments behind it. It stays a proposal until the maintainer accepts it.

## What you can do

- Read [the proposal](docs/adr/0001-acquisition-architecture.md). It starts with two examples: a new project that is added by
  writing a short settings file, and a file that was wrongly turned away and is accepted later without downloading it again.
- See [how six tools and three of the projects' own downloaders behaved](docs/research/spike-results.md) when a download
  was cut short, a key had to stay secret, or a publisher said "slow down".
- Run the same experiments on your own machine. They use made-up files and never contact a real publisher.

## Start

You need [uv](https://docs.astral.sh/uv/) (it installs Python 3.13 if needed), Git, `make` and `openssl`. Only Linux has
been tried.

```bash
git clone https://github.com/jtouley/preamble.git
cd preamble
make install
uv run python -m spikes.run pooch_get --probe truncated --probe oversize --probe key_on_redirect
```

The last command installs one tool in an environment of its own, asks it three of the 24 questions and prints an answer
to each.

## Example

```text
pooch_get        truncated          pass         reported failure, kept nothing
pooch_get        oversize           fail         reported success; the publisher sent 64 of 64 MiB, limit 8
pooch_get        key_on_redirect    fail         1 requests to the other host, 1 with the key
```

Pooch noticed that a file had arrived incomplete. It has no size limit to set, so it took all 64 MiB of a file that
should have been stopped at 8. It also sent an API key on to a second host when the first one redirected it there.

## What it won't do

- **Collect files.** Not yet. Until it does, each project keeps its own downloader.
- **Decide whether the data is right.** It will say what was downloaded, when, from where and under which rules.
  Checking the contents is [Covenant](https://github.com/jtouley/covenant)'s job.
- **Get around a publisher.** A site that says no, or asks for a slower pace, is obeyed.

## Who made it, and getting help

Jason Touleyrou ([jtouley](https://github.com/jtouley)) made it and maintains it alone.

- **Something isn't working, or you'd like something added:** open an
  [issue](https://github.com/jtouley/preamble/issues/new/choose).
- **A security problem:** report it privately, as [SECURITY.md](SECURITY.md) describes.

---

## For developers

- **What is proposed, and why:** [docs/adr/](docs/adr/), with [the spec](docs/adr/0001-acquisition-architecture-spec.md)
- **The study behind it:** [build or adopt](docs/research/build-vs-adopt.md), [landscape](docs/research/landscape.md),
  [evaluation matrix](docs/research/evaluation-matrix.md), [measured results](docs/research/spike-results.md)
- **The experiments:** [spikes/README.md](spikes/README.md), and [the prototype](spikes/factory/README.md)
- **Commands, tests and conventions:** [CONTRIBUTING.md](CONTRIBUTING.md)
- **Working on it with a coding agent:** [AGENTS.md](AGENTS.md)

[![OpenSSF
Scorecard](https://api.scorecard.dev/projects/github.com/jtouley/preamble/badge)](https://scorecard.dev/viewer/?uri=github.com/jtouley/preamble)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![CI](https://github.com/jtouley/preamble/actions/workflows/ci.yml/badge.svg)](https://github.com/jtouley/preamble/actions/workflows/ci.yml)

### Run it locally

```bash
make install   # uv sync
make hooks     # the pre-commit hooks, once per checkout
make check     # all CI hooks and tests
```

### Licence and security

- **Code:** [Apache-2.0](LICENSE).
- **Security:** report vulnerabilities privately, as [SECURITY.md](SECURITY.md) describes.
