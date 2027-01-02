# What exists already

What each tool is, who keeps it going, and what it could do for Preamble. Checked on 1 January 2027.

**Read or measured?** Everything on this page was read: on PyPI, in the tools' documentation or in their source.
"Measured" in the last column of the first table means that the tool was also run, and
[spike-results.md](spike-results.md) says what it did. A tool with no measurement is here on its documentation alone,
and nothing on this page is proof that a feature works.

## The ten named candidates

| Tool | What it is | Version, and releases in 2026 | Licence | Needs | Run here? |
|---|---|---|---|---|---|
| [dlt](https://dlthub.com/docs) | Python library that loads APIs and files into tables | 1.34.0, 41 | Apache-2.0 | 28 direct dependencies | Measured |
| [Airbyte Python CDK](https://docs.airbyte.com/platform/connector-development) | Library for connectors, most written as one YAML manifest | 7.53.0, 279 | MIT | 43 direct dependencies | Measured |
| [Scrapy](https://docs.scrapy.org/) | Web crawling framework | 2.20.0, 11 | BSD-3-Clause | 26 direct dependencies, among them Twisted | Measured |
| [Pooch](https://www.fatiando.org/pooch/) | Downloads a file and checks its hash | 1.9.0, 1 | BSD-3-Clause | 3 direct dependencies | Measured |
| [Frictionless](https://framework.frictionlessdata.io/) | Describes and checks tabular files | 5.21.0, 6 | MIT | 21 direct dependencies | Measured as a receipt format only, because it doesn't collect |
| [Apache NiFi](https://nifi.apache.org/) | A server that moves data through flows drawn in a browser | 2.13.0 | Apache-2.0 | Java 21, a server that stays on, 850 MB download | Read only |
| [Meltano](https://docs.meltano.com/) and [Singer SDK](https://sdk.meltano.com/) | Runs small programs that send records to each other | 4.5.0, 15, and 0.55.0, 45 | MIT and Apache-2.0 | 30 and 20 direct dependencies | Singer SDK measured, Meltano read |
| [Kestra](https://kestra.io/docs) | A server that runs workflows written in YAML | 2.1.3 | Apache-2.0 | Java, PostgreSQL or MySQL, [4 GiB of memory](https://kestra.io/docs/administrator-guide/requirements) | Read only |
| [Bento](https://warpstreamlabs.github.io/bento/) | One program that streams data as a YAML file says | 1.22.0 | MIT | A 237 MiB binary | Measured |
| [Dagster](https://docs.dagster.io/) | Schedules and records data jobs | 1.13.35, 62 | Apache-2.0 | 31 direct dependencies, a web server and a daemon | Read only |

NiFi and Kestra weren't run: no container could start on the machine that ran the experiments. Dagster and Meltano weren't
run because neither fetches anything itself. Dagster runs your code, and Meltano runs Singer programs.

### What each one teaches

- **dlt:** defaults for every endpoint, which one endpoint can override. Preamble's profiles work the same way.
- **Airbyte CDK:** a published schema for a source's YAML, with components named by type. It can also
  [copy files as they are](https://docs.airbyte.com/platform/connector-development/config-based/understanding-the-yaml-file/file-syncing).
- **Scrapy:** robots rules, pacing and a stop rule as settings of the crawler and not of each spider.
- **Pooch:** how small the plain case can be: an address, a hash and a folder.
- **Frictionless:** a file's path, size, hash, source and licence in one JSON document.
- **NiFi:** stored content is [never changed in place](https://nifi.apache.org/nifi-docs/nifi-in-depth.html), and every event
  points at it. That is why replaying costs no copy.
- **Singer:** state is a message in the stream, so any program can store it.
- **Kestra:** it [refuses a replay](https://kestra.io/docs/concepts/replay), and says why, when the definition has changed.
  Preamble's checkpoints do the same when the plan changes.
- **Bento:** a source can be one file that needs no code, paging included.
- **Dagster:** [a version on every output](https://dagster.io/docs/guides/build/assets/asset-versioning-and-caching), so
  "has this changed?" is answered from the record.

None of the pages read for NiFi, Kestra, Dagster or Meltano describes robots.txt or a guard against private addresses.

## Also considered

| Tool | Why it isn't a candidate | Worth borrowing |
|---|---|---|
| [Apache Camel](https://camel.apache.org/) | Java, and a route would still need all of our rules | Its [store of what was seen already](https://camel.apache.org/components/next/eips/idempotentConsumer-eip.html), and how openly it documents what a crash does to it |
| [Temporal](https://docs.temporal.io/) | A server, and [2 MB for one message](https://docs.temporal.io/self-hosted-guide/defaults), so files go elsewhere | Steps that are repeated from a record |
| [DBOS](https://docs.dbos.dev/architecture) | Checkpoints through a database for a need that one SQLite file covers | Return a finished step's answer and don't do it again |
| [BagIt](https://www.rfc-editor.org/rfc/rfc8493.html) | A folder format: it has no place for a request, its time or its policy | "Complete" and "valid" as two separate questions |
| [OpenLineage](https://openlineage.io/docs/spec/object-model) | An event format that needs something to receive the events | A receipt could be sent as such an event later |
| [Orchestra](https://docs.getorchestra.io/docs/core-concepts/tasks) | A hosted service that starts other tools. Preamble mustn't need one to run | Tasks that name what they wait for |
| `advocate` | Guards `requests` against private addresses. Last release 2020 | Nothing |

## Libraries, by job

| Job | Looked at | Notes |
|---|---|---|
| HTTP | httpx 0.29, [httpx2](https://httpx2.pydantic.dev/) 2.18, httpcore 1.0.9, httpcore2 2.18, aiohttp 3.14, urllib3 2.8, requests 2.34, niquests 3.21 | httpx2 is [a fork](https://pydantic.dev/docs/httpx2/get-started/migration/) of httpx that Pydantic maintains. httpcore's last release was in April 2025 |
| Retry | tenacity 9.2, stamina 26.2, httpx-retries 0.6, urllib3's `Retry` | All four measured |
| Rate limits | limits 5.8, pyrate-limiter 4.6, aiolimiter 1.3, filelock 4.7, SQLite | aiolimiter limits one process only, so it wasn't run |
| robots.txt | Protego 0.7, Python's `urllib.robotparser`, Coffee's own rules | All three measured |
| Configuration | pydantic 2.14, jsonschema 4.26, msgspec 0.23 | All three measured |
| YAML | PyYAML 6.0, ruamel.yaml 0.19, strictyaml 1.7 | strictyaml's last release was in 2023 |
| Plugins | pluggy 1.7, stevedore 5.10, Python's entry points, a table in code | All four measured |
| Storage | fsspec 2026.9, obstore 0.12, cloudpathlib 0.26, smart-open 10.1, plain files | The first two and plain files measured, on a local disk only |
| Commands and logs | Typer 0.35, Click 8.5, structlog 26.1, Python's `argparse` and `logging` | Read only, and no need was found for more than Python's own |
| Receipts | Frictionless, BagIt 1.9, RO-Crate 0.17, in-toto 0.9, a small model of our own | RO-Crate describes research objects, in-toto describes builds. Neither was run |

## The five projects today

Read from their public repositories at the commits below. The fifth project is private. The experiments use one fact about it: it reads a
ZIP that its owner picks.

| Project | Ingestion and crawling | Where it runs | Where the files and the state are kept |
|---|---|---|---|
| [Health](https://github.com/jtouley/health-data-registry) `b62702a` | A crawler factory: adapter types, a block of settings for each source and named extensions. Harvests of papers, listing crawls that take days, sitemaps, a browser reader | GitHub Actions, where each job starts with an empty disk. Its server is a Hugging Face Space, and reads some publishers when it's asked a question | Private Hugging Face datasets, and a bucket through which one job hands its files to the next. A shared record holds the time of the last request to each host, and who refused |
| [Coffee](https://github.com/jtouley/coffee-data-tracker) `4b806b1` | One crawl job for each kind of shop, which can be run again and goes on where it stopped. An admin where a person starts, stops and pauses them | Google Cloud Run, set up with Terraform. GitHub Actions is the fallback | A Hugging Face dataset. Unfinished crawls wait in a Google Cloud bucket, and the admin's choices in Postgres |
| [QuantFlux](https://github.com/jtouley/quantflux) `c485b3a` | Covenant's fetcher and adapters, and a check for the contact address that the SEC wants | GitHub Actions | Private Hugging Face datasets, by Covenant's `push` and `pull` |
| [Wine Registry](https://github.com/jtouley/wine-registry) `ede1edf` | Outside files, a barcode lookup, and a paid API with a record of each call | The owner's computer, and a server at Hugging Face | A private Hugging Face dataset |
| [Covenant](https://github.com/jtouley/covenant) `424cf77`, not one of the five | A fetcher, checkpoints and two adapter types, which leave it once QuantFlux has moved | Inside a project | A store interface with two forms: Hugging Face datasets, and a folder |

### Everything that would move

Every code and settings file of the five repositories above is listed by `spikes/census/count.py`, 776 in all. Each has one
verdict in [spikes/census/](../../spikes/census/): it moves, it stays, or it's split, and then every function, table, job or block in it has
one. The script fails when one is missing or named twice. Comments count as lines.

<!-- spikes:moving -->

| Lines of code | Coffee | Covenant | Health | QuantFlux | Wine Registry | All |
| --- | --- | --- | --- | --- | --- | --- |
| Crawlers | 1,650 | 39 | 7,383 | 85 | 15 | 9,172 |
| Runs | 2,531 | 534 | 4,059 | 148 | 54 | 7,326 |
| Readers | 1,684 | 221 | 2,358 | 346 | 260 | 4,869 |
| Storage | 970 | 67 | 2,248 | 56 | 788 | 4,129 |
| Reporting | 2,300 | 53 | 1,441 | 194 | 0 | 3,988 |
| Rules and pace | 2,025 | 20 | 1,601 | 7 | 24 | 3,677 |
| Connections | 337 | 329 | 1,975 | 9 | 0 | 2,650 |
| Configuration | 373 | 170 | 1,817 | 94 | 108 | 2,562 |
| Paid calls | 662 | 0 | 1,161 | 0 | 475 | 2,298 |
| Browser | 0 | 0 | 1,716 | 0 | 0 | 1,716 |
| Schedule | 1,017 | 0 | 458 | 100 | 0 | 1,575 |
| State | 20 | 0 | 475 | 9 | 15 | 519 |
| **To Preamble** | 13,569 | 1,433 | 26,692 | 1,048 | 1,739 | 44,481 |
| **To a control plane** | 2,536 | 82 | 634 | 53 | 23 | 3,328 |
| **Stays** | 46,664 | 35,260 | 98,141 | 21,856 | 30,826 | 232,747 |

<!-- /spikes:moving -->

- **The lines are counted. The verdicts are judged,** by agents that read the code under the same instructions. All the files that stay and
  mention a network library or a schedule were looked at again. A separate count with `wc` gave the same totals, to one line.
- **Not in it:** tests, lists in CSV files, data contracts, dbt models and documents. Settings in Health's 190 catalog files were read as
  needs and not counted as lines.
- **It isn't Preamble's size.** The same rule stands in several projects, and is needed once.
- **Control** is what starts, pauses and picks. Most of it is in Coffee's admin, and it doesn't go into Preamble. It stays where it is until
  there is a control plane to share.

**Two earlier versions of this page were wrong.** They counted 6,800 and then 25,224 lines in files that were picked by hand. That
left out Coffee's admin and every schedule and workflow.

**Much of it is tied to the rest of its project.** Health's checkpoint is 230 lines, and importing it loads 17,317 more of Health. Its
connection code loads 18 (`spikes/extraction.py`).

They don't agree on everything. When a publisher's robots.txt answers with a server error, Health fetches anyway and says
so in its documentation, and Coffee doesn't fetch. The maintainer's answer is a setting for each
source, which [ADR 0001](../adr/0001-acquisition-architecture.md) records.

### What the projects need

Agents listed 552 separate needs in that code, and 535 fit into 55 words. **This is a checklist for each move and not the design.** Which of these Preamble answers in its core, by an extension or not at all is in [the
spec](../adr/0001-acquisition-architecture-spec.md#what-the-core-leaves-out), whose own words are fewer and were tried. The words here were only sorted.

The numbers are how many needs of each project's code a word answers (`spikes/census/needs.json`).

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
