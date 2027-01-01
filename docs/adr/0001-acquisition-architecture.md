# 0001. How Preamble acquires files

- **Status:** proposed. The maintainer has answered five of its questions, and hasn't yet accepted the whole. No production
  code is written until then.
- **Date:** 1 January 2027
- **Evidence:** [build or adopt](../research/build-vs-adopt.md), [evaluation matrix](../research/evaluation-matrix.md),
  [measured results](../research/spike-results.md), [landscape](../research/landscape.md)
- **The specification** is the brief that this work started from. It isn't public, so this page describes each part that it
  changes.
- **Related:** jtouley/covenant#44, which stays open

## Context

Five projects each fetch other people's files with code of their own. The rules in that code overlap and disagree: one
paces requests across processes and the others don't, one stops when robots.txt is down and another doesn't, and one
accepts a file that was cut short. Covenant#44 asks for one careful way to get a file, shared by all of them.

What is fixed already:

- Preamble is driven by configuration. Adding a source of a known shape needs no new code.
- Preamble ends at saved bytes and a receipt. Covenant begins when it reads them. Neither writes the other's state.
- Nothing private leaves the machine or project that it belongs to.

## Decision

**Build Preamble as a Python library with a command line, and adopt narrow libraries inside it. Don't adopt a
framework.**

```text
preamble.yaml ─► factory ─► plan + digest ─► engine ─► files + receipt ─┐
  (project,        (checks, only             (pages, retries,           │
   profile,         tightens policy)          pace, checkpoints)        ▼
   source)                                        │              handoff bridge ◄── handoff.yaml
                                                  ▼                 │       ▲
                                      guarded transport             ▼       │
                                      (the only way out)         Covenant ──┘ evaluation
```

1. **One guarded way out.** Only the transport opens connections. It resolves a name once, refuses it unless every
   address is public, and connects to the address it checked. It follows a redirect only to an approved host, and drops
   secrets on the way to a new one (measured: `moved_to_approved`, `offsite_redirect`, `key_on_redirect`). It's httpcore2 through its public `network_backend` argument.
2. **Configuration makes a plan.** Defaults, then project, then profile, then source. A later layer can tighten a limit
   and never loosen it. Components are named by ID from a table in the code, so YAML can't name a module to import. The
   plan names secrets, never holds them, and has a digest.
3. **The publisher's rules come first.** Protego reads robots.txt. When it can't be read, Preamble fetches nothing, unless
   the source is set to `robots_unreadable: fetch`. The receipt then says so, and a project can forbid it. A source whose terms forbid a stored copy is refused
   before any request. A `Retry-After` holds back every process that shares the host, and one that is longer than the time
   allowed ends the run.
4. **Bytes, then note, then receipt.** A part is written, synced and renamed before SQLite notes it. The receipt is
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
7. **Later, when something needs it:** an HTTP service with a job queue, a pace shared by machines, object storage,
   outside plugins, tracing. The specification describes the service. This starts with the one-shot local process that
   it also describes, because Content Engine needs that form anyway and nothing yet needs the other.

### Which part is adopted and which is built

The evidence, tradeoff and burden for every row are in [build or
adopt](../research/build-vs-adopt.md#component-by-component).

| | Components |
|---|---|
| **ADOPT** | Protego for robots rules, pydantic for configuration and receipts |
| **WRAP** | httpcore2 for connections, PyYAML with a loader that refuses a key given twice |
| **EXTEND** | Coffee's address guard, Wine Registry's paid-call client, and Covenant, by one public function |
| **BUILD** | Factory and plan, table of components, paging, retry, shared pace, checkpoints and receipts, local files, bounded ZIP reader, handshake, Covenant's bridge |
| **DEFER** | HTTP service, pace across machines, object storage, outside plugins, scheduler, tracing |

## What follows from it

**Better:** one place to fix a rule for five projects. Four dependencies named, ten packages installed, 11 MiB. A later
reader can check any file against its receipt.

**Not everything moves:** 138 of the 207 sources in Health, QuantFlux and Wine Registry can be written as configuration,
and so can 1,302 of Coffee's 3,203 shops (41%). The other 1,901 have no settled platform or have to be crawled. 47 of
Health's sources need a browser, and stay with Health.

**Worse:** one maintainer owns code that security depends on. About 2,000 lines are expected, and as many again of tests. The
projects have about 6,800 today without their tests, and not all of it goes away: Health keeps what its browser sources
need. Until a project moves, there's one more fetcher than before.

**Risks:**

- httpcore2 is a young fork. The way back is open: with httpcore 1.0.9 in its place, the prototype passed the same 24
  questions (`composed_httpcore`).
- The bridge uses names that Covenant exports and doesn't document as an interface. A change there could break it.
- SQLite's pace works on one machine. Two machines that share a quota would exceed it.

## Refused

- **Adopt a framework whole.** None keeps every response as sent and enforces the publisher's limits. The reasons for
  each are in the study.
- **Make one project's fetcher the shared one.** Each is missing something another one has.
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

## Still to answer

1. **Is the whole accepted?** In particular, a library first and the HTTP service later.
2. **May these public documents name Content Engine?** Its repository is private. They say that it exists and that it reads
   a ZIP that its owner picks. The alternative is to call it "a private project".

## What would change this decision

- Most new sources need many linked pages crawled: look at Scrapy again.
- The projects want records more than files: look at Airbyte's CDK again.
- The first two projects don't end up with less fetch code of their own: stop, and keep the five.

## If it's accepted

The first milestone is one Health CSV from `preamble.yaml` to a receipt, offline, with the 24 questions in
`spikes/common/probes.py` as its acceptance tests and live access still off.
