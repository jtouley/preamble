# Evaluation matrix

How each candidate compares on the ten criteria, as of 1 January 2027. The facts behind it are in
[spike-results.md](spike-results.md). The scores are judgements, and this page says what each one rests on.

## Read this before the scores

- **The prototype is not a fair competitor.** Whoever wrote "Composed" also wrote the 24 questions. Its result shows
  that the combination can be made to work. It doesn't show that it's better than tools with years of use behind them.
- **The scores compare tools. They don't choose where the code comes from.** Covenant's and Health's fetchers come second and
  third, ahead of every outside tool, and [build or adopt](build-vs-adopt.md) starts from them. Storage away from the machine
  and crawls of many pages weren't scored.
- **A score of 0 to 3:** 0 is that it can't, or works against it. 1 is that most of it would be our own code. 2 is that
  it does most of it. 3 is that it does it with its own settings.
- **The weights** were set before anything was measured, in the discussion that this work started from, which isn't
  public. Two of its headings are split here to
  match the criteria of this study, and their totals are unchanged.
- **"Fit with the five projects"** comes from that discussion too. It's how much of what the five do today a candidate
  would take over.

<!-- spikes:scorecard -->

|  | **Total** | Configuration and extension (15) | Another source by configuration (5) | Original bytes (10) | Covenant handoff (10) | Publisher's rules (8) | Security and privacy (7) | Checkpoint, repeat, replay (15) | Fit with the five projects (10) | Dependencies and operation (10) | Licence and maintenance (5) | Time and memory (5) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Composed | **88** | 3 | 3 | 3 | 2 | 3 | 3 | 3 | 2 | 2 | 2 | 3 |
| Covenant | **72** | 2 | 3 | 3 | 3 | 1 | 1 | 3 | 1 | 2 | 2 | 2 |
| Health | **62** | 2 | 2 | 2 | 1 | 2 | 2 | 2 | 1 | 2 | 2 | 3 |
| Bento | **58** | 3 | 3 | 2 | 1 | 1 | 1 | 2 | 1 | 1 | 3 | 1 |
| Airbyte CDK | **57** | 3 | 3 | 1 | 1 | 1 | 2 | 2 | 1 | 1 | 2 | 2 |
| Coffee | **52** | 1 | 1 | 3 | 1 | 2 | 2 | 1 | 1 | 2 | 2 | 2 |
| Scrapy | **51** | 1 | 1 | 3 | 1 | 2 | 1 | 1 | 1 | 2 | 3 | 2 |
| dlt | **50** | 3 | 3 | 1 | 1 | 0 | 0 | 1 | 1 | 2 | 3 | 2 |
| Pooch | **49** | 1 | 1 | 3 | 1 | 0 | 1 | 1 | 1 | 3 | 2 | 3 |
| Singer SDK | **28** | 1 | 1 | 0 | 0 | 1 | 1 | 1 | 0 | 2 | 3 | 0 |

<!-- /spikes:scorecard -->

**How much the weights matter.** This is where each one comes with 5,000 random sets of weights, each between a third and
three times the one above:

<!-- spikes:weighing -->

|  | Most frequent place | Places seen |
| --- | --- | --- |
| Composed | 1 (100%) | 1 to 1 |
| Covenant | 2 (94%) | 2 to 6 |
| Health | 3 (67%) | 2 to 6 |
| Bento | 4 (31%) | 2 to 9 |
| Airbyte CDK | 5 (30%) | 2 to 9 |
| Coffee | 6 (25%) | 2 to 9 |
| Scrapy | 7 (31%) | 3 to 9 |
| dlt | 9 (41%) | 2 to 9 |
| Pooch | 9 (35%) | 3 to 9 |
| Singer SDK | 10 (100%) | 10 to 10 |

<!-- /spikes:weighing -->

The first two hold, and so does the last. **Read third to ninth as a tie.**

## What each score rests on

**M** is measured in the spikes. **R** is read in documentation or source, and not tried.

### Configuration, extension, and a second source by configuration alone

- **Airbyte CDK, dlt, Bento (M):** one source is one document of data. A second source of the same shape needs no code.
- **Composed (M):** two more sources, of two other shapes, took 13 lines of YAML and no Python (`factory`).
- **Covenant (M):** a source is a catalog entry and a contract. The handoff spike added one with files only.
- **Health (R):** its crawler factory takes sources as declarations, inside its own package.
- **Scrapy, Singer SDK, Pooch, Coffee (M):** a source is Python code. One generic spider or tap could be written and
  then configured, and that is building a factory on top.

### Original bytes

- **Same bytes for files and pages (M):** Composed, Covenant, Scrapy, Bento. Pooch for files, which is all it does. Coffee
  for files: it reads pages too, and keeps none of them.
- **Health (M):** the same bytes where it got an answer. It fails the JSON question because that publisher wants a contact
  address, as the SEC does, and Health sends one fixed name. It also accepted a file that the publisher cut short.
- **Bento (M):** the same bytes, and a cut-short file was reported as success.
- **dlt, Airbyte CDK (M):** the same bytes for a file. A page is read into records, and the response isn't kept.
- **Singer SDK (M):** nothing is kept but records.
- Most of them ask for gzip and keep the file unpacked. That's fine if the receipt says so.

### Covenant handoff

- **Covenant (M)** has nothing to hand over. **Composed (M)** writes a receipt, and the handoff spike shows Covenant
  accepting a file that it fetched, by that receipt. Everything else would need the receipt and the bridge written around it.

