# Spec: what Preamble does, and the words it's told in

Part of [ADR 0001](0001-acquisition-architecture.md). Proposed on 1 January 2027, and not built. It was written from the full
list of the projects' code and not from an example: [what the projects do today](../research/landscape.md#everything-that-would-move).

**The aim is Covenant's, for the other half of the work.** Covenant took the same transformation code out of each project and
left one copy. Preamble does that for ingestion. Two rules follow, and everything below serves them:

1. **One codebase.** When a project has moved, its own copy is deleted. A check in the project's CI then refuses new code that asks a
   publisher by itself. The list of exceptions may only get shorter.
2. **No regressions.** A project does after the move what it did before. Where Preamble would behave differently, the project's
   file keeps today's behaviour, until the maintainer decides otherwise for that one case.

## One file says it, once

Today one fact of a crawl stands in up to four places: Python, Terraform twice, and the admin. Here it stands in one, and the others
are made from it.

```yaml
# preamble.yaml, beside covenant.yaml
version: 1
project: coffee
identity: {agent: coffee-data-bot, contact_from: CRAWL_CONTACT}
store: {private: "hf://datasets/<owner>/<name>", staging: "gs://<bucket>"}
choices: {from: "gs://<bucket>/choices.json"}   # written by the control plane. Without this line there is none
defaults:
  source: {robots: {rules: obey, unreadable: stop}, keep: bytes, limits: {bytes: 50MB, seconds: 30}}
  job:
    launcher: cloud_run
    memory: 2Gi
    stop_after: 225m
    times: {first: "17 9 * * 1", resume: "17 15 * * 1", retry: {at: "47 21 * * 1", only: refused}}
sources:
  shopify:
    reader: shopify
    parameters: {store: {list: open_stores, platform: shopify}}   # a list that Coffee's own package registers
    period: week
    pace: {per_second: 1.5, pause_after_challenge: 14m}
jobs:
  crawl-shopify: {reads: [shopify], egress: shopify, late_after: 30m}
```

Health's sources look the same and live where they do now, one file each in `catalog/`:

```yaml
  weekly_cases:
    reader: socrata
    hosts: [data.example.gov]
    terms: {read: 2026-12-01, keep: private}
    period: {every: week, due_after: 6d}
    started_by: [schedule, person, question]
    live: {seconds: 25, pages: 12, hold: 1h}
```

This is the proposed form. The spike used a shorter one with fewer words, `spikes/control/coffee.yaml` and `health.yaml`. From those
follow Coffee's 6 crawl jobs, 15 schedule lines, 6 permissions and 5 blocks of settings, and the times, options, locks and limits of
11 of Health's workflows (measured: `control`). Adding a sixth crawl took two lines there.

## The words

50 words for Preamble, and five that belong to a control plane. The numbers say how many separate needs in each project's code a word answers, out of 552
(`spikes/census/needs.json`). Every need was sorted into one word by an agent that was told to look for what doesn't fit. What it
found missing was written in. A word's own settings belong to it, and aren't listed here.

<!-- spikes:words -->

