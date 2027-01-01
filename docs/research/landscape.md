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
