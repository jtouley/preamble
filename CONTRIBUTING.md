# Contributing

Thanks for looking. preamble has one maintainer, so a short issue before a large pull request saves you
time: it says whether the change fits.

## Setting up

You need [uv](https://docs.astral.sh/uv/) and Git.

```bash
git clone https://github.com/jtouley/preamble.git
cd preamble
make install   # uv sync
make hooks     # the pre-commit hooks, once per checkout
make check     # lint, type check, tests
```

## Requirements for every pull request

- **Tests** for every new feature and bug fix; coverage stays above the floor in `pyproject.toml`.
- **The hooks pass** on every commit; never `--no-verify`. CI runs the same hooks on every file.
- **A green "CI result"** on the pull request's head commit.
- **CHANGELOG.md** gets a line under "Unreleased" if users would notice the change.
- **No data, secrets or generated output** in the pull request.

## Review

Every pull request, the maintainer's included, gets one review round and one fix round before it merges
([AGENTS.md](AGENTS.md), "How changes land"). A pull request from someone else is reviewed by the maintainer.

## Reporting a security problem

Privately, as [SECURITY.md](SECURITY.md) describes; never in a public issue.
