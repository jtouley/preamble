# 0001. One ingestion library, configured by each project

- **Status:** proposed. The maintainer has settled the purpose, the order of moving and the points listed [below](#the-maintainers-answers), and
  hasn't yet accepted this page. No production code is written until then.
- **Date:** 2 January 2027. It replaces the version of the day before, after the
  [review at 1ce7b5c](https://github.com/jtouley/preamble/pull/2#issuecomment-8297408474), which the maintainer made authoritative
- **What exactly is built:** [the spec](0001-acquisition-architecture-spec.md)
- **Related:** jtouley/covenant#44, which stays open

## The question

Can a project describe its ingestion once, run it safely on the infrastructure it already has, and give Covenant a result that can be
checked?

**Yes, in a prototype.** It did so on SQLite, on Postgres and on Hugging Face itself. It was never pointed at a real publisher, a paid API or Google
Cloud. What was seen, and what wasn't, is in [one table](#what-each-decision-rests-on).

## Two examples to judge it by

### A project that Preamble has never heard of

River levels: a paged JSON feed and a monthly bulk file. This is the larger half of what the project writes
([all of it](../../spikes/factory/projects/rivers/), 33 lines of YAML and no Python):

```yaml
defaults: {user_agent_env: RIVERS_CONTACT, max_bytes: 50000000}
profiles:
  open-data: {hosts: [levels.example, files.levels.example], requests_per_second: 5, quota_group: levels}
sources:
  gauges:
    profile: open-data
    format: json
    parameters: {as_of: {type: date}}
    partition_by: [as_of]
    pages: {type: offset, parameter: offset, size: 2, items: gauges}
    completion: {type: counted, total: total, items: gauges}
  readings:
    profile: open-data
    parameters: {month: {pattern: "[0-9]{4}-[0-9]{2}"}}
    partition_by: [month]
    completion: {type: sha256, is: 5a67d06c…}
```

Three pages and one file arrive as the publisher sent them. The engine doesn't know the project's name. A dry run shows the line behind
each value, and no secret:

```text
requests_per_second  5          from profiles.open-data: 5   over built in: 1, catalog: 10
max_bytes            50000000   from defaults: 50000000      over built in: 33554432
hosts                levels.example   from catalog           over profiles.open-data: files.levels.example, levels.example
```

Ask for 50 a second in the source, and nothing is sent: `requests_per_second: sources.gauges: 50.0 is looser than profiles.open-data: 5.0`.

**A kind of source that the words can't say** takes one registered part. The same publisher makes an export on request: ask, wait, fetch.
That part is [17 lines](../../spikes/factory/projects/rivers-history/export_job.py). It proposes requests and never gets a connection.

### Rejected, corrected, and replayed

A company's quarterly files go through the real Covenant, unchanged:

<!-- spikes:trace -->

|  | What happens | Requests | Evaluation | Loads in Covenant | Gaps |
| --- | --- | --- | --- | --- | --- |
| 1 | September is fetched, and its receipt delivered twice | 1 | accepted (validated) | 1 | none |
| 2 | September comes again with a field renamed | 1 | rejected (missing_field) | 1 | 2026-09-30 |
| 3 | December comes with the new name | 1 | rejected (missing_field) | 1 | 2026-09-30, 2026-12-31 |
| 4 | March comes with both names | 1 | accepted | 2 | 2026-09-30, 2026-12-31 |
| 5 | The contract is corrected, and December's same bytes evaluated | 0 | accepted (validated) | 3 | 2026-09-30 |
| 6 | September's second copy, under the corrected contract | 0 | accepted | 4 | none |
| 7 | The quarter to September 2027: its file is lost before it was handed over | 0 | unavailable (part_missing) | 4 | 2027-09-30 |
| 8 | The project asks once more for the lost part | 1 | accepted | 5 | none |
| 9 | Ninety-one days later, with the contract corrected too late | 0 | unavailable (receipt_expired) | 5 | 2027-06-30 |

<!-- /spikes:trace -->

Step 5 is the point of it. The contract was wrong and the bytes were right, so correcting the contract asks the publisher for nothing. Until
then the period is listed as a gap, and the later success in step 4 doesn't hide it.

## Decision

**Build one Python library for ingestion. A project configures it, runs it where it already runs, and deletes its own copy.**

```text
  preamble.yaml ─┐                                  ┌─► the project's bridge ─► Covenant, or another consumer
  catalog ───────┴─►  plan ─► PREAMBLE ─► receipt ──┘            │
                               ▲    │      + files    evaluation, gaps ◄──┘
                       choices │    │ offer, runs
                               │    ▼
                       a control plane (Coffee's admin, a file, or none)
```

1. **A source is configuration.** Six places can differ by code: request, pages, discovery, incremental, completion, storage. Each has a
   small interface and built-in parts. A project registers its own from its own package.
2. **A part proposes, and the engine asks.** Hosts, robots.txt, pace, size, secrets and payment are checked in one place, which no part,
   project or choice can go round.
3. **A limit can only be tightened.** Any level may ask for less. One that asks for more is refused before the first request, and the message
   names both lines.
4. **Ingestion is a service by contract, and not a server.** Whoever starts a run owns it for as long as it holds the lease. Its identity,
   progress, quota and payments are in shared state, so they outlive the process. There is no HTTP API, and nothing here stands in the way of one.
5. **Everything shared rests on one operation:** an atomic change of a few documents. A store that can do that can carry Preamble. A store
   that can't be reached means that nobody is asked.
6. **Three boundaries, six documents.** Each has a schema and a version. Preamble never reads a contract. The project's bridge checks the
   binding before anything is fetched, and keeps the list of gaps.
7. **A consumer's no is never a reason to ask the publisher again.** Only a lost or damaged file is, once, when the project says so.
8. **The control plane stays separate and optional.** Coffee's admin is the first.

### Component by component

No framework is adopted whole, and several parts of others are. The reasons are in
[build or adopt](../research/build-vs-adopt.md#component-by-component).

| | Components |
|---|---|
| **Adopt** | Protego for robots.txt, pydantic for configuration and schemas, `huggingface_hub` |
| **Wrap** | PyYAML, with a loader that refuses a repeated key. ZIP reading, so that no size in the archive is believed. `huggingface_hub`'s commits, since the client skips one that changes nothing and calls it a success |
| **Extend** | Connections and address guard (Health, Coffee), pace and retry rules (Covenant), paging (Health, Covenant), the record of paid calls (Wine Registry), the contact check (QuantFlux) |
| **Build** | The plan and its origins, the part interfaces, the lease and shared state, the receipt, the schemas, the bridge |
| **Later, as extensions** | Browser pages, crawls of sites and shops, document harvests. Each is written before the project that needs it moves, and doesn't enter the core because a project has it |
| **Defer** | A job server and its API, a shared control plane, OpenTelemetry and OpenLineage |

**What isn't decided by size.** The projects hold [44,481 lines](../research/landscape.md#everything-that-would-move) that have to be accounted
for. That is a list for the migration. It's neither a target nor a reason to put something in the core.

### Where state and files should live

Any of the three stores gives the same promises. They differ in speed, and Hugging Face took from 0.4 to 30 seconds for one change.

| What | Recommended | Why |
|---|---|---|
| Fetched files, receipts, published data | Hugging Face, or a bucket | Large and rarely changed. Slowness does no harm |
| State of one machine | SQLite | Quick, and nothing to run |
| State that several machines share, where a person waits or money is spent | Postgres | It answered at once in the test, where it was on the same machine. Coffee has one |
| State of scheduled jobs on GitHub Actions or Spaces, with nobody waiting | Hugging Face | It works, as measured, and needs no other service. It isn't the first choice where there is a Postgres |

## What each decision rests on

Every script is in `spikes/` and runs offline, except the one against Hugging Face. How to run them: [spikes/factory/README.md](../../spikes/factory/README.md).
The third column counts the checks in the result files, and a test fails when this table and the files differ.

<!-- spikes:evidence -->

| Decision | Run | Fixture | What was seen |
| --- | --- | --- | --- |
| A new source is configuration | `factory/run.py` | `factory/projects/rivers/` | 2 of 2 passed |
| A new kind of source is one registered part | `factory/run.py` | `factory/projects/rivers-history/` | 4 of 4 passed |
| A limit is only ever tightened, and a conflict is refused before any request | `factory/run.py` | `factory/projects/rivers/` | 9 of 9 passed |
| A dry run shows each value's line, and no secret | `factory/run.py` | `factory/projects/edges/` | 1 of 1 passed |
| Pairs that can't work are refused before any request | `factory/run.py` | `factory/projects/rivers/` | 1 of 1 passed |
| A part proposes, and only the engine asks | `factory/run.py` | `factory/projects/edges/rogue.py` | 4 of 4 passed |
| Our key is sent to one host, and an answer that repeats it isn't stored | `factory/run.py` | `factory/projects/edges/` | 8 of 8 passed |
| Where no copy is allowed, none is left | `factory/run.py` | `factory/projects/edges/` | 2 of 2 passed |
| A private file stays on its machine, unpacks within bounds and expires | `factory/run.py` | made by the script | 9 of 9 passed |
| What was read moves on only with a whole read | `factory/run.py` | `factory/projects/edges/` | 6 of 6 passed |
| Jobs, quotas and payments rest on one atomic change: SQLite and Postgres | `factory/runners.py` | `factory/projects/trials/` | 28 of 28 passed |
| A publisher's pace holds for all machines, also with a slow store or a slow publisher | `factory/run.py` | `factory/projects/trials/` | 4 of 4 passed |
| A robots.txt that can't be read is no permission | `factory/run.py` | `factory/projects/edges/` | 1 of 1 passed |
| The same on Hugging Face itself | `factory/live_hub.py` | a private dataset, deleted afterwards | 20 of 20 passed |
| Six documents, each with a schema | `factory/formats.py` | `factory/fixtures/, factory/schemas/` | 11 of 11 passed |
| A binding is checked before anything is fetched | `boundary/run.py` | `boundary/project/` | 2 of 2 passed |
| Trace 1: delivered twice, one load | `boundary/run.py` | `boundary/project/` | 1 of 1 passed |
| Trace 2: a rejected period stays a gap | `boundary/run.py` | `boundary/project/` | 2 of 2 passed |
| Trace 3: corrected and replayed, with no request | `boundary/run.py` | `boundary/project/` | 3 of 3 passed |
| Trace 4: a lost part is fetched again once | `boundary/run.py` | `boundary/project/` | 3 of 3 passed |
| Trace 5: expired during an outage | `boundary/run.py` | `boundary/project/` | 3 of 3 passed |
| An evaluation never claims more than the consumer checked | `boundary/run.py` | `boundary/project/` | 2 of 2 passed |
| A set is handed over whole, as files on disk | `boundary/run.py` | made by the script | 3 of 3 passed |
| Covenant takes it without holding it in memory | `boundary/run.py` | made by the script | **Failed:** 192 MiB: its RawFetch holds the bytes. Work for a pull request there |
| QuantFlux's settings mean the same | `boundary/quantflux.py` | its own two files, read only | 15 of 15 passed |
| A control plane plugs in, and can be left out | `control/run.py` | `control/` | 23 of 23 passed |
| A real publisher |  |  | **Not run:** no request to one is allowed until the transport is built and tested. Before each cutover |
| A real paid provider |  |  | **Not run:** needs a key and a budget. Before Wine Registry's cutover |
| Cloud Run, Cloud SQL and a Google bucket |  |  | **Not run:** a local Postgres stood in. Before Coffee's cutover |
| A Hugging Face Space and an Actions schedule against one live dataset at once |  |  | **Not run:** several processes on one machine stood in. Before Health's cutover |
| Hours of running, and a dataset with thousands of notes |  |  | **Not run:** the longest run took minutes. Before Health's cutover |

<!-- /spikes:evidence -->

**The one failure is real and isn't ours to fix here.** Preamble hands over files on disk, in 2 MiB of memory. Covenant takes bytes, so all parts are
in memory at once. That is work for a pull request in Covenant.

**What only the live test could show.** Five faults of the prototype passed every offline test and failed on Hugging Face itself:

- Four writers lost 4 of 16 changes, because the client never sends a commit that it thinks changes nothing.
- A cancelled run went on to the end. Once that was fixed, it stopped and couldn't say so, because an old note that still waited was refused and took the
  end of the run with it.
- The client waits for the answer to a commit without a limit, and one worker waited for over two minutes.
- A file deleted in a commit could still be downloaded from the older revision. It now leaves the large-file store too.

Each is fixed. The first live run is kept in `results/live_hub_first.json`, and [what was seen on the way](../research/spike-results.md#hugging-face-itself) is listed.

## What has to happen, and when

**Before the formats are frozen:** this page is accepted. Nothing else is open in the design.

**Before the first release:** the prototype moves into the package part by part, and each part passes the same checks there. [From the prototype to the
package](0001-prototype-to-package.md) says for each what is kept, hardened, split or written, in which order, and which faults must not come back.

**Before a project moves:**

| Project | What is still to be shown, on its own platform |
|---|---|
| Health | A Space and a scheduled workflow on one live dataset at once. Hours of running, and thousands of notes in one dataset. Whether a live read can wait for a commit, which took from 0.4 to 30 seconds. The shared record of who refused. Browser pages and crawls as extensions |
| Coffee | Cloud Run jobs that reach the shared Postgres, which today only the admin does. Files in the Google bucket. The list of stores that opted out, checked on every request, and redirects to any public host, which its shops need. Shop crawls as extensions |
| Wine Registry | One real purchase, and one charge that is unclear and gets settled, with a small budget |
| QuantFlux | Covenant takes files by path, and has the public function for handing over receipts. Nothing else is open: its settings already mean the same in both |

**In Covenant,** [four changes](0001-prototype-to-package.md#what-has-to-change-in-covenant), each as a pull request there: files by path, a way to delete, a public function for receipts, and reasons from a
list. The bridge works without them. It says `kept` where Covenant can't delete, and refuses a source whose publisher wants every copy gone. jtouley/covenant#44 stays open.

## How it gets there

The same way the projects moved to Covenant (the maintainer, 2 January 2027). The design is complete before any code is
written. Then the projects move one at a time: Health, Coffee, Wine Registry, QuantFlux. Before each move, a Preamble release holds
everything that project needs, as Covenant's v0.5.0 did for Coffee.

**The old code stays in use until the new code has done the same on real data.** Each project goes through six steps:

1. **Describe.** Every source, job, schedule and rule goes into the project's `preamble.yaml` or catalog.
2. **Generate.** Preamble writes the workflows, Terraform's input and the offer. What the words can't say stays by hand only if the
   maintainer signs it off, and this is settled early, because it takes the most work.
3. **Compare.** Old and new get the same copy of what the publishers really sent. Every request, file, receipt and outcome is
   compared, and every difference is explained. Publishers aren't asked twice for it.
4. **Break it.** A cut file, a refusal, an opt-out behind a redirect and a dead machine are planted, to show that each is still caught.
5. **Go back.** Returning to the old code is rehearsed before anyone needs it, with the files and state that the new code wrote.
6. **Hand over.** The project's own session has it reviewed independently, then merges and switches. A first run that differs too
   much from the last one is held.

**Rules for every move:**

- **Once, not in pieces.** One pull request for each project, so there is one change to see and one thing to roll back.
- **Measured on real sizes.** Time, memory and disk count as much as equal files: Wine Registry's tables matched early, and it still
  wasn't fast enough to go live.
- **Faults found in the old code are listed,** and fixed only where the maintainer says so.
- **Machines that share a store switch together,** if the old code can't read what the new code writes.
- **Each project's status says** described, compared, merged or live. Merged isn't live.

After one full period on the new code, the old code is deleted and the project's CI refuses code that fetches by itself. The list of
exceptions can only get shorter. Covenant loses its fetcher last, when QuantFlux has moved.

## What follows from it

**Better:** a rule is fixed once. A source is a few lines. A mistake in a contract costs no request. Each project gets what only one has
now, such as Coffee's address guard or Health's memory of refusals.

**Worse:** it's a large move. Until a project has moved there is one codebase more, and not fewer. Much of the old code is tied to
the rest of its project. One maintainer owns code that security depends on, as today.

**Known gaps, accepted for now:**

- **A part is code that runs in our process.** It gets no connection and no key, and a mistake is caught. A malicious one could still read the
  environment. So parts are reviewed like any dependency.
- **Two sources with the very same file:** when one expires while the other is being read, the file can go. The reader then reports
  `part_missing`, and it's fetched again once.
- **QuantFlux's limits work against each other, before and after:** a run stopped by its limit of five hours is always older than the one hour in which it may
  go on. So it starts again. That is kept as it is, since the rule is no regressions.
- **The prototype and its tests were written by the same hands.**

## Departures from the original specification

The first specification asked for a job API and a worker, a `covenant.yaml`-shaped file and receipt-level pipelines. Each change is listed, so
that none returns by accident:

| Original | Now |
|---|---|
| `POST /v1/jobs` and a worker | A library that each platform runs, with the same promises about a job. An API can be put in front of it |
| QuantFlux's `covenant.yaml` shape | The shared words keep their names and units. [Each of its words has a place](0001-acquisition-architecture-spec.md#quantfluxs-words), and a check compares the two files |
| `handoff.yaml` | Stays, as the project's own file. The bridge reads it, and Preamble doesn't |
| Receipt-level `pipelines` and `needs` | `discovery`, where one source's receipt gives the next its parameters |
| The follow-up request as a third record | A field of the run that it starts, and of its receipt |

## Refused

- **A framework as the whole.** None keeps every response as sent and enforces a publisher's limits. Their parts are judged one by one.
- **A small library that covers only files and pages,** with no way to add the rest. The crawls would then stay in every project.
- **A control plane inside Preamble.** Only Coffee has one, and much of it is about coffee.
- **Moving the projects' code as it stands.** Three ways to wait and four to store would become one codebase with seven.
- **Hand files to Covenant through `load_file`.** A project that refuses files by hand refuses these too, and a receipt with three
  parts becomes three loads (measured: `handoff`).

## The maintainer's answers

Given on 1 January 2027, except where a later day is named.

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
10. **How each project moves:** as the projects moved to Covenant, by the six steps above (2 January 2027).
11. **The review at 1ce7b5c is the direction,** and the architecture is rewritten to it. Live tests on Hugging Face are allowed in private datasets that
    are made for them and deleted (2 January 2027).

## Still to answer

1. **Is this accepted, with its spec?** That also freezes the six formats as version 1.
2. **May Preamble be stricter than Coffee in two places?** The rule is no regressions, so these need a yes. One is that a store which opted out is
   refused however a crawl is started. The other is that when the list of paused stores can't be read, the last good one stands, and without one
   nobody is asked.

## What would change this decision

- The first two projects don't end up with less ingestion code of their own: stop, and keep them apart.
- A source needs a change in the engine and not a part: the six places are wrong, and the spec goes back.
- Commits to Hugging Face turn out too slow for Health's runs too: then its state moves to another store behind the same operation.