| Word | What it says | Health | Coffee | Wine Registry | QuantFlux | Covenant |
| --- | --- | --- | --- | --- | --- | --- |
| **Connections** |  |  |  |  |  |  |
| `hosts` | The only hosts and paths that a source may ask, on redirects and next links too. `moves: anywhere` lets a redirect go to another public host, after the same checks of address, robots.txt, `deny` and pace, and without a secret, as Coffee does for shops that move. HTTPS and public addresses only, and the connection goes to the address that was checked. A POST is never redirected | 10 | 1 |  |  | 1 |
| `limits` | The most bytes, unpacked bytes, seconds, redirects and free disk. A stalled read counts as time. Large files go to disk and not to memory | 14 | 1 |  | 1 | 1 |
| `identity` | The user agent and its contact, which may come from a secret. Without one nothing is sent. The names that robots.txt may know us by | 1 | 1 | 2 | 1 | 1 |
| `secrets` | The names of secrets, and the one host and place where each is sent, never another that a publisher points to. They are cut out of records, errors and logs. A step gets only its own | 6 | 2 | 1 | 2 | 2 |
| `egress` | The network address that a job leaves from, a proxy or an extra certificate. Recorded with each run | 1 | 3 |  |  |  |
| `request` | Method, headers and a declared body, sent to one address. Asks again only if it changed: an unchanged answer is noted as checked | 16 |  | 1 | 1 |  |
| **Publisher's rules** |  |  |  |  |  |  |
| `robots` | `obey`, and what to do when robots.txt can't be read. An override names its hosts and its reason, and each receipt says so | 7 | 3 |  |  |  |
| `terms` | The day they were read, whether a copy may be kept or handed on, and until when. Checked for every source before the first request | 5 |  | 2 | 3 | 1 |
| `deny` | Hosts that are never asked, those that opted out among them. Checked on every request and redirect, whoever started it | 3 | 2 | 1 |  |  |
| `started_by` | Who may set off a read: the schedule, a person, a question. `first_try` rules out every repeat | 2 | 2 | 2 |  |  |
| `pace` | The gap between requests, for a host or a group of hosts together. The longest of all that apply, robots.txt's among them. Written down before each request, so a new run keeps it | 12 | 1 | 1 | 1 | 1 |
| `refusal` | What counts as a no: a status, a block page, a web page in place of a file. How long every job then leaves the host alone | 7 | 2 |  |  | 1 |
| `retry` | Which failures pass, and how long to wait. Never after a refusal, and never beyond the deadline | 10 | 4 |  |  | 1 |
| **What is asked** |  |  |  |  |  |  |
| `reader` | How a source is read, from the table of readers. It brings its own settings, and its companions such as a codebook | 13 |  | 1 |  |  |
| `parameters` | One request for each year, place, name or search term, from a list, a range, a file, another source or a project's own list | 38 |  | 1 | 2 |  |
| `paging` | By offset, cursor, next link or list of files. Stops with an error at its cap, checks the publisher's total, and starts again if the list moved | 14 | 1 |  | 1 | 2 |
| `links` | Which links on a page are the files, by text or pattern, how many at most, and none found is an error | 9 |  |  | 1 | 1 |
| `crawl` | A queue of pages: order, when each is due again, shares and caps for each site, traps, one try reserved before it's used | 8 | 1 | 1 |  |  |
| `browser` | Pages and downloads that need a browser: what to open, click and wait for, and whether to keep a picture. No way round a refusal | 14 |  |  |  |  |
| `discover` | Portals and directories that list possible sources. What was found, first and last seen | 2 | 4 |  |  |  |
| `probe` | Asks for a size, a date or a list of fields without the data | 1 |  |  |  |  |
| `paid` | A call that costs: budget for a run and a month, written down before it's sent, never bought twice, stops when the allowance ends | 6 | 3 | 4 |  |  |
| `upload` | A file that a person hands in, its size and types. Marked as such. A project may forbid it | 2 | 1 | 2 | 1 | 1 |
| `live` | A read set off by a question: seconds, pages, and how long the answer may be held | 2 |  | 1 |  |  |
| `pin` | The expected checksum or layout. A change is refused, or reported | 3 | 2 | 1 |  |  |
| **What is kept** |  |  |  |  |  |  |
| `keep` | `bytes`, or `fingerprint` where the terms allow no copy. Until when. `preamble forget` deletes a source everywhere, old versions in the private store too | 6 |  | 2 | 1 |  |
| `store` | The private place for files and state. Checked to be private and ours before every use. Files go by their hash, are never replaced, and are checked again when read | 13 | 6 | 8 | 4 | 2 |
| `receipt` | What was asked, when, from where, each file's hash, size and order, what was expected and what came, the rules that were set aside | 2 |  | 1 |  | 1 |
| `hold` | An answer that is set aside: far smaller than the last, or one row per person. The last good one stands, with its own date | 4 | 2 |  | 1 |  |
| `changes` | New, changed and gone, against the last complete read. Nothing is called gone after a read that stopped early | 2 |  |  |  |  |
| `handoff` | The consumers that get the receipt. Their verdict comes back, and decides which periods are still missing | 1 |  |  |  | 1 |
| **Runs** |  |  |  |  |  |  |
| `period` | Week, month, day or item, and the first one. When it's due, when it has settled, the calendar it follows. A period that is done or closed isn't read again | 11 | 3 |  | 5 | 1 |
| `checkpoint` | Every answer is saved before the next is asked for. A stopped run goes on from there, unless its plan changed or the first page is too old | 5 | 3 |  |  | 2 |
| `deadline` | When a run stops by itself, inside the platform's limit, and the most requests. Work left over isn't a failure |  | 3 |  | 1 | 1 |
| `run` | A first row with what is expected, a last row with what came: ok, partial, refused, failed or died. One log line for each request | 15 | 5 |  |  |  |
| `mode` | Counted, or a test that touches nothing counted. One source, a part, or a replay from saved files | 4 | 4 |  |  |  |
| `fanout` | One job for each source or group of hosts, side by side, then joined. Two sources that share an address read it once | 8 |  |  |  |  |
| `quarantine` | A source that ended two runs, or failed for weeks, is left out until a person brings it back | 3 | 1 |  |  |  |
| **Jobs** |  |  |  |  |  |  |
| `schedule` | Named times for each job, in one place, and a switch for all of them. A time may ask for less, such as `only: refused` | 6 | 2 |  | 1 |  |
| `launcher` | Where a job runs: Cloud Run, GitHub Actions or this machine. Memory, tries and a pinned image. A dead run isn't started again once a publisher was asked | 4 | 8 |  |  |  |
| `lock` | Jobs that take turns, across workflows too, a workflow with itself, or one source at a time. A later one waits, and a turn ends when its holder dies | 8 | 2 | 1 | 1 | 1 |
| `guard` | Reasons to refuse a start: already running, in a scheduled window, period closed, waits for another job. Some can be overridden, with a reason | 3 | 6 |  |  |  |
| **Reports** |  |  |  |  |  |  |
| `health` | For each source and job: refusals, short results, streaks and trend, against the last period. May fail the run | 2 | 5 |  |  | 1 |
| `late` | When a period counts as late, and the share that must be on time. Says so when it can't tell. Counts a schedule that the platform switched off | 2 | 4 |  | 3 |  |
| `alert` | One issue or email for each kind of trouble, closed when it's over. Also when a job couldn't start | 3 | 6 |  |  |  |
| `public_log` | What a log that others can read may say: counts and kinds, no hosts, files, addresses or people | 4 | 1 |  | 1 |  |
| **The file itself** |  |  |  |  |  |  |
| `layers` | Defaults, project, profile, source. A later one may only tighten, and an unknown word is refused. Private settings come from the store, and the last good copy stands in | 9 |  |  |  |  |
| `generate` | Files made from this one: workflows, Terraform's input, and the offer that a control plane reads. CI fails when one is out of date |  | 1 |  |  |  |
| `check` | Reads every source, names what is missing, and can test keys, without asking a publisher for data | 3 |  |  |  |  |
| `extension` | A project's own reader, list, guard, crawler, launcher or alert, registered by its package. It gets the guarded connection and no other | 1 |  |  |  | 1 |
| **The control plane's, not Preamble's** |  |  |  |  |  |  |
| `action` | What a person may start and cancel, with checked choices | 2 | 2 |  |  | 1 |
| `choice` | Pause a source, pick or drop one, accept a smaller result for one period. Who, when and why. Undone by another choice | 1 | 8 |  | 1 | 1 |
| `audit` | Every start, cancel, choice and refusal, written in the same step as the change. The same request sent twice counts once |  | 3 |  |  |  |
| `access` | Who may use it. Without its settings or its database it answers no |  | 3 |  |  |  |
| `add_source` | A person proposes sources while it runs, one or a list. Duplicates and opted-out ones are refused, unclear ones wait for review |  | 3 |  |  |  |

