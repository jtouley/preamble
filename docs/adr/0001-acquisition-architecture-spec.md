# Spec: what Preamble promises, and the words for it

Part of [ADR 0001](0001-acquisition-architecture.md). Proposed on 2 January 2027. A prototype of it runs in
[spikes/factory/](../../spikes/factory/) and [spikes/boundary/](../../spikes/boundary/), and every table here with a check mark comes from its results.
Nothing is built for production.

Two rules stand above the rest:

1. **One codebase.** When a project has moved, its own copy is deleted, and its CI refuses new code that asks a publisher by itself.
2. **No regressions.** What a project does today it does afterwards, until the maintainer decides otherwise for that one case.

## One source, from catalog entry to accepted load

The worked example is a company's filings. It's used throughout this page.

| Step | Where it's written | What it says |
|---|---|---|
| **Catalog entry** | `catalog/company-facts.yaml`, which Covenant reads too | `endpoint_template: https://facts.example/facts/CIK{cik}?as_of={as_of}`, `max_bytes`, `requests_per_second`, `terms` |
| **Source** | `preamble.yaml` | `format: json`, `partition_by: [cik, as_of]`, defaults of the project: `keep_days: 90`, who is asking |
| **Plan** | `preamble plan company-facts --set cik=320193 --set as_of=2026-12-31` | Every value with its line, the parts with their versions, and a digest over all of it. No secret, no request |
| **Agreement** | The project's bridge | The plan, the binding and the contract fit together. Otherwise it ends here, with 0 requests |
| **Job** | Shared state | One for project, source, partition and run. Leased to whoever works on it |
| **Requests** | The engine | robots.txt, then a turn, then the request. Each answer is saved with the next proposal before the next request goes out |
| **Receipt** | Shared state | Written in one step with the end of the job and the new mark, and only if the read is whole |
| **Evaluation** | The bridge's own state | Covenant took it, or not, with a reason and how far it was checked |

## How the values combine

| Level, from the widest | Written by |
|---|---|
| 1. built in | Preamble. The same as Covenant's, so an entry that says nothing means the same to both |
| 2. `ingest.crawl`, 3. `defaults`, 4. `profiles.X` | The project |
| 5. the catalog entry | The project, about the publisher |
| 6. `sources.X` | The project |
| 7. a choice | A person, through the control plane. Not part of the plan's digest, and named in the receipt |

- **A limit can only be tightened.** `hosts`, `max_bytes`, `max_seconds`, `max_requests`, `requests_per_second`, `max_wait_s`, `robots`,
  `robots_unreadable`, `may_store`, `keep`, `keep_days`, `stays`, `deletion`, `echoed_secret`, `reacquire`. A source or profile that asks for more is refused. A
  catalog entry or a choice that allows more changes nothing, since it says what is possible and not what is wanted.
- **For an option the most specific level wins.** `user_agent_env`, `quota_group`, `time_limit_s`, `retry_waits_s`, `resume_within_s`. The project
  sets these. A choice can't, so a control plane can neither give a source a pace of its own nor shorten its waits.
- **What is built in isn't a limit on the project.** It's what holds when nobody said anything.
- **A run fills slots and nothing else.** `parameters` names them, each with a type or a pattern. `--set max_bytes=…` is refused.
- **Unknown words, words given twice and keys typed in place of a variable's name** are refused, and the value isn't repeated in the message.

## The six places for code

| Place | It answers | Comes with Preamble |
|---|---|---|
| `request` | What is asked first, given the parameters and how far we got | `template`, `handle` (a file that a person picked) |
| `pages` | What comes after this page | `single`, `link`, `number`, `offset`, `cursor` |
| `discovery` | Which partitions there are, read from another source's receipt | `from_receipt` |
| `incremental` | From where to ask, and the new mark after a page | `newest` |
| `completion` | What is missing at the end. Without its consent there is no receipt | `ended`, `counted`, `sha256` |
| `storage` | Keeps, finds and deletes files by their hash | a folder, a Hugging Face dataset |

