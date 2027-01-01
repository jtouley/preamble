---
name: fix-round
description: The one fix round on a pull request, run by its builder after the review round is posted. Use as `/fix-round <PR number>`.
---

# Fix round

The one fix round for a pull request, run by its builder once the review round is posted (AGENTS.md, "How
changes land"). The goal: every posted finding gets an answer, and the PR ends green. You probably wrote the
change, so read each finding where the reviewer posted it, on the PR, and judge it against the code as it is, not
as you meant it.

From jtouley/repo-standard; edit it there, not in this repo.

## Done means

- Every finding is either fixed in the PR (name the commit) or answered on the PR as a nit, with one line saying
  why it's left. No follow-up issues.
- The PR's head commit has a green "CI result".

## Scope

The findings from `/code-review` and the area review are the scope. A review or comment posted later is handled
the same way, in the same PR, without a second review round, so don't review your own fixes as one.

## Steps

1. Read every review and comment on the PR (`gh pr view <n> --comments`, and the review threads).
2. For each finding, before changing anything: reproduce it, or show it doesn't hold, from the code on the PR's
   head. A finding that doesn't hold gets a reply with the evidence, not a change.
3. Fix the ones that hold, one commit per finding or per small group, through the hooks. Each commit message names
   the finding it answers.
4. Reply on the PR to each finding: the commit that fixed it, or why it's a nit.
5. Push, wait for "CI result", and fix a red run with a new commit.

## While fixing

- AGENTS.md's boundaries hold here as everywhere: merge main rather than rebasing, never force-push, never
  `--no-verify`.
- Apply the skills in AGENTS.md's table that match the files you touch, as criteria only; never run their scripts.
  `/simplify` is optional inside this round.
- Don't approve or merge the PR. Someone who didn't answer the findings checks that they were answered.
