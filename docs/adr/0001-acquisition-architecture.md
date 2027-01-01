# 0001. One codebase for ingestion

- **Status:** proposed. The maintainer has settled the purpose and nine questions, and hasn't yet accepted the whole. No
  production code is written until then.
- **Date:** 1 January 2027. Rewritten twice that day, each time after the maintainer corrected it
- **What exactly is built:** [the spec](0001-acquisition-architecture-spec.md)
- **Evidence:** [what would move](../research/landscape.md#everything-that-would-move),
  [measured results](../research/spike-results.md), [build or adopt](../research/build-vs-adopt.md),
  [evaluation matrix](../research/evaluation-matrix.md)
- **Related:** jtouley/covenant#44, which stays open

## Context

**The maintainer keeps several codebases that do the same job.** Health, Coffee, Wine Registry and QuantFlux each fetch other
people's files with code of their own, and so does a private project. Covenant had the same problem with transformation,
and solved it: one library, and the projects' copies deleted. Preamble is to do that for ingestion, without losing anything
the projects can do today (the maintainer, 1 January 2027).

**How much it is.** All 776 code and settings files of the four public projects and Covenant were listed by a script, and each
file, or each function in it, got one verdict (counted: `census`):

- **44,481 of 280,556 lines** fetch, crawl, schedule, store or report on fetching. They go to Preamble.
- **3,328 more** start, pause and pick. They belong to a control plane.

Earlier versions of this page said 6,800 and then 25,224, because the files were picked by hand. They missed Coffee's admin,
the schedules and the workflows.

**How much of it is the same.** Agents listed 552 separate needs in that code. 535 fit into 55 words of configuration. The other 17 are
mostly about reading rows, and stay. 45 of the words are needed by two projects or more.

## Decision

**Build one package for ingestion out of the projects' own code. Everything around it plugs in through small documents. When a
project has moved, its own copy is deleted.**

```text
  a project's catalog ──►  PREAMBLE  ──► receipt + files ──► Covenant
  (one fact, one place)    ingestion ◄──────── verdict ────── (or another consumer)
                            ▲     │
                    choices │     │ offer, runs
                            │     ▼
                         a control plane
                  (Coffee's admin, a file, or none)
```

1. **Configuration says it once.** A source is one block in the project's catalog, and a job another. Schedules, workflow files,
   Terraform's input and the list a page offers are made from them. Coffee's 6 jobs, 15 schedule lines, 6 permissions and 5 blocks of settings, and
   11 of Health's workflows, follow from such files exactly as they stand today (measured: `control`).
2. **Three plugs, each a document with a version.** Covenant gets a receipt and gives a verdict. A control plane reads the offer and
   the runs, and writes the choices. Each was swapped for another in a spike, with no change to Preamble (measured: `handoff`, `control`).
3. **The control plane is a program of its own.** It may live in another repository. Coffee's admin is the first, and keeps its page, sign-in and
   database. Preamble runs without one.
4. **Open all the way through.** Readers, lists, guards, crawlers, launchers, stores and alerts are extensions, and the built-in ones
   use the same interfaces. A project registers its own from its own package.
5. **One guarded way out.** Every request, by any reader or extension, passes the same check of host, address, robots.txt, terms, opt-out, pace
   and refusal. A layer, a choice or an extension can tighten a rule and never loosen it.
6. **Bytes, then note, then receipt.** What arrived is saved before the next request. A receipt exists only for a whole read. Where a publisher's terms
   forbid a copy, the receipt keeps the fingerprint.
7. **It runs where the projects run.** GitHub Actions, Hugging Face Spaces and a laptop with SQLite and private Hugging Face
   datasets. For Coffee also Google Cloud Run, through Terraform.

### What comes from where

| | Components |
|---|---|
| **From Health** | The factory, connections, scope rules, readers, crawls, browser reader, live reads, the shared record of refusals |
| **From Coffee** | Address guard, shop crawls, parked and resumed jobs, run records, guards, health of a crawl, alerts |
| **From Covenant** | Pace, checkpoints, periods, paging, the two readers, the store that it starts from |
| **From Wine Registry and QuantFlux** | The paid-call client and pinned files. The contact check, calendars and lateness |
| **Adopted** | Protego for robots.txt, pydantic, and PyYAML behind a loader that refuses a repeated key |
| **Written new** | The plan and its digest, the receipt, the three plugs, the generator, and what joins the parts |

No framework is adopted whole. None keeps every response as sent and enforces a publisher's limits
([why, for each](../research/build-vs-adopt.md#why-no-framework-whole)).

## How it gets there

Covenant's way, from the full list and not one example at a time:

1. **Build all of the spec,** in parts that each pass the side-by-side proof: connections and rules, configuration and receipts, runs and
   storage, jobs and generated files, readers, crawls, then browser, paid calls and live reads.
2. **Prove it on whole workflows before anything moves:** Health's weekly refresh, a Coffee crawl that is stopped and resumed, Wine Registry's paid
   calls, QuantFlux's daily prices. Old and new get the same recorded answers, and must do the same.
3. **Move:** Health, Coffee, Wine Registry, QuantFlux. One pull request in each, by someone who works in that repository.
4. **Delete** the project's old code after one full period. From then on its CI refuses code that fetches by itself. The list of
   exceptions can only get shorter. Covenant loses its fetcher last, when QuantFlux has moved.

## What follows from it

**Better:** a rule is fixed once. A source, a schedule or a platform is added in one place. Each project gets what only one has
now, such as Coffee's address guard or Health's memory of refusals.

**Worse:** it's a large move. Much of that code is tied to the rest of its project: Health's checkpoint is 230 lines, and importing it loads
17,317 more (counted: `extraction`). Until a project has moved there is one codebase more, not fewer. One maintainer owns code that security depends
on, as today.

**Risks:**

- The verdicts on the files come from reading, by agents, with spot checks. Some will turn out wrong when the code is cut. The
  totals are right to the line, and what they sum is a judgement.
- Two machines that read one publisher at the same moment break its pace (measured: `pace_machines`). Until they share a place for
  turns, one job at a time may read a publisher, as Health does it with GitHub's groups.
- Hugging Face and Postgres themselves weren't tried, only a folder behind Covenant's interface, and SQLite.
- The bridge to Covenant uses names that Covenant doesn't document as an interface, until its one new function exists.

## Departures from the original specification

The first specification asked for a job API and a worker, a `covenant.yaml`-shaped file and receipt-level pipelines. These change,
and each is listed so that none returns by accident:

| Original | Now | Open |
|---|---|---|
| `POST /v1/jobs` and a worker, then the API | A Python package that each platform runs. A separate control plane writes the choices | Deliberate, for one maintainer. The API can return when a second consumer needs it |
| QuantFlux's `covenant.yaml` shape | The `preamble.yaml` shape in the spec | No importer or equality check yet. Decide between a converter and a one-time check |
| Receipt-level `pipelines`, `needs` and `handoff.yaml` | `jobs: {reads: [...]}` and guards | Logical partition keys such as `as_of`, and how `contract_ref` resolves, are not yet specified |
| Follow-up request v1, and holding incremental gaps before expiry | Not in the spec | Not spiked. Spike before building it |

## Before building

These block production code. Each is a measurement or a rule, not a design change. A comment on the pull request, from the
maintainer on 1 January 2027, narrows the list to three groups, and keeps the full design. This list follows that comment.

1. **Freeze the formats, and record departures.** Freeze the v1 formats: Receipt, Evaluation, Offer, Choices, Runs, and the core
   `preamble.yaml`. Departures from the first specification are listed above, and the rest are decided before the freeze.
2. **Prove the runtime seams early,** before the Health and Coffee cutover:
   - **Hugging Face as the state store.** Nothing measured commit latency or concurrency for it. The spike used a local folder. Write a
     small spike with realistic per-page checkpoints, and say what lives in Hugging Face, Google Cloud, SQLite and the cache.
   - **Shared state across runners.** Two machines read at the same moment with a 0.00 s gap, and two data folders bought one paid item
     twice (`spike-results.md`). GitHub concurrency groups don't cover a Space's live read, or a Cloud Run job with a GitHub Actions
     fallback. Define the lock or limiter for each combination of hosts.
   - **Streaming.** `Part` in `spikes/handoff/handshake.py` reads every part into memory. The spec promises that a 100 MiB file streams.
     `Part` must give a verified path or a stream.
3. **Track the security fixes the spikes found.** Each of these is a rule that the spec must carry:
   - A ZIP member can state a false size with a matching checksum and be cut to that size with no error. Cap the bytes that are actually
     decompressed, and never trust the header's size.
   - A provider can echo a key in JSON-escaped form (`\/`), and it was saved to disk. Redact raw, URL-encoded and JSON-escaped forms of
     each secret, and don't keep an echoed error body by default.
   - The private project's upload must bound its expansion, purge temporary files on import and expiry, and write no payload content to a
     receipt or a log. These belong under `upload`, `keep` and `public_log`.

## Refused

- **A framework, or a small library written anew.** The first can't keep the rules. The second would leave the crawls, jobs and storage
  in every project.
- **Start with one Health CSV,** which this page proposed before. The maintainer told Covenant not to find gaps one project at a time, and
  it holds here too.
- **A control plane inside Preamble.** Only Coffee has one so far, and much of it is about coffee.
- **Hand files to Covenant through `load_file`.** A project that refuses files by hand refuses these too, and a receipt with three
  parts becomes three loads (measured: `handoff`).

## The maintainer's answers

Given on 1 January 2027.

1. **When robots.txt can't be read:** a setting, which Health and Coffee can use.
2. **One public function in Covenant:** yes, if a spike of it passes. It did. Adding it is work for a pull request there.
3. **Manifest and handshake:** with Covenant, and open to other devices.
4. **Licence:** the same as Covenant, Apache-2.0. Code that comes from Coffee and Wine Registry (MIT) or Health
   (Apache-2.0) keeps its notices.
5. **Order of moving:** Health, Coffee, Wine Registry, QuantFlux.
6. **Purpose:** the ingestion code of all the projects, made into one service that complements Covenant.
7. **Consolidation as Covenant did it,** and no regressions.
8. **The control plane** may be separate code, as long as it, Covenant and everything else stay plug and play and extensible.
9. **Platforms:** Hugging Face Spaces and SQLite for Health and others, Google Cloud with Terraform for Coffee.

## Still to answer

1. **Is this accepted, with its spec?**
2. **Two places where Coffee should get stricter.** The rule is no regressions, so these need a yes from the maintainer. A comment on
   the pull request reads them as yes, but that hasn't been confirmed here:
   - A crawl of one store started in the admin doesn't look at whether the store opted out. Preamble would refuse it.
   - When the list of paused stores can't be read, Coffee crawls them all. Preamble would use the last good list, and ask nobody if
     there is none.
3. **Build all of it first, or in waves?** The spec says build everything, then move. A review suggested three waves. A later
   comment on the pull request keeps build-everything-first, and the order Health, Coffee, Wine Registry, QuantFlux, because Health
   and Coffee put the real pressure up front. That comment isn't confirmed here, so it stays open.

## What would change this decision

- The first two projects don't end up with less ingestion code of their own: stop, and keep them apart.
- A whole workflow can't be reproduced from configuration and a few extensions: the words are wrong, and the spec goes back.
