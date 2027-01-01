# 0001. How Preamble acquires files

- **Status:** proposed. The maintainer has answered six of its questions, and hasn't yet accepted the whole. No production
  code is written until then.
- **Date:** 1 January 2027. Rewritten the same day, after the maintainer corrected its purpose
- **Evidence:** [build or adopt](../research/build-vs-adopt.md), [evaluation matrix](../research/evaluation-matrix.md),
  [measured results](../research/spike-results.md), [landscape](../research/landscape.md)
- **The specification** is the brief that this work started from. It isn't public, so this page describes each part that it
  changes.
- **Related:** jtouley/covenant#44, which stays open

## Context

**Preamble's purpose is to take the ingestion and crawling code out of the maintainer's projects, and turn it into a service
that complements Covenant** (the maintainer, 1 January 2027). The first version of this page lost sight of that. It proposed
a small library written anew, and it left storage away from the machine for later, though the projects depend on it.

Five projects each fetch other people's files with code of their own. The rules in that code overlap and disagree: one
paces requests across processes and the others don't, one stops when robots.txt is down and another doesn't, and one
accepts a file that was cut short. Covenant#44 asks for one careful way to get a file, shared by all of them.

What is fixed already:

- Preamble is driven by configuration. Adding a source of a known shape needs no new code.
- Preamble ends at saved bytes and a receipt. Covenant begins when it reads them. Neither writes the other's state.
- Nothing private leaves the project that it belongs to. Its own private storage counts as the project.
- The projects' scheduled jobs start with an empty disk. Files, checkpoints and the record of who refused are kept on
  Hugging Face, and Coffee's unfinished crawls in a Google Cloud bucket.

## Decision

**Move the projects' own ingestion and crawling code into one service, with Health's crawler factory as its frame. Use
outside libraries only where no project has a good answer. Don't adopt a framework.**

```text
preamble.yaml ─► factory ─► plan + digest ─► engine ─► files + receipt ─┐
  (project,        (checks, only             (pages, retries,           │
   profile,         tightens policy)          pace, checkpoints)        ▼
   source)                                        │              handoff bridge ◄── handoff.yaml
                                                  ▼                 │       ▲
                                      guarded transport             ▼       │
                                      (the only way out)         Covenant ──┘ evaluation
```

1. **One guarded way out,** from Health's `fetch.py` and Coffee's `netguard.py`. Only the transport opens connections. It resolves a name once, refuses it unless every
   address is public, and connects to the address it checked. It follows a redirect only to an approved host, and drops
   secrets on the way to a new one (measured: `moved_to_approved`, `offsite_redirect`, `key_on_redirect`).
   Health's code under the factory passed all 24 questions, once it counted the bytes (measured: `moved_transport`).
2. **Configuration makes a plan,** from Health's factory. `preamble.yaml` stands beside `covenant.yaml`, and both read the
   project's one catalog, so a source is described once. Defaults, then project, then profile, then source. A later layer can tighten a limit
   and never loosen it. Components are named by ID from a table in the code, so YAML can't name a module to import. The
   plan names secrets, never holds them, and has a digest.
3. **The publisher's rules come first.** Protego reads robots.txt. When it can't be read, Preamble fetches nothing, unless
   the source is set to `robots_unreadable: fetch`. The receipt then says so, and a project can forbid it. A source whose terms forbid a stored copy is refused
   before any request. A `Retry-After` holds back every process that shares the host, and one that is longer than the time
   allowed ends the run. Who refused is remembered for every job, as Health does it.
4. **Bytes, then note, then receipt,** from Covenant's and Health's checkpoints. A part is written, synced and renamed before SQLite notes it. The receipt is
   committed once, when the last part is in. The same plan and run asked for twice gives the same receipt and sends
   nothing, after checking that the files are still there.
5. **The receipt is ours.** One JSON document for each run, checked by a pydantic model. It is also the manifest of
   its files, by hash and by place in the folder, so the folder can be copied to another machine. It follows the
   specification's version 1, and each part also carries **its own address, without secrets, and the time it arrived**. Covenant records
   both for every file, and the specification gives one time for the whole receipt.
6. **The handoff is explicit in both directions, and isn't only for Covenant.** One handshake checks the receipt's bytes
   again, gives them to a consumer, and records an intent before and an evaluation after. A consumer is a small bridge that
   answers for its own rules, and any device with a copy of the folder can have one. Covenant's reads `handoff.yaml` and
   calls one new public function of Covenant's, and until that exists `Landing.keep`, `Landing.save` and
   `ingest.reparse`. When a receipt expires, each consumer is asked to let go of its copy, and its answer is written down. The evaluation names the contract's revision. The plan doesn't, so a changed
   contract never looks like a changed fetch. A rejection never causes a fetch: a new one takes a follow-up request from
   the project or a person.
7. **A run outlives its machine.** Files, notes and receipts go to the project's own private storage while the run goes on,
   and an empty machine brings back what it needs. The store is Covenant's interface, which has a Hugging Face form and a
   folder form (measured with the folder: `remote`). A store that isn't private is refused.