<!-- /spikes:words -->

**A new word** needs three uses in two projects, or ten in one. That is Covenant's rule. `browser`, `fanout`, `layers`, `check`, `probe`,
`changes` and `generate` serve one project so far. `browser` meets the rule. The other six don't yet, though `fanout` and `layers` come
close and serve dozens of Health's sources. They have to earn their place while it's built, or go back to being one project's own code.

## Which rule wins

- **The strictest one.** A later layer or a person's choice can slow a source down, shrink a limit or stop it, and never the reverse
  (measured: `only_tighter`, `choice_robots`, `choice_no_copy`). Fetching when robots.txt can't be read is the project's to allow,
  and never a choice's.
- **`deny` stands where every request passes,** not at the ways of starting a run. In Coffee, the crawls of one store that the admin starts
  don't look at opt-outs (read in the code, not run). Here no way of starting can forget to.
- **The publisher's no ends it.** No retry, no browser and no second address after a refusal. Every job sees it until its time is over.

## The control plane is a program of its own

Preamble does the ingestion. What a person starts, pauses and picks belongs to a control plane, which may live in another repository (the
maintainer, 1 January 2027). They share three small documents, each with a version, and no code.

| Document | From, to | What it says |
|---|---|---|
| **Offer** | Preamble to control plane | The sources and jobs, what can be chosen for each, and its plan's digest. A page can draw its forms from it |
| **Choices** | Control plane to Preamble | For each source: paused or not, tighter limits, which to read. With a checksum |
| **Runs** | Preamble to control plane | One line for each start and end: job, source, outcome, reason, and the receipt's ID |

- **Any control plane fits.** One in SQLite was replaced by a file written by hand, and Preamble wasn't changed (measured: `swapped`). It
  knew what to offer from the offer alone, and imports nothing of Preamble's (`offer`, `apart`).
