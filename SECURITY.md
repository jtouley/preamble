# Security policy

## Reporting a vulnerability

Please don't describe a vulnerability in a public issue, pull request or discussion.

Report it privately through GitHub: on the repository's **Security** tab, choose **Report a vulnerability**
(<https://github.com/jtouley/preamble/security/advisories/new>). Include what is affected, the steps to
reproduce it and the impact you expect.

If the **Report a vulnerability** button is missing, open a public issue titled "Security contact request", with no
details, and the maintainer will set up a private channel.

You will get a first response within 14 days. The report and the fix are discussed privately, and the advisory
is published, with credit if you want it, once a fix is out.

## What to report

Nothing here runs in production yet. What counts today:

- **The experiments in `spikes/`:** a way for one to reach a real host, or to run code from a file it reads.
- **Workflow and token issues:** a GitHub Actions workflow that runs untrusted input, has more permissions than it
  needs, or exposes a secret or the OIDC token.

## Out of scope

- A weakness of a tool that the study tests. Report it to that tool's maintainers.
- Third-party services this project talks to. Report those to their owners.

## How changes are reviewed

This is a one-person project. There is no second maintainer to approve pull requests, and GitHub doesn't let an
author approve their own pull request, so `main` requires no approving review. OpenSSF Scorecard's Code-Review
and Branch-Protection checks therefore stay low. That score reflects the project honestly, and we don't work
around it with a second account or a bot approval.

What stands in for a human reviewer:

- **The git hooks run on every commit,** and a pull request merges only on a green "CI result".
- **Every change lands through a pull request,** the maintainer's included.
- **A recorded review round on every pull request:** an independent `/code-review` from a fresh agent with no
  context beyond the pull request number posts its findings on the pull request, and one fix round answers every
  finding before merge ([AGENTS.md](AGENTS.md), "How changes land").

## Supported versions

Only `main` is supported.
