# Working in this repo

Playbook governs shared workflows and wins on conflict. Read `rules/AGENTS.md` in the private jtouley/playbook
repository via an attached checkout or `gh api repos/jtouley/playbook/contents/rules/AGENTS.md -H 'Accept: application/vnd.github.raw'`.
If unavailable, report it and continue local checks. Defer merges until the agreement is available.

preamble: Preamble collects files from configured sources and records where each file came from.

Its users are the maintainer's own projects (Health, Coffee, QuantFlux, Wine Registry and a private one), which each fetch
files with code of their own today. They need bytes kept exactly as sent, a publisher's rules obeyed, and a record a
later reader can check. The README is for a reader who doesn't program; docs/adr/ and docs/research/ are for developers.

**Status: Phase 0.** src/preamble/ is an empty package. Production code waits for the maintainer's answer on
docs/adr/0001-acquisition-architecture.md.

## Commands

Run from the repo root. Python 3.13, managed with [uv](https://docs.astral.sh/uv/). `make help` lists them all.

| Command | What it does |
|---|---|
| `make install` | `uv sync` |
| `make hooks` | Install the pre-commit hooks; once per checkout |
| `make check` | Run all CI hooks and tests |
| `make fmt` | Fix lint findings and format the code |

## Test ownership

- Extend the existing feature tests before adding a file.
- Put tests under `tests/<feature>/`. Keep regressions beside the behavior they protect.
- Never import another test module.
- Put shared builders in `tests/support/` and fixtures in the narrowest shared `conftest.py`.
- Parametrize cases that exercise the same behavior.
- Remove obsolete or redundant cases when behavior changes.

Keep collection offline because pytest imports modules before selecting tests. Mark live cases with
`@pytest.mark.network`. Use `make test` to skip live cases while running `smoke` and `slow` tests.
Plain `uv run pytest` includes live tests. Use `uv run pytest -m network` for live tests alone.

## Boundaries

<!-- standard:boundaries:start (from jtouley/repo-standard; `audit.py --fix-blocks` rewrites this block, don't edit it here) -->
These hold in every repo that follows jtouley/repo-standard:

- **Never `--no-verify`, never force-push, never push to main.** `.claude/hooks/guard.py` refuses all three.
  Merge main into a PR branch instead of rebasing it: its reviews and CI runs are tied to its commits.
- **No secrets, data dumps or generated output in git.** The gitleaks and large-file hooks catch most of it.
- **Pin what runs in CI.** Every action by full commit SHA with its tag in a comment, every workflow with
  `permissions:` at the top, every checkout with `persist-credentials: false`. Renovate bumps the pins.
- **Outside skills are criteria, not code.** Read a skill's files before first use; never run its scripts,
  installers or agent workflows, and never commit it to the repo.
- **The maintainer's decisions are dated where they're recorded,** so a later reader knows what is policy and
  what was a guess.
<!-- standard:boundaries:end -->

This repo's own:

- **Only the maintainer merges.** An agent never approves or merges its own work here.
- **One action isn't pinned.** `reviews.yml` follows jtouley/shared-ci's main, which the maintainer owns, so that the
  check is the same in every repo.
- **Three audit findings stay, with a reason.** `wf-pins` is the action above. The `how-changes-land` block and the `fix-round`
  skill say "no follow-up issues" and know no `Reviews` check. The shared workflow says otherwise, and it wins.
- **No request to a real publisher** from a test or a spike. `spikes/common/offline.py` keeps an experiment off the
  network; live access stays off until the transport's safeguards are tested.
- **The five projects and Covenant are read only from here.** Changing one is work for a pull request in that repo.
  jtouley/covenant#44 stays open until the projects have moved: refer to it, never with a closing keyword.
- **Only the maintainer chooses** the package name on PyPI, visibility, and whether ADR 0001 is accepted. Chosen on
  1 January 2027: Apache-2.0, and the order of moving: Health, Coffee, Wine Registry, QuantFlux.

## Architecture map

- `src/preamble/`: the package. Empty until the architecture is accepted.
- `docs/adr/`: decisions, numbered and dated. `docs/research/`: the study behind 0001.
- `.github/workflows/`: `ci.yml` ends in "CI result", and `reviews.yml` sets `Reviews`. Main requires both.
- `spikes/`: experiments, each script with its own locked dependencies. Nothing in `src/` may import from it, and no
  experiment's dependency goes into `pyproject.toml`.
- `spikes/factory/` and `spikes/boundary/`: the prototype of the design, and its bridge to Covenant. `spikes/evidence.json` says
  which check each decision rests on. CI runs them again and compares the verdicts.
- `spikes/results/`: what the experiments measured. `python -m spikes.report` writes the tables in docs/ from
  it, and a test fails when they differ, so a table is never edited by hand.

## Hard rules

1. **A measured claim names its result file, and a claim that was only read says so.** The study is worth what this
   difference is worth.
2. **An experiment's judge looks from outside** (files, request log, connections), because a tool that loses data
   usually reports success.
3. **Preamble never reads a contract, and hands Covenant a receipt and its bytes and nothing else,** so either can
   change alone.

## Skills and how to use them

Outside skills are installed per session in `~/.claude/skills`, never committed. The ratings and sources are kept
in one place for every repo: jtouley/repo-standard, [SKILLS.md](https://github.com/jtouley/repo-standard/blob/main/SKILLS.md).
List here only the ones this repo uses. A reviewer may use one as criteria.

| Work | Skill (source) | For |
|---|---|---|
| Docs and README | good-readme ([adewale/good-readme](https://github.com/adewale/good-readme)) | `README.md`, `docs/`, `*.md` |
| Security | sharp-edges ([trailofbits/skills](https://github.com/trailofbits/skills)) | workflows, auth, network, anything that runs untrusted input |
| CI | github-actions-templates ([wshobson/agents](https://github.com/wshobson/agents)) | `.github/workflows/` |
