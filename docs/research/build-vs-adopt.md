# Build or adopt

**Recommendation: build a small library, and adopt the parts of it that others already make well.** No framework that
was tried can be adopted whole. Each one failed at least one of the conditions set before the study, and the work left
after adopting it would be the same work that Preamble has to do anyway.

This is a recommendation for the maintainer's review, dated 1 January 2027. Nothing has been built for production.

- What was looked at: [landscape.md](landscape.md)
- How each candidate compares on the ten criteria: [evaluation-matrix.md](evaluation-matrix.md)
- What was measured: [spike-results.md](spike-results.md)
- The decision to accept or refuse: [ADR 0001](../adr/0001-acquisition-architecture.md)

## Why no framework whole

These conditions were set before anything was measured, in the discussion that this work started from, which isn't public. Failing one limits a candidate to a
smaller role.

| Condition | Who fails it |
|---|---|
| Keeps the publisher's original bytes | Singer SDK keeps none. dlt and the Airbyte CDK keep them for plain files, and turn a paged feed into records |
| Can enforce network and publisher limits | By settings alone: dlt, Pooch, Bento, Singer SDK, Scrapy (private addresses, `Retry-After`) and the Airbyte CDK (robots.txt, approved hosts) |
| Private data never has to leave, and no hosted service is needed | None. All ten can run on one machine |
| Doesn't pull contract checks into collecting | dlt and Singer infer or carry schemas as part of a load. It can be held back, and it's the reason those tools exist |
| A licence that fits | None. All are MIT, BSD or Apache-2.0 |

The gaps could be filled by extending one. That was considered for the three best:

- **Scrapy** is the only one of the six with robots rules, and it is made for crawling many linked pages. It isn't better
  than what the projects have: it passed 14 questions, against 17 for Health's fetcher and 19 for Covenant's, and Coffee's
  and Health's both obey publishers better. No other crawler, such as Crawlee, was compared. Preamble would add its own downloader for address checks, its own rule
  for secrets on a redirect, a `Retry-After` rule, a pace shared by processes, a store for bytes, and receipts. That
  leaves Scrapy holding the loop and the robots check, for 49 packages and a second way of writing network code.
- **Airbyte's CDK** has the best declarative format and a filter for private addresses. Its paged reader hands on
  records and not responses, and that's the centre of it. Its robots and host rules would be ours, inside 80 packages
  that had 279 releases in 2026.
- **Bento** keeps pages as sent and is configured entirely in YAML. In the spike it reported success for a file cut
  short and for a server error, and the rules it lacks would have to be written in Go or in its own mapping language.

## Why not one of the maintainer's own fetchers

Each one is right about something, and none is right about everything:

| Keep from | What | What it lacks for the others |
|---|---|---|
| Health | Connects only to an address it has checked; its checkpoints; its crawler factory | Takes a file cut short as whole; fetches when robots.txt can't be read; paces one process only |
| Coffee | The most complete address check; robots rules; stops when robots.txt is down | No checksums; a pace per process; follows redirects to other hosts by design |
| Covenant | Catalog entries as configuration; a pace shared by processes; tested checkpoints | No robots rules; no address check; holds a whole body in memory |
| Wine Registry | Writes down a paid call before sending it, and doesn't repeat one it isn't sure of the same day | Written for one vendor; buys again after one day; one data folder on one machine |
| QuantFlux | The contact check that the SEC asks for | The rest comes from Covenant |

Together these files are about 6,800 lines. The prototype that answered all 24 questions, with its configuration and
factory, is about 570. A production version will be larger: **about 2,000 lines and as many again of tests** is the
estimate, and it's only an estimate.

## Component by component

Every row says ADOPT (use as is), WRAP (use behind our own small interface), EXTEND (start from existing code and add to
it), BUILD or DEFER. Burden is an estimate for one maintainer: **low** is version bumps and a few hours a year,
**medium** is one or two days a year, **high** is more.

