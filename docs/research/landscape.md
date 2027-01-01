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
| Receipts | Frictionless, BagIt 1.9, RO-Crate 0.17, in-toto 0.9, a small model of our own | RO-Crate describes research objects, in-toto describes builds. Neither was run |

## The five projects today

The fetch code each project has, at the commit that was read. Lines include comments.

| Project | Fetch code | Lines | Commit |
|---|---|---|---|
| [Health](https://github.com/jtouley/health-data-registry) | `fetch.py`, `crawl.py`, `checkpoint.py`, `access.py` | 3,225 | `b62702a` |
| [Coffee](https://github.com/jtouley/coffee-data-tracker) | `http.py`, `netguard.py`, `ratelimit.py` | 2,112 | `4b806b1` |
| [QuantFlux](https://github.com/jtouley/quantflux) | `sec.py`, and Covenant's `lake/fetch.py` and `lake/checkpoint.py` | 178 and 457 | `c485b3a`, `424cf77` |
| [Wine Registry](https://github.com/jtouley/wine-registry) | `enrichment/vivino.py` | 803 | `ede1edf` |
| Content Engine | Reads a ZIP that its owner picks. The repository is private, so nothing from it stands here | | |

They don't agree on everything. When a publisher's robots.txt answers with a server error, Health fetches anyway and says
so in its documentation, and Coffee doesn't fetch. The maintainer's answer is a setting for each
source, which [ADR 0001](../adr/0001-acquisition-architecture.md) records.