The first five are parts that YAML names by ID. Storage is chosen by where a run happens and not by a source. The interfaces are
[60 lines](../../spikes/factory/parts.py). A part registers with an ID and a version, and `extensions: {pages.export_job: 1}` in `preamble.yaml`
says what a project counts on. A missing part, another version or an ID that two packages claim is refused.

**A part is never given a connection or a key.** It returns what it would like to have sent. The engine then checks the host, HTTPS, the address, robots.txt, the
pace, the number of requests and the price, adds the secret, and sends it. A part that opens a connection by itself ends the run
(measured: `rogue_elsewhere`, `rogue_plain_http`, `rogue_itself`, `rogue_curious`). This catches mistakes and not attackers: a part is installed code and is reviewed as such.

**What doesn't go together** is refused before the first request. A part says what it needs and gives, and the rest are rules:

<!-- spikes:illegal -->

| Together | Refused, because |
| --- | --- |
| Pages that are read from JSON, and `format: bytes` | gauges: pages.offset needs ['json'], and this source has ['bytes', 'kept', 'pages'] |
| A checksum for one file, and a source in pages | gauges: completion.sha256 needs ['one_file'], and this source has ['json', 'kept', 'pages'] |
| `incremental` by a field, and `format: bytes` | gauges: incremental.newest needs ['json'], and this source has ['bytes', 'kept', 'one_file'] |
| Terms that allow no copy, and `keep: bytes` | gauges: the terms allow no copy, so `keep: fingerprint` has to be said |
| A price, and retries | gauges: a paid request is never sent again by itself, so `retry_waits_s` has to be [] |
| Every copy to be deleted, and no `keep_days` | gauges: every copy has to be deleted, so `keep_days` has to say when |
| A price, and `keep: fingerprint` | gauges: a paid answer that isn't kept would be bought again |
| A POST, and pages that change the address | gauges: a POST is sent once, so it can't be paged by changing its address |
| A file that a person picked, and pages | gauges: a file that a person picked is read once, so it has no pages and no next time |
| A list that comes from a source which waits for this one | gauges needs readings needs gauges |
| `partition_by` something that isn't a parameter | gauges: `partition_by` names something that isn't a parameter |
| A key typed where a variable's name belongs | gauges: a field for a secret holds the name of a variable |
| A header named like a secret, among the ordinary ones | gauges: a header is named like a secret, so it belongs in `secret_headers` |
| A key in the address | gauges: the address carries a credential. Name its variable in `secret_parameters` |
| An address outside `hosts` | gauges: evil.example is not in `hosts` |
| A part that nobody registered | pages: nothing is registered as os.system |
| A word that Preamble doesn't know | sources.gauges.robot: Extra inputs are not permitted |

<!-- /spikes:illegal -->

## Secrets

- **A secret is named, and never written.** `secret_headers: {X-Api-Key: EDGE_KEY}`. Its value is read when a run starts, and one under 8 characters
  is refused, because it couldn't be found again in an answer.
- **It goes to the source's own host only,** and not where a redirect or a next link points. A parameter of the same name in a next link is taken out, and ours is added
  for its host. In a redirect to another host it stays as it was given, because it can be part of a signature.
- **An answer that repeats it is not stored.** It's looked for before the file is put away, as it stands and in the ways that an address, JSON, HTML or Base64 write it. By default the run fails with
  `secret_echoed`. A source can say `echoed_secret: strip`. Then a copy is kept in which it is replaced by `[removed]`, and the receipt has the checksum
  of what was sent beside that of what was kept. So keeping bytes unchanged gives way to keeping a key out of a store, and the receipt says so.
- **Notes and messages** hold hosts, paths and reasons from a list. They never hold an answer's text. Of a part that breaks they name the file and the line.

## Who owns a run

**Preamble is a service by what it promises about a job, and not because a server runs.** A laptop, a GitHub workflow, a Space and a Cloud Run job each
call the same library or command. They share a state, and nothing else.

