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

Read from their public repositories at the commits below. Content Engine is private, so nothing from it stands here beyond
that it reads a ZIP that its owner picks.

| Project | Ingestion and crawling | Where it runs | Where the files and the state are kept |
|---|---|---|---|
| [Health](https://github.com/jtouley/health-data-registry) `b62702a` | A crawler factory: adapter types, a block of settings for each source and named extensions. Harvests of papers, listing crawls that take days, sitemaps, a browser reader | GitHub Actions. Each job starts with an empty disk | Private Hugging Face datasets, and a bucket through which one job hands its files to the next. A shared record holds the time of the last request to each host, and who refused |
| [Coffee](https://github.com/jtouley/coffee-data-tracker) `4b806b1` | One crawl job for each kind of shop, which can be run again and goes on where it stopped | Google Cloud Run, as its weekly workflow file says. GitHub Actions is the fallback | A Hugging Face dataset. Unfinished crawls wait in a Google Cloud bucket |
| [QuantFlux](https://github.com/jtouley/quantflux) `c485b3a` | Covenant's fetcher and adapters, and a check for the contact address that the SEC wants | GitHub Actions | Private Hugging Face datasets, by Covenant's `push` and `pull` |
| [Wine Registry](https://github.com/jtouley/wine-registry) `ede1edf` | Outside files, a barcode lookup, and a paid API with a record of each call | The owner's computer, and a server at Hugging Face | A private Hugging Face dataset |
| [Covenant](https://github.com/jtouley/covenant) `424cf77`, not one of the five | A fetcher, checkpoints and two adapter types, which leave it once QuantFlux has moved | Inside a project | A store interface with two forms: Hugging Face datasets, and a folder |

**How much code that is, and where it would go.** `\*` marks a file that also holds work that stays in its project, such as
reading rows or picking shops. The last column is how much more of its own project a file loads when it's imported, as
counted by `spikes/extraction.py`. The lines include comments, and all of a `\*` file is counted.

<!-- spikes:extraction -->

| Part of Preamble | Where it is today | Lines | Lines each file brings along |
| --- | --- | --- | --- |
| Transport and address guard | Health: `fetch`. Coffee: `netguard`, `http`\*. Covenant: `lake.fetch` | 2,846 | 0 to 5,405 |
| Publisher's rules, pace, retry | Health: `access`, `crawl`\*, `retries`. Coffee: `ratelimit` | 2,667 | 827 to 17,547 |
| Checkpoints and saved state | Health: `checkpoint`, `handoff`\*, `landing`\*. Covenant: `lake.checkpoint` | 871 | 5,708 to 17,845 |
| Jobs: what to read, resume, keep | Health: `ingest`\*. Coffee: `connectors`\*, `control`\*, `ingest`\*. Covenant: `lake.ingest`\*. QuantFlux: `ingest`\* | 3,611 | 98 to 20,969 |
| Configuration factory | Health: `source_config`\*, `adapters`\*, `adapters._types`, `adapters.extensions`\* | 2,822 | 827 to 17,339 |
| Readers of files and APIs | Health: `adapters.https_file`\*, `adapters.https_csv`\*, `adapters.odata`\*, `adapters.socrata`\*, `adapters.archive`, `doi_harvest`\*, `eutils_harvest`\*, `openalex_harvest`\*. Covenant: `adapters.file`\*, `adapters.json_api`\*, `adapters.periods`. Wine Registry: `enrichment.outside`\*, `enrichment.openfoodfacts`\* | 4,107 | 1,723 to 21,273 |
| Crawlers | Health: `listing`\*, `site_crawl`\*, `sitemaps`\*, `crawl_jobs`\*, `editions`\*, `document_watch`\*. Coffee: `sitemap`, `adapters.shopify`\*, `adapters.woocommerce`\*, `adapters.squarespace`\*, `adapters.square_online`\*, `adapters.generic`\*, `importers`\* | 6,209 | 1,776 to 28,424 |
| Browser reader | Health: `browser_fetch` | 1,288 | 3,353 |
| Paid calls | Wine Registry: `enrichment.vivino`\* | 803 | 1,723 |
| **All** |  | **25,224** |  |

<!-- /spikes:extraction -->

**An earlier version of this page was wrong.** It counted about 6,800 lines, because it looked only at the files that open
connections, and it didn't say where the projects keep anything.

They don't agree on everything. When a publisher's robots.txt answers with a server error, Health fetches anyway and says
so in its documentation, and Coffee doesn't fetch. The maintainer's answer is a setting for each
source, which [ADR 0001](../adr/0001-acquisition-architecture.md) records.
