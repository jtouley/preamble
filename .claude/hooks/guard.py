#!/usr/bin/env python3
"""PreToolUse guard for Bash: refuse the git commands every jtouley/repo-standard repo forbids.

Refuses: skipping hooks (--no-verify, -n on commit, core.hooksPath overrides), force-pushes, and pushes to main or
master. Prose rules in AGENTS.md get forgotten; a hook doesn't. From jtouley/repo-standard: edit it there.
Exit code 2 blocks the call and shows stderr to the agent.
"""

from __future__ import annotations

import json
import re
import shlex
import sys

PROTECTED = {"main", "master"}


def _split_commands(command: str) -> list[list[str]]:
    """Split a shell line on ;, &&, || and | into token lists. Unparseable input is returned whole."""
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|")
        lexer.whitespace_split = True
        tokens = list(lexer)
    except ValueError:
        return [command.split()]
    commands: list[list[str]] = [[]]
    for token in tokens:
        if token and set(token) <= set(";&|"):
            commands.append([])
        else:
            commands[-1].append(token)
    return [c for c in commands if c]


def _git_args(tokens: list[str]) -> tuple[list[str], list[str]] | None:
    """For a git command, return (global options, subcommand and its args); None for anything else."""
    if not tokens or tokens[0].rsplit("/", 1)[-1] != "git":
        return None
    i, globals_ = 1, []
    while i < len(tokens) and tokens[i].startswith("-"):
        globals_.append(tokens[i])
        if tokens[i] in {"-c", "-C"} and i + 1 < len(tokens):
            globals_.append(tokens[i + 1])
            i += 1
        i += 1
    return globals_, tokens[i:]


def _skips_hooks(globals_: list[str], sub: str, args: list[str]) -> bool:
    if any(re.match(r"core\.hooks[pP]ath=", g) for g in globals_):
        return True
    return "--no-verify" in args or (sub == "commit" and "-n" in args)


def _force_push(args: list[str]) -> bool:
    return any(a in {"-f", "--force"} or a.startswith(("--force-with-lease", "+")) for a in args)


def _pushes_to_protected(args: list[str]) -> bool:
    # git push <remote> <refspec>...: the destination is the part after the last ':'.
    targets = [a.split(":")[-1].removeprefix("refs/heads/") for a in args if not a.startswith("-")]
    return any(t in PROTECTED for t in targets[1:])


def _check_git(globals_: list[str], rest: list[str]) -> str | None:
    sub, args = (rest[0], rest[1:]) if rest else ("", [])
    if _skips_hooks(globals_, sub, args):
        return "skipping the hooks (--no-verify, core.hooksPath) moves their failure onto the PR; fix what they report"
    if sub != "push":
        return None
    if _force_push(args):
        return "force-pushing rewrites history that reviews and CI runs are tied to; merge main instead"
    if _pushes_to_protected(args):
        return "every change lands through a pull request; push a branch and open one"
    return None


def reason(command: str) -> str | None:
    """Why this shell line is refused, or None to let it run."""
    for tokens in _split_commands(command):
        parsed = _git_args(tokens)
        why = _check_git(*parsed) if parsed else None
        if why:
            return why
    return None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0
    command = (payload.get("tool_input") or {}).get("command") or ""
    why = reason(command)
    if why:
        print(f"Blocked by .claude/hooks/guard.py: {why}.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