- **None fits too.** Preamble runs without one (`alone`). Health can keep its choices in files in Git, as it does now.
- **Choices that can't be read,** or that use a newer version, are never ignored. The last good copy stands, and without one nothing is
  asked (`unreadable_first`, `unreadable_later`, `later_version`).
- **Starting** is running a job by its name, with options that the offer lists. Preamble itself refuses what must never happen, such as
  two runs at once (`one_at_a_time`, `dead_run`). So a mistake in a control plane can't harm a publisher.

**Coffee's admin is the first one.** Its page, sign-in, database and everything about coffee stay as they are. It reads the offer where it
has its own list of crawls today, and writes the choices where it has its snapshot. A control plane to share is worth building when a second project
wants one.

## Where it runs

Each project runs its own copy of the one package, because nothing private leaves the project it belongs to.

| | Health, Wine Registry, QuantFlux | Coffee |
|---|---|---|
| **Jobs** | GitHub Actions, or by hand. The workflow files are generated | Cloud Run. Terraform reads a generated file |
| **Server** | A Hugging Face Space for Health and Wine Registry. Preamble is a library in it, for live reads | The admin and the app, which only read the documents |
| **Runs, queues and turns** | SQLite, saved to the private store, as Health keeps its crawl queue | SQLite for each job. Turns that several jobs share need a place that all of them reach |
| **Files** | Private Hugging Face datasets and buckets | The same, and a Google bucket for unfinished crawls |

A launcher is an extension that writes a platform's files and says how a run is going. A job that reads publishers runs
in two steps. The first asks and holds no key to the store. The second saves and asks nobody. Health does this today.

## What a run leaves behind

- **The receipt** is written last, so it exists only for a read that is whole. A read that stopped early leaves its run row and what it
  saved.
- **`keep: bytes`** keeps what the publisher sent, unchanged. **`keep: fingerprint`** keeps its checksum, size, time and address, and
  gives the bytes once to the consumer. Health needs it for sources whose terms allow no copy.
- **An outcome is a value and not a sentence:** ok, partial, refused, failed or died, with a reason from a list. Health's jobs read each other's log titles
  for this today.
- **A test run writes elsewhere,** and can't see or change what a counted run left.
- **`preamble forget <source>`** deletes it everywhere, older versions included, and asks each consumer to do the same.

## A project's own code

Some things are needed once. They stay in the project, written against a small interface and registered by its package, as Covenant's hand-written models
are. YAML names them by ID and can't name a module. An ID that two packages claim is refused.

| Interface | Example that stays by hand |
|---|---|
| Reader | A publisher with a form of its own |
| List | Coffee's open stores, which a dbt query works out |
| Check after a run | Coffee's rule for a catalog that came back too small |
| Score or order | Health's model that picks which links to try |
| After the bytes | Reading text in Health's page pictures, removing a photo's location, Wine Registry's smaller cut of a large file |
| Launcher, store, alert | A platform that only one project uses |

## Where Covenant begins

Covenant plugs in the same way. It gets a receipt and its bytes, and gives back a verdict. Preamble never reads a contract. A second consumer
used the same handshake with no change to it (measured: `handoff`).

| Leaves Covenant | Stays in Covenant |
|---|---|
| `lake/fetch.py`, `lake/checkpoint.py`, `lake/landing.py`, and the asking half of `lake/ingest.py` | Accepting a load, manifests, rejecting and restoring |
| The asking half of the file and JSON readers, and `adapters/periods.py` | Checks on what arrived, typing and reading |
| The catalog's words about asking | `remote.py` and the Hugging Face store, which carry builds too |

That is 1,515 lines. Preamble starts its own store from Covenant's 127-line Hugging Face one. Two copies of it is the price of neither
depending on the other.

Two things need words on both sides. Covenant's paging reads from the contract which field holds the records, and here the source says it.
Preamble learns from Covenant's verdict which periods are still missing.

## How each part is proved

These are the proofs behind the [six steps of a move](0001-acquisition-architecture.md#how-it-gets-there).

1. **Side by side.** The project's old code and Preamble get the same recorded answers, with a clock that the test sets. The requests,
   their order and gaps, the files and the outcome must be equal in both directions. An empty result proves nothing and counts as a failure.
2. **Broken on purpose.** A cut file, a refusal, a full disk, a dead machine, an opt-out behind a redirect. Each has to be caught.
3. **Generated files** equal today's, as `control` already shows for 17 jobs.
4. **Never a live site.** Real publishers are asked only by the project's own schedule, after the switch. The old code stays for one
   full period and is then deleted.
