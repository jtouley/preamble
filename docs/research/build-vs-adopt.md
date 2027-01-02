# Build or adopt

**Recommendation: take the ingestion and crawling code out of the five projects, and make it one package. Covenant and a
control plane plug into it.** Health's crawler factory is the frame. Covenant's fetcher and checkpoints, Coffee's address guard and
crawl jobs, and Wine Registry's record of paid calls go into it. Outside libraries fill only the gaps. No framework that was
tried can be adopted whole.

This is a recommendation for the maintainer's review, dated 1 January 2027 and brought up to date on 2 January, after a [prototype of the
design](spike-results.md#the-prototype-of-the-design). Nothing has been built for production.

**It replaces two earlier versions of the same day.** They compared outside tools well and read the projects badly. The first missed
most of their ingestion code, and the second Coffee's admin and every schedule. Since then all their files have been listed
and judged.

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

## What comes from each project

Each one is right about something, and none is right about everything. That's why the parts are joined, and no project's
code becomes the service as it stands.

| From | What moves | What has to be fixed or added on the way |
|---|---|---|
| Health | The factory: adapter types, a strict block of settings for each, named extensions. Connections, scope rules, saved pages, the record of who refused, the crawls | Takes a file cut short as whole. Fetches when robots.txt can't be read. Its pace holds for one process and, by a shared record, between jobs that take turns |
| Coffee | The most complete address check, stopping when robots.txt is down, one crawl job per kind of shop that goes on where it stopped | No checksums. Follows redirects to other hosts by design. Its shop readers parse products and keep no page |
| Covenant | The pace shared by processes, checkpoints that were tested, adapters for files and paged JSON, the store interface | No robots rules, no address check, and it holds a whole body in memory |
| Wine Registry | Writing down a paid call before sending it, and not repeating a doubtful one the same day | Written for one vendor. Buys again after one day. One data folder on one machine |
| QuantFlux | The contact check that the SEC asks for | The rest comes from Covenant |

**How much has to be accounted for:** [44,481 lines](landscape.md#everything-that-would-move) of the 280,556 in the four public projects and Covenant. That is a
checklist for the moves. It isn't a size to reach, and that a project has something isn't a reason to put it in the core.

**It can't be copied as it is.** Health's checkpoint is 230 lines, and importing it loads 17,317 more of Health
(`extraction`). Its connection code loads 18. So the work is to cut those ties, one part at a time, with each
project's tests going along.

**It can do the job.** With Health's own connection and address code under the factory, and no outside HTTP library, the
prototype answered all 24 questions (`moved_transport`). One thing was added: it counts the bytes.

## Component by component

**A framework that fails as a whole can still have a good part.** So each job is looked at by itself. Every row says ADOPT (use as is), WRAP (use behind our own small interface), EXTEND (start from existing code and add to
it), BUILD or DEFER. Burden is an estimate for one maintainer: **low** is version bumps and a few hours a year,
**medium** is one or two days a year, **high** is more.

| Component | Recommendation | Evidence | Tradeoff | Burden |
|---|---|---|---|---|
| HTTP connections, and the address and host guard | **EXTEND** Health's `fetch.py`, with Coffee's `netguard.py` | 24 of 24 with Health's code (`moved_transport`). Coffee's check knows more address forms: Python's own test calls `64:ff9b::a00:5` public, and it leads to 10.0.0.5 | Security code that we own, and own already. httpcore2 also passed all 24 (`composed`), and is the way out if Health's code becomes a burden | Medium |
| Robots rules | **ADOPT** Protego 0.7 | 25 of 26 checks passed, most of them from RFC 9309 (`lib_robots`). The miss is a file that starts with a byte order mark, which we would strip first | What to do when robots.txt is down stays our rule, with a setting | Low |
| Retry | **EXTEND** Covenant's, whose waits are counted over the whole run | No library, by its settings alone, gives up when told to wait longer than allowed. Each needed 13 to 20 lines of ours (`lib_retry`) | The projects' rules differ. Covenant's was chosen, and the prototype asks at the same moments (`quantflux`) | Low |
| Pace on one machine | **EXTEND** Covenant's, which processes share | Covenant's kept the gap between two processes, and Health's and Coffee's didn't (`pace_across`) | One more lock file or table | Low |
| Jobs, pace and payments across machines | **BUILD** one atomic operation, with a form for each store | Two machines kept one pace, and bought one thing once, on SQLite, Postgres and Hugging Face itself (`runners`, `live_hub`) | The one thing that everything rests on, so it has the most tests | Medium |
| Configuration | **EXTEND** Health's `source_config.py`, and read the project's own catalog. **ADOPT** pydantic 2.14 | Health's blocks refuse a misspelt key already. pydantic names every mistake and exports a JSON Schema (`lib_config`) | Health's file is 1,955 lines, and some of it describes rows, which stay with the project | Medium |
| YAML | **WRAP** PyYAML 6.0 | Keeps the last of two equal keys without a word, so we add a loader that refuses, 10 lines | `no`, `on` and dates still need quotes; validation catches them | Low |
| Plan and digest | **BUILD** | Health's checkpoint notices changed settings, and that is the nearest thing. Adding a source left the digest of another alone; changing an address moved it (`factory`) | The digest's rules become a promise | Medium |
| Registered components and extensions | **EXTEND** Health's table of adapter types and named extensions | The same idea as the only way tried in which nothing unlisted can run (`lib_plugins`) | Its extensions also shape rows. Only those that find, ask for or unpack a file move | Medium |
| Readers and paging | **EXTEND** Health's and Covenant's adapters. **BUILD** page number and cursor where they lack them | Five shapes cover 138 of the 207 sources in three real catalogs (`real_sources`) | Both read rows and pages in one pass. Preamble keeps the pages, and the rows stay with Covenant or the project | High |
| Crawls: listings, sitemaps, shops | **EXTEND** Health's `listing.py`, `site_crawl.py` and `sitemaps.py`, and Coffee's shop adapters | They run today. 41% of Coffee's shops fit as plain configuration (`real_sources`), and the rest need these | Choosing and scoring links stays in the projects | High |
| Pages that need a browser | **EXTEND** Health's `browser_fetch.py`, last, and as an optional part | 47 of Health's 190 sources need one | A browser is a large thing to install, so nobody else should have to | High |
| Jobs that go on where they stopped | **EXTEND** Health's `ingest.py` and Coffee's `connectors.py` | Both resume, flush while they run, and stop at a time limit (read, not measured) | The two most entangled parts | High |
| Checkpoints and receipts | **EXTEND** Covenant's and Health's checkpoints. **BUILD** the receipt | Killed between saving the bytes and noting it, the next run finished and asked for one page again (`factory`) | The store's format must be migrated with care | Medium |
| Files on this machine | **EXTEND** Covenant's `store.py` | Files named by hash, as Health and QuantFlux have them too. Writing beside the file and then `os.replace` never showed half a file (`lib_storage`) | | Low |
| Files and state off this machine | **WRAP** `huggingface_hub`'s commits. **ADOPT** Postgres where a project has one | An empty machine went on where the last one stopped, live. The client has two habits that had to be covered: it skips a commit that changes nothing, and it waits without a limit (`live_hub`) | Coffee's Google Cloud bucket needs a form of its own, and wasn't tried | Medium |
| Paid calls | **EXTEND** Wine Registry's client | It notes the call before sending it (`lib_spend`). The prototype keeps that note where all machines see it, and buys nothing more until an unclear charge is settled (`runners`) | A person has to look at the provider's bill after a crash | Medium |
| ZIP files | **EXTEND** Health's `archive.py`, and a limit on size for a file that a person picks | Python alone unpacked 64 MiB from a small file. A 25-line reader with limits refused it (`lib_archives`). Health's reader was read and not measured | One lie is still believed by the 25-line one: a member that states a false size with a matching checksum is cut to that size without an error | Low |
| Handing over | **BUILD** a handshake that names no consumer, and a small bridge for each | A second, made-up consumer used it unchanged (`handoff`) | One more interface to keep stable | Medium |
| Covenant | **EXTEND** it by one public function, and take its fetcher, checkpoints and adapters out once QuantFlux has moved | 22 of 26 joint questions pass, as they do by the best route that exists today (`handoff`). The four others are Covenant's own gaps | Until it's there, the bridge uses public names that Covenant doesn't document | Low |
| Jobs, schedules and the files that platforms want | **BUILD** a generator. **EXTEND** Coffee's run records and guards | One file gave 17 real jobs their schedule, limits and permissions, for Terraform and for GitHub (`control`) | The platforms still start the jobs. The generated files have to be checked in CI | Medium |
| Control plane | **BUILD** only the plug: three documents. Coffee's admin stays Coffee's | It was swapped for another, and left out, with no change to Preamble (`control`) | One more interface to keep stable. Others get no page until someone builds one | Low |
| Traces and metrics | **DEFER** OpenTelemetry and OpenLineage | The log of attempts answers today's questions | | None |

## What it costs, and what would change the answer

- **The cost:** moving code out of four running projects, with their tests, is slower than writing a small library. No
  estimate of its size is given, because none was measured. The reason to accept it is that this code already handles what real
  publishers do, and that a rule fixed once is then fixed for all.
- **The saving has to be visible.** After each move, count the ingestion lines that the project still has. If the first two
  projects to move don't end up with less, stop.
- **Look at Scrapy and other crawlers again** if the crawls turn out to be too entangled to move. Large crawls were read
  about and not measured.
- **Choose Airbyte's CDK instead** if the projects want records from hundreds of ready-made connectors, and stop needing
  the publisher's original pages.