| Question | Answer |
|---|---|
| **Which job is it?** | Project, source, partition and the run's name, as one ID. Whoever starts the same again gets the same job. A scheduler names a run by its slot, such as `weekly-2027-W01` |
| **Who works on it?** | Whoever holds its lease, five minutes unless it's renewed. Another start is told `already_running` |
| **What if it dies?** | When the lease is over, the next start goes on after the last saved answer, while the checkpoint is young enough. Nobody restarts it by itself: that is the scheduler's part |
| **What if it only seemed dead?** | Each takeover raises a number on the job, and every write checks it. The old one is told `lease_lost` and writes nothing |
| **How is it stopped?** | `cancel` from any machine. The worker hears it before its next request, and on Hugging Face within about a second. No receipt is written, and a cancelled run isn't picked up again |
| **Who keeps the pace?** | The state. Each request has a turn, counted for the publisher's site or a named `quota_group`, whoever asks. Where a change is slow, turns are taken for 30 seconds at once, and what isn't used is given back. A turn that passed while the store answered is taken anew |
| **What if the publisher says to wait?** | That is written down for everybody. A machine that has turns already hears it within about a second of that, and its turns are void |
| **Who pays?** | A payment is reserved before the request goes out. If its outcome was never noted, nothing more is bought from that source and the amount counts against the budget, until a person looked at the provider's bill and said `settle` |
| **What if a run dies after it paid?** | The answer is used, by the same run or another one, however old it is. One purchase is one request for one partition, so a refresh next month is another partition. If the file is lost, the run stops and nothing is bought again |
| **What about upgrades?** | A job is finished by the main version that began it. Another one refuses it and says so. A changed plan is a new run |

Commands: `check`, `offer`, `plan`, `run`, `cancel`, `runs`, `expire`, `unclear`, `settle`. They end with 0 when it's done, 75 when it should be tried later, 1 when it
failed, was refused by the publisher or was cancelled, and 2 when the configuration is wrong.

**What outlives the process that was started:** the job and its progress up to the last checkpoint, the mark, the pace, reservations, the cancel. **What doesn't:** the request that was under way, and on Hugging
Face the answers since the last commit. Those are asked for again. A paid answer isn't among them, since it's committed by itself.

<!-- spikes:runners -->

| Question | SQLite | Postgres 16 | Hugging Face, live |
| --- | --- | --- | --- |
| Two machines start the same run at once. Is it read once? | ✓ | ✓ | ✓ |
| Started once more when it's done, is it the same receipt, with no request? | ✓ | ✓ | ✓ |
| Killed after two pages of five. Does another machine go on from there? | ✓ | ✓ | ✓ |
| A machine hangs, and another takes over. Can the first still write when it wakes? | ✓ | ✓ | ✓ |
| Cancelled from another machine, does it stop asking and leave no receipt? | ✓ | ✓ | ✓ |
| Two machines read one publisher, each its own source. Do they keep its pace together? | ✓ | ✓ | ✓ |
| Two machines want the same paid answer at once. Is it bought once? | ✓ | ✓ | ✓ |
| Killed after sending and before noting the answer. Is it bought again? | ✓ | ✓ | ✓ |
| Does the unclear charge count against the month's budget until then? | ✓ | ✓ | ✓ |
| Once a person has said that it wasn't charged, does the same run finish? | ✓ | ✓ | ✓ |
| Is a run that another main version began left alone, and one of a near version finished? | ✓ | ✓ | ✓ |
| Is it the same plan and result by hand, and from a scheduler with a control plane's choices? | ✓ | ✓ | ✓ |
| When the state can't be reached, is nobody asked anything? | ✓ | ✓ | ✓ |

<!-- /spikes:runners -->

`✓` passed, `✗` failed, `·` not asked. Every worker is a process of its own. They ran on one machine, so separate machines on real platforms are still to be shown.

### One operation, and who provides it

`change(keys, decide)` reads some documents, decides and writes them, all or nothing. Jobs, leases, turns, payments, marks and receipts use it and no other.