### Publisher's rules

- **Robots rules by a setting (M):** Scrapy. **By design (M):** Coffee and Health.
- **When robots.txt is down (M):** Coffee stops. Health and Scrapy fetch.
- **A pace shared by two processes (M):** Covenant and Composed only.
- **`Retry-After` (M):** Airbyte CDK, Covenant, Health, Coffee and Composed wait at least as long as told. Covenant waits a
  minute or more, whatever it's told. The Singer SDK waits too, and fails that question only because it keeps no file.

### Security and privacy

- **Private addresses refused (M):** Health, Coffee, Composed, and Airbyte's CDK in its cloud mode.
- **A key sent on to another host by a redirect (M):** Pooch, Scrapy, dlt, Bento, Airbyte's CDK and the Singer SDK did
  this. The Singer SDK can be told not to follow redirects.
- **A redirect to a host that nobody approved (M):** Coffee follows it by design, because shops move. That is why it has 2
  and not 3.
- **Private data stays on the machine (M):** all of them can run with no hosted service. dlt's telemetry is on unless
  it's turned off (R).

### Checkpoint, repeat and replay

- **Resumes pages without asking again (M):** Covenant, Health, Bento and Composed.
- **The same run twice sends nothing (M):** Composed (`factory`). Pooch skips a file it has, if the hash is known (R).
- **Incremental state (R):** dlt, Airbyte and Singer are good at "only what's new", which is a different question from
  "finish what was interrupted".

### Fit with the five projects

How much of what the five do today each would take over. **3** is all of it, and nobody has that.

- **Composed: 2.** 138 of the 207 sources in three catalogs can be written as its configuration (M), and it has nothing for
  a page that needs a browser or a ZIP that a person picks.
- **The rest: 1.** Each could take the plain downloads. The publisher's rules, the receipts or the pages as sent would stay
  with each project (M, from the questions they fail).
- **Singer SDK: 0.** Every project needs the original file, and it keeps none (M).

### Dependencies, operation, time and memory

<!-- spikes:cost -->

|  | Packages | Installed | 13 KB file | 100 MiB file |
| --- | --- | --- | --- | --- |
| Covenant | 67 | 361 MiB | 1.0 s, 103 MiB | 1.4 s, 303 MiB |
| Health | 45 | 181 MiB | 1.3 s, 94 MiB | 1.1 s, 95 MiB |
| Coffee | 84 | 382 MiB | 0.4 s, 33 MiB | 0.6 s, 232 MiB |
| Composed | 10 | 11 MiB | 0.5 s, 43 MiB | 0.7 s, 43 MiB |
| Scrapy | 49 | 68 MiB | 1.4 s, 85 MiB | 1.3 s, 185 MiB |
| Airbyte CDK | 80 | 194 MiB | 2.2 s, 95 MiB | 1.7 s, 96 MiB |
| dlt | 45 | 40 MiB | 1.8 s, 90 MiB | 1.9 s, 91 MiB |
| Singer SDK | 27 | 29 MiB | not kept whole | not kept whole |
| Pooch | 8 | 3 MiB | 0.3 s, 36 MiB | 1.0 s, 36 MiB |
| Bento | 1 program | 237 MiB | 0.2 s, 239 MiB | 0.5 s, 489 MiB |

<!-- /spikes:cost -->

For Covenant, Health and Coffee, the packages are those of the whole project and not only of its downloader. Peak
memory is for the whole process, and the smallest Python process in the rig is about 30 MiB. The 100 MiB file shows
who holds a whole file in memory: Covenant, Coffee, Scrapy and Bento do. Time is for one machine, with a server on the
same machine, and only large differences mean anything.

### Licence and maintenance

All are MIT, BSD-3-Clause or Apache-2.0. Releases in 2026: Airbyte CDK 279, Singer SDK 45, dlt 41, Scrapy 11, Pooch 1.
Many releases mean active work, and for one maintainer they also mean many updates. The versions are in
[landscape.md](landscape.md).

## Candidates that were read and not run

No scores, because nothing here was measured. "Not described" means that the pages read don't mention it.

| Criterion | Apache NiFi | Kestra | Dagster | Meltano | Frictionless |
|---|---|---|---|---|---|
| A source by configuration | Flows, drawn and exported | YAML | Python, or YAML over a component that you write | YAML, where a tap exists | A descriptor, no collecting |
| Original bytes | Kept, for as long as the archive's limit allows | A download goes to storage as it is | Whatever your code does | No: records only | Describes a file and leaves it alone (M) |
| Publisher's rules | Not described | Not described | Your code | Depends on the tap | Not its job |
| Private address guard | Not described | Not described | Your code | Not described | Not its job |
| Checkpoint and replay | State for some sources. Replay while the content is kept | Replay from a step, refused if the definition changed | Retry from the failed step | Bookmarks | Not its job |
| Covenant handoff | A step that we write | A step that we write | Our Python | Not possible without the bytes | Its descriptor can carry a receipt (M) |
| What must run | Java server, 850 MB | Java, a database, 4 GiB of memory | Web server and daemon | Nothing between runs | Nothing |
| Licence | Apache-2.0 | Apache-2.0. A secrets manager is paid | Apache-2.0 | MIT | MIT |

**For one maintainer with five small jobs, a server that stays on costs more than the problem it solves.** All four
would still need our transport, rules and receipts inside them. If the projects outgrow cron and GitHub Actions, Dagster
or Kestra can start Preamble like any other program.