| Component | Recommendation | Evidence | Tradeoff | Burden |
|---|---|---|---|---|
| HTTP connections | **WRAP** httpcore2 2.18 | Its `network_backend` argument is public, and with it a name that changes its address between check and connection never reached the private one (`lib_transport_httpx2`) | A young fork of httpcore, which has had no release since April 2025. With httpcore 1.0.9 in its place the prototype also passed all 24 (`composed_httpcore`), so the way back is one import | Low |
| The HTTP client above it | **DEFER** httpx and httpx2 | Both put a URL's query into their errors and logs, and both keep `X-Api-Key` across a redirect to another host | We write redirects, decoding and header rules ourselves | Low |
| Address and host guard | **EXTEND** Coffee's `netguard.py` | Python's own test calls `64:ff9b::a00:5` public; it leads to 10.0.0.5. Coffee's handles it | Security code that we own, with tests that must stay | Medium |
| Robots rules | **ADOPT** Protego 0.7 | 25 of 26 checks passed, most of them from RFC 9309 (`lib_robots`). The miss is a file that starts with a byte order mark, which we would strip first | What to do when robots.txt is down stays our rule | Low |
| Retry | **BUILD**, about 20 lines | No library, by its settings alone, gives up when told to wait longer than allowed. httpx-retries does keep to a total time, by cutting its last wait shorter than the publisher asked. Each needed 13 to 20 lines of ours (`lib_retry`) | We own the arithmetic. tenacity is the fallback | Low |
| Shared pace | **BUILD** on SQLite, about 15 lines | Two processes kept the gap, and a killed one blocked nobody (`lib_limits_shared`). So did pyrate-limiter with its file lock, and filelock with a small file. SQLite is there already for checkpoints, and adds no package. `limits` needs a server | One machine only | Low |
| Pace across machines | **DEFER** | No project runs one source on two machines today | Until then, each machine is given a share of the quota | None |
| Configuration | **ADOPT** pydantic 2.14 | Names every mistake with the path to it, and exports a JSON Schema for editors (`lib_config`) | Accepts `"1"` for a number unless told to be strict | Low |
| YAML | **WRAP** PyYAML 6.0 | Keeps the last of two equal keys without a word, so we add a loader that refuses, 10 lines | `no`, `on` and dates still need quotes; validation catches them | Low |
| Plan and digest | **BUILD** | Adding a source left the digest of another alone; changing an address moved it (`factory`) | The digest's rules become a promise | Medium |
| Registered components | **BUILD**, a table in code | The only way tried in which nothing unlisted can run (`lib_plugins`) | An outside plugin needs a change here. Entry points can come later, filtered by the same table | Low |
| Paging | **BUILD** five shapes: one file, link, number, offset, cursor | They cover 138 of the 207 sources in three real catalogs (`real_sources`). dlt's and Airbyte's readers know more shapes, and hand on records and not pages | A new shape needs a component | Medium |
| Finding a file's address on a page | **BUILD**, after the first move | 11 of the 207 sources need it | Publishers change their pages | Medium |
| Pages that need a browser, and forms sent by POST | **DEFER**, and leave them where they are | 47 and 4 of Health's 190 sources | Health keeps its own reader for these, so its fetch code doesn't go away | None here |
| Checkpoints and receipts | **BUILD** on SQLite | Killed between saving the bytes and noting it, the next run finished and asked for one page again (`factory`) | The store's format must be migrated with care | Medium |
| Files | **BUILD** on the standard library | Writing beside the file and then `os.replace` never showed half a file, and our code syncs to disk before it reports success. No library tried does. fsspec's plain write showed half a file. obstore held 101 MiB in memory for a 100 MiB write that must not replace an existing file (`lib_storage`) | Local disks only | Low |
| Object storage | **DEFER** obstore or fsspec | No project needs Preamble to write to a bucket yet | The store is one small interface, so it can be added | None |
| Paid calls | **EXTEND** Wine Registry's client | It notes the call before sending it, and never sent a doubtful one again the same day (`lib_spend`) | Four gaps to close first. A key that the provider repeats in JSON-escaped form is **saved to a file**. It buys again after one day, books a late credit to the wrong month, and two data folders each buy the same item | Medium |
| ZIP files that a person picks | **BUILD** on `zipfile` | Python alone unpacked 64 MiB from a small file. A 25-line reader with limits refused it (`lib_archives`) | One lie is still believed: a member that states a false size with a matching checksum is cut to that size without an error | Low |
| Receipt | **BUILD** a small JSON record, which is also the manifest of its files | 28 lines. Frictionless can carry the same facts, with 38 packages. BagIt moves the file and has no place for one part's source (`lib_descriptor`) | One more format. A Data Package could be exported from it | Low |
| Handing over | **BUILD** a handshake that names no consumer, and a small bridge for each | A second, made-up consumer used it unchanged (`handoff`) | One more interface to keep stable | Medium |
| Covenant | **EXTEND** it by one public function | 22 of 26 joint questions pass, as they do by the best route that exists today (`handoff`). The four others are Covenant's own gaps | Until it's there, the bridge uses public names that Covenant doesn't document | Low |
| Scheduling | **DEFER** | Cron and GitHub Actions already run these jobs | There is no page that shows every run | None |
| A network service with a job queue | **DEFER** | Every spike ran as one local process, and Content Engine's files must stay on one machine | The specification describes an HTTP API. The plan and the receipt are made so that one can be added | None |
| Traces and metrics | **DEFER** OpenTelemetry and OpenLineage | The log of attempts answers today's questions | | None |

## What it costs, and what would change the answer

- **The cost:** about 2,000 lines of security-sensitive code, and as many again of tests, with one maintainer. The reason to accept it is that the
  same rules already exist in four places, disagree with each other, and have to be fixed four times.
- **Look at Scrapy and other crawlers again** if most sources become large crawls of many linked pages. That was read about
  and not measured.
- **Choose Airbyte's CDK instead** if the projects want records from hundreds of ready-made connectors, and stop needing
  the publisher's original pages.
- **Don't expect Health's fetch code to disappear.** About two thirds of its sources fit, and its browser sources don't.
- **Stop and keep the five fetchers** if the first two projects to move don't end up with less code of their own.