| Platform | State | What makes it atomic | Files |
|---|---|---|---|
| A laptop, a server with a disk | SQLite | A write transaction | A folder |
| GitHub Actions, Hugging Face Spaces | A private Hugging Face dataset | A commit names its parent, and is refused when somebody came first | The same dataset, in the same commit |
| Cloud Run | Postgres, the one Coffee has | A transaction under a lock | A bucket. In the test, a shared folder |

- **When the state can't be reached, nobody is asked anything.** The command ends with 75 and `state_unavailable`. This holds at the start and in the middle.
- **Two stores for one publisher share no pace.** So all jobs of a project that can read the same publisher use one state. Coffee's fallback in GitHub Actions needs the same Postgres, or
  has to be switched on by hand when Cloud Run is off.
- **Answers are collected on Hugging Face and committed every minute,** since each commit takes a moment. A payment, a receipt and a cancel never wait.
- **A dataset that isn't private is refused** before every use.

<!-- spikes:hub-numbers -->

| On the real Hub | Seconds |
| --- | --- |
| Commit of one note | 9.43 (8.1 to 13.91, of 10) |
| Commit of 50 notes | 9.67 |
| Commit of a 5 MB file | 10.02 |
| Commit of a 50 MB file | 15.57 |
| Ask whether anything changed | 0.05 (0.05 to 0.06, of 5) |
| Read one note | 0.11 (0.11 to 0.12, of 5) |
| 16 changes to one note, by 4 writers at once | 15.08 (8.39 to 18.74, of 16) |
| Squash the history | 0.28 |
| Delete a file for good | 0.54 |

<!-- /spikes:hub-numbers -->

**How long a commit takes changes from hour to hour.** In the first run of the same day one note took 0.39 s at the median, and 30 s at worst (`live_hub_first`). In this
run each took 8 s or more, and so did a commit by the client alone, without Preamble. Why isn't known. Three rules follow:

- **Nothing may count on a quick commit.** A lease is 300 seconds. After 45 seconds without a byte Preamble looks whether the commit went through, and tries again if it didn't.
- **Fewer commits.** What can wait goes along with the next one that can't.
- **A read that a person waits for** keeps its state in SQLite or Postgres, or is measured first. On the Hub it waits for a commit before its request.

## The control plane

It shares three documents with Preamble and no code, and it can be left out.

- **Offer:** the sources, their parameters, and the limits that a choice may tighten.
- **Choices:** pause a source, or tighten its limits. A word that Preamble doesn't know, or a file that it can't read, is never passed over. The last good choices stand for a week (`--choices-stand`), and after that, or without any, nobody is asked. They also stand when a start names no file, until a file without sources lifts them.
- **Runs:** one line for each change of a job. A `running` line whose lease is over is a run that died.

Starting a run is the platform's command. What must never happen, Preamble refuses itself, so a mistake in a control plane can't harm a publisher. Coffee's admin keeps its
page, sign-in and database. Schedules and the files that platforms want can be generated from one file, as `spikes/control/` shows for 17 jobs of today.

## Where Covenant begins

Preamble doesn't know Covenant. **The project's bridge** knows both, by their documents. It's a few hundred lines that come with Preamble as an optional
package, and it runs as part of the project. Its settings are `handoff.yaml`:

```yaml
bindings:
  - source: company-facts
    consumer: covenant
    contract_ref: facts                     # resolved by the consumer, to one revision
    partition_by: [cik, as_of]              # the load key, in this order
    media_types: [application/json]
    assurance: validated                    # less than this is refused before anything is fetched
    outlives: "accepted loads are kept as evidence for what was published"
```

### The names of one file

December's file, before and after the contract was corrected:

<!-- spikes:names -->

| December's file | Rejected | Accepted |
| --- | --- | --- |
| Issuer | 0000320193 | the same |
| Logical period | 2026-12-31 | the same |
| Load key | 0000320193.2026-12-31 | the same |
| Receipt | eb29600f… | the same |
| Source revision | 7572e999… | the same |
| Plan digest | a348b681… | the same |
| Binding revision | d396d989… | the same |
| Contract revision | 2e7dca75… | **a560ae53…** |
| Evaluation | 79459f1e… | **bfc42033…** |
| Outcome | rejected | **accepted** |