8. **One worker, started in three ways:** by hand on the owner's machine, by a schedule on an empty one, and by the
   service's job API. Private files that a person picks use the first and never need a server. The API comes after the
   worker.
9. **Crawls are part of it:** listings, sitemaps and shops. Preamble finds pages, asks for them and keeps them. Reading
   rows, scoring links and picking shops stay in the projects. The browser reader moves last, as an optional part.

### Which part is adopted and which is built

The evidence, tradeoff and burden for every row are in [build or
adopt](../research/build-vs-adopt.md#component-by-component).

| | Components |
|---|---|
| **ADOPT** | Protego for robots rules, pydantic for configuration and receipts |
| **WRAP** | PyYAML with a loader that refuses a key given twice |
| **EXTEND**, from Health | Connections, scope rules, factory, extensions, readers, crawls, shared record of refusals, ZIP reader, browser reader |
| **EXTEND**, from Covenant | Pace, checkpoints, file store, store interface, readers. Covenant also gains one public function |
| **EXTEND**, from Coffee and Wine Registry | Address guard, shop crawls, jobs that resume. The paid-call client |
| **BUILD** | Plan and digest, receipt, handshake, Covenant's bridge, job API, and what joins the parts |
| **DEFER** | Scheduler, tracing, plugins from outside the repository |

## What follows from it

**Better:** one place to fix a rule for five projects, with code that already runs against real publishers. Covenant gets
smaller, since its fetcher, checkpoints and adapters leave it. A later reader can check any file against its receipt.

**Slower than writing it anew.** 25,224 lines stand in the files concerned, and most of them have to be split. Health's
checkpoint is 230 lines, and importing it loads 17,317 more lines of Health (counted: `extraction`). Each part is cut free,
brought over with its tests, and only then used by its project.

**Worse:** one maintainer owns code that security depends on, as today. Until a project moves, there's one more fetcher than
before.

**Risks:**

- The entangled parts may not come free at a fair price. That shows early, because checkpoints are among the first to move.
- Hugging Face itself wasn't tried, only a folder behind the same interface.
- The bridge uses names that Covenant exports and doesn't document as an interface. A change there could break it.
- Two machines that read one publisher at the same moment break its pace (measured: `pace_machines`). Until the service has
  a shared limiter, one job at a time may read a publisher, which is how Health does it.

## Refused

- **Adopt a framework whole.** None keeps every response as sent and enforces the publisher's limits. The reasons for
  each are in the study.
- **Make one project's fetcher the shared one, as it stands.** Each is missing something another one has.
- **Write a small library anew,** which the first version of this page proposed. It answered all 24 questions, and so did
  Health's own code with one fix. It would have left the crawls, the jobs and the storage in five places.
- **Hand files to Covenant through `load_file`,** as the specification says. Measured: a project that refuses files by
  hand refuses these too, the time and address recorded are the loading's and not the fetch's, and a receipt with three
  parts becomes three loads, of which a build reads one.
- **Do nothing.** Health's fetcher accepts a file that was cut short. Fixing that in one place doesn't fix
  it in the next.

## The maintainer's answers

Given on 1 January 2027.

1. **When robots.txt can't be read:** a setting, which Health and Coffee can use. Without it Preamble stops. Health also
   overrides robots.txt for United States government hosts. This setting doesn't cover that, and it has to be settled
   before those sources move.
2. **One public function in Covenant:** yes, if a spike of it passes. It did, with 22 of 26 questions, the same as the best
   route that exists today (`spikes/handoff/proposed.py`). Adding it is work for a pull request in Covenant.
3. **Expiry and the handoff:** Preamble has a manifest and a handshake with Covenant that other devices can use too. Both
   were spiked with a second consumer. Covenant has no way to delete an accepted file, so it answers "kept" when a receipt
   expires. **No private source should move until it can delete one.**
4. **Licence:** the same as Covenant, Apache-2.0. Code that comes from Coffee and Wine Registry (MIT) or Health
   (Apache-2.0) keeps its notices, as Covenant's `NOTICE` does.
5. **Order of moving:** Health, Coffee, Wine Registry, QuantFlux.
6. **What Preamble is:** the projects' own ingestion and crawling, taken out and made into a service that complements Covenant.

## Still to answer

1. **Is the whole accepted?** In particular, the worker first and its job API second.
2. **May these public documents name Content Engine?** Its repository is private. They say that it exists and that it reads
   a ZIP that its owner picks. The alternative is to call it "a private project".

## What would change this decision

- The crawls are too entangled to move: look at Scrapy again.
- The projects want records more than files: look at Airbyte's CDK again.
- The first two projects don't end up with less ingestion code of their own: stop, and keep the five.

## If it's accepted

The first milestone is one Health CSV, from Health's catalog to a receipt and into Covenant, offline, **with Health's own
code**: connections, scope rules, the factory's `https_csv` reader and the checkpoint, cut free from the rest of Health and
brought with their tests. It runs on a machine that is wiped half way. The 24 questions in `spikes/common/probes.py` and the
checks in `spikes/remote/` are its acceptance tests, and live access is still off.