<!-- /spikes:names -->

- **The logical period** is what the file is about, and comes from the plan. When it was fetched is another date, and stands in the receipt.
- **The source revision** is a checksum over the files' checksums in order. The same content has the same one, whenever it was fetched.
- **The binding revision** is a checksum over the binding. **The contract revision** comes from the consumer.
- **Neither is in the plan's digest.** That is why a corrected contract can't cause a request.

### Who writes what

| What is written | By | Its key. The same key twice changes nothing |
|---|---|---|
| Job, parts, receipt | Preamble | project, source, partition, run |
| Agreement | The bridge, before the run | plan digest, binding revision, contract revision, load key |
| Intent | The bridge, before it asks the consumer | the evaluation's ID |
| Accepted version | The consumer | its own. After a crash the bridge finds it again through the intent |
| Evaluation | The bridge, afterwards | consumer, receipt, binding revision, contract revision, load key |
| Request to fetch again | The project | its own number, counted from the first job |

### Five traces

1. **Delivered twice.** One request, one load, and the same evaluation both times.
2. **Rejected.** The version before is still served. The period is a gap, and stays one when the next period goes well.
3. **Corrected.** The same bytes get a new evaluation under the new contract revision, with no request. The plan is unchanged.
4. **A part is lost.** That is no verdict of the consumer. The evaluation says `unavailable: part_missing`, and only then may the project ask again: `run … follows {request, receipt,
   evaluation, reason, authorized_by}`. It's a field of the new run and of its receipt, and no seventh document. `authorized_by` is a rule or a role and no name. `reacquire` bounds it, once unless
   it's set otherwise, counted from the first job of the line. So two lost files in a row end with `asked_again_enough`. The bridge refuses to write such a request for a rejection, and Preamble refuses to take it.
5. **Expired while nobody could take it.** The receipt, the evaluations and a note of the deletion survive. Preamble answers `expired`, the bridge `receipt_expired`, and the gap says that it can't be replayed.
   Fetching it anew is a new run, which a person or a schedule starts.

**Gaps of a source that is read in stretches.** Each receipt says from where to where it reads, and the mark moves on with the receipt. So a rejected stretch isn't fetched again and isn't forgotten: it's a gap with its receipt. With `in_order: true` the later ones wait for it
(`waits_for_earlier`), for a consumer that can't take them out of order.

<!-- spikes:boundary -->

| Question |  | What was seen |
| --- | --- | --- |
| Is the binding checked against plan and contract before the first request? | ✓ | load key 0000320193.2026-09-30, contract revision 2e7dca75, 0 requests |
| Is a binding refused before the first request when the consumer can't keep its promise? | ✓ | assurance_too_low, partition_differs, no_contract, cannot_delete, no_copy_may_be_kept, must_be_deleted, stays_on_this_machine, media_type; each for its own reason |
| 1. Fetched once, delivered twice: one load? | ✓ | 1 load, 1 request, one evaluation: accepted, validated |
| 2. A load is rejected: is the version before it still served? | ✓ | missing_field; September is served as it was, and is listed as behind |
| 2. And does its period stay a gap after the next one went well? | ✓ | December: missing_field, can be replayed until 2027-04-02 |
| 3. The contract is corrected: are the same bytes taken under a new evaluation, and nobody asked? | ✓ | evaluation 79459f1e rejected, then bfc42033 accepted; 0 requests |
| 3. Is the plan still the same? | ✓ | a348b6814bfd |
| 3. Are both gaps closed then? | ✓ | 0 gaps, 4 loads |
| 4. Can a rejection be turned into a request to the publisher? | ✓ | no: the bridge won't write it, and Preamble won't take it |
| 4. Is a lost part fetched again when the project says so, tied to the first receipt? | ✓ | 1 request, and 0 gaps left; the new receipt names the old one and "rule: one try for a lost part" |
| 4. And when the new one is lost as well? | ✓ | asked_again_enough, counted from the first job of the line; the same request once more: part_missing; 0 requests |
| Is a value that is no number refused by a source that is judged? | ✓ | rule_failed |
| 5. The files ran out while nobody could take them. Is every way to replay them shut? | ✓ | bridge: receipt_expired; Preamble: expired; 0 files left; 0 requests |
| 5. What is left of it, and is the gap still told? | ✓ | receipt, evaluations and a note of the deletion; the gap says it can't be replayed, for 2027-06-30 |
| Covenant is asked to delete its copies. Is its answer written down, also when it's no? | ✓ | 7 times `kept`, and 6 files still in its lake |
| A later field is passed over, a later version and a missing field are refused? | ✓ | receipt_version, receipt_malformed |
| Does the bridge know Preamble by its documents alone? | ✓ | it imports neither Preamble nor Covenant; all 17 evaluations fit their schema |
| A source that isn't judged takes a wrong value. Does the evaluation call it validated? | ✓ | no: accepted, and no more than `loaded` |
| A stretch in the middle is rejected. Does the one after it wait, and follow once it's put right? | ✓ | ['accepted', 'missing_field', 'waits_for_earlier'], then ['accepted', 'accepted'] |
| Does a consumer that can delete say so? | ✓ | deleted |
| 6 parts of 32 MiB are handed over. How much memory does it take? | ✓ | 2 MiB, where the first bridge took 192 |
| And in the form that Covenant takes them? | ✗ | 192 MiB: its RawFetch holds the bytes. Work for a pull request there |
| The last part is larger than its receipt says and than is allowed. Does the consumer see any? | ✓ | part_too_large: 0 parts handed over, 0 left behind |
| Killed in the middle of a handover. Is its copy gone after the next one? | ✓ | 1 folder until then, 0 afterwards |

<!-- /spikes:boundary -->

### How far it was checked

| `assurance` | It means | Covenant supplies it |
|---|---|---|
| `received` | The bytes are the ones in the receipt | Also for a load that it rejected |
| `loaded` | The consumer took it. Values may still be wrong, and are found at the build | For a source that isn't `judged` |
| `validated` | Every value was checked against the contract before it was accepted | Only for a source with `judged: true`, which needs a date in its key |

The binding says what the project counts on. If the consumer can't supply that, the agreement fails, before a request. An evaluation never says more than the consumer did.

### Which copy lives how long

| Copy | Kept by | Until | And then |
|---|---|---|---|
| The files | Preamble | `keep_days` after the first was fetched, or without end | Deleted, and on Hugging Face from older revisions too. A receipt, its evaluations and a note remain |
| The files of a run that ended without a receipt | Preamble | The next `expire`. A run that waits counts as ended after a day | Deleted, except what was paid for |
| The bridge's staging | The bridge | One evaluation | The folder is removed. After a crash, by the next run on that disk |
| An accepted load | Covenant | Its own rules | It's asked to delete, and its answer is written down: `deleted` or `kept`. Covenant says `kept` today |

**Three rules, and the last one wins:**

| Rule | Where it's said | What it means |
|---|---|---|
| How long Preamble keeps its copy | `keep_days` | At the end its own files are deleted, and nothing is promised about others |
| Whether a consumer may keep its copy longer | `outlives` in the binding, with the reason | Without it, a consumer that can't delete is refused for a source with `keep_days` |
| Whether every copy has to go | `deletion: every_copy`, with `keep_days` | The publisher's terms. `outlives` doesn't help: a consumer that keeps a copy and can't delete is refused, `must_be_deleted`, before a request. It's a limit, so nothing below can loosen it |

The receipt says `deletion` too, so a consumer that never saw the plan knows. If a consumer that could delete then doesn't, its answer is written down and the bridge ends with `not_deleted`.

**Where no copy may be kept,** `may_store: false` needs `keep: fingerprint`. The bytes then exist in one folder of that run while they are read, and nowhere after it. If the process is killed, the next run on that disk deletes them first. The receipt
has checksum, size, time and address, and no file. Since Covenant stores what it takes, such a source can't be bound to it: `no_copy_may_be_kept`, before a request.

**Large files.** The bridge copies each part into its own folder while it counts and checks what it reads, and hands over paths only when the whole set is right. A last part that is too large shows the consumer nothing.

## Six documents

The schemas are in [spikes/factory/schemas/](../../spikes/factory/schemas/), with valid and invalid examples beside them.

| Document | Written by | Read by | A later field within version 1 |
|---|---|---|---|
| `project` (`preamble.yaml`) | the project | Preamble | refused |
| `choices` | a control plane | Preamble | refused |
| `receipt` | Preamble | consumers' bridges | passed over |
| `evaluation` | the bridge | the project, a control plane | passed over |
| `offer` | Preamble | a control plane | passed over |
| `run` | Preamble | a control plane | passed over |

- **A document that gives orders is refused when it holds a word that the reader doesn't know,** because it could be the word that says stop. One that reports may say more than its reader understands.
- **Within a version** fields can be added, and never removed or given another meaning. Every valid example stays valid, and a test reads them all.
- **One rule isn't in the schema files,** because JSON Schema can't say it: a receipt's `parts` are as many as `completion.part_count`, and their `ordinal` counts 1, 2, 3 in order. The
  receipt's schema names it under `$comment`. The bridge, which has the files and none of Preamble's code, reads every example and agrees with Preamble on each (`read_by_another`). `project` and
  `choices` have only one reader, Preamble, whose `check` also applies [the pairs that are refused](#the-six-places-for-code).
- **Two rules need more than the document:** a part's bytes have the checksum and size that the receipt says, and `expires_at` hasn't come. The bridge checks both before it hands over
  anything.
- **Another version is refused** by every reader. Preamble then writes both for as long as a consumer needs the old one.

## QuantFlux's words

Its `covenant.yaml` and its catalog have a place for each word. The shared ones keep name and unit:

<!-- spikes:quantflux-words -->

| Word | File |  | In Preamble |
| --- | --- | --- | --- |
| `version` | covenant.yaml | shared | each file has its own |
| `name` | covenant.yaml | shared | name |
| `catalog` | covenant.yaml | shared | catalog |
| `lake_env` | covenant.yaml | shared | lake_env |
| `ingest.crawl.time_limit_s` | covenant.yaml | moves to Preamble | ingest.crawl.time_limit_s |
| `ingest.crawl.retry_waits_s` | covenant.yaml | moves to Preamble | ingest.crawl.retry_waits_s |
| `ingest.crawl.resume_within_s` | covenant.yaml | moves to Preamble | ingest.crawl.resume_within_s |
| `adapters` | covenant.yaml | renamed | extensions, for what fetches. What reads rows stays |
| `id` | catalog | shared | the source's name |
| `endpoint_template` | catalog | shared | request.template |
| `host` | catalog | shared | hosts |
| `max_bytes` | catalog | shared | max_bytes |
| `max_seconds` | catalog | shared | max_seconds |
| `requests_per_second` | catalog | shared | requests_per_second |
| `min_interval_seconds` | catalog | renamed | requests_per_second, as one in so many seconds |
| `terms` | catalog | shared | may_store |
| `user_agent_required` | catalog | shared | always so: user_agent_env |
| `rate_limit_scope` | catalog | renamed | quota_group, since this one is a sentence |
| `adapter` | catalog | renamed | pages and request, for what fetches. Covenant's becomes the one that takes receipts |
| `ingest.row_drop_refuse_fraction`, `ingest.by_hand`, `source_model`, `contracts`, `products`, `uncontracted_sources`, `layers`, `layer_exceptions`, `references`, `one_table_per_contract`, `required`, `build`, `remote`, `source`, `judged`, `raw_to_model`, `title`, `source_url`, `license_url`, `access`, `refresh`, `row_grain`, `caveats` | both | stays in Covenant |  |

<!-- /spikes:quantflux-words -->

Covenant's fetcher and the prototype got the same answers on a clock that the test sets, and asked at the same moments:

<!-- spikes:quantflux -->

| Question |  | What was seen |
| --- | --- | --- |
| Has every word of covenant.yaml and the catalog a place? | ✓ | 21 words and 21; without one: [] |
| An answer 503 twice: the same waits of 300 and 900 s? | ✓ | both asked at [0, 300, 1200, 1200, 1200] (5), ['done'] |
| Three times: both give up for now? | ✓ | both asked at [0, 300, 1200] (3), ['waits'] |
| A failure on each of two pages: are the waits counted over the whole run? | ✓ | both asked at [0, 300, 300, 1200, 1200] (5), ['waits'] |
| 429, and 30 s asked for? | ✓ | both asked at [0, 61, 61, 61] (4), ['done'] |
| 429 five times, then an answer? | ✓ | both asked at [0, 61, 122, 183, 544, 605]… (8), ['done'] |
| 429, and 600 s asked for, so that the wait of 300 is passed over? | ✓ | both asked at [0, 900, 900, 900] (4), ['done'] |
| 429, and an hour asked for? | ✓ | both asked at [0] (1), ['waits'] |
| 404? | ✓ | both asked at [0] (1), ['failed'] |
| 400 pages of 50 s each: both stop at 18,000 s? | ✓ | both asked at [0, 50, 100, 150, 200, 250]… (360), ['waits'] |
| Cut off at page 3, and run again within the hour: both go on from there? | ✓ | both asked at [0, 0, 0, 300, 1200, 3599] (6), ['waits', 'done'] |
| And after it: both start again? | ✓ | both asked at [0, 0, 0, 300, 1200, 3602]… (8), ['waits', 'done'] |
| Entries with `min_interval_seconds`: does each ask as slowly as before? | ✓ | 3 entries: [0, 12, 24] and [0, 12, 24] |
| Has each catalog entry the same limits in both, also where it says nothing? | ✓ | 13 entries; all the same, and the barred ones refused by both |
| One duplicate is changed in one file. Is it caught? | ✓ | before: 0; after: ['ingest.crawl.retry_waits_s: covenant.yaml says [300, 900], and preamble.yaml [300, 600]'] |

<!-- /spikes:quantflux -->

Two words stand in both files until Covenant's fetcher is gone. A check compares the files and names a difference.

## A file that a person hands in

A private project reads an archive that its owner picks. The made-up stand-in for it is part of the acceptance suite:

- **`request: {type: handle}`** reads the picked file. Its name is in no receipt, note or message, and neither are the names inside it.
- **`stays: machine`** refuses a shared store before anything is read, and a folder that machines share is one. The bridge refuses it too, unless the binding says
  `same_machine: true`.
- **Unpacking** counts what really comes out and stops at a limit, whatever the archive says of itself. An archive whose stated size is a lie is refused, and so is a path that leads out of the folder.
- **Nothing of it stays unpacked,** and `keep_days` deletes the archive.

## What the core leaves out

The projects need more than this: [50 words' worth](../research/landscape.md#what-the-projects-need), counted in their code. That count is a checklist for each move, and not a list of features.
A need enters in one of three ways, looked at when the project that has it is next:

1. **It's configuration already.** Most sources are.
2. **It becomes a part or an extension package,** such as pages in a browser, a crawl of a site or a shop, a search for documents. Three uses in two projects, or ten in one, make it worth sharing. That is Covenant's rule.
3. **It stays in the project,** such as scoring links, reading rows or deciding that a catalog came back too small.

## How each part is proved

1. **Side by side.** The old code and Preamble get the same recorded answers, with a clock that the test sets. Requests, their order and gaps, files and outcome must be equal. An empty result counts as a failure.
2. **Broken on purpose.** A cut file, a refusal, a full disk, a dead machine, an opt-out behind a redirect. Each has to be caught.
3. **On the platform itself,** for what the [table of moves](0001-acquisition-architecture.md#what-has-to-happen-and-when) names.
4. **Never a live publisher in a test.** Those are asked only by the project's own schedule, after the switch. The old code stays for one full period and is then deleted.
