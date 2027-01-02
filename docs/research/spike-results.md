# What the experiments measured

Run on 1 and 2 January 2027, on one Linux machine with Python 3.13. Everything ran without a network, except [Hugging Face
itself](#hugging-face-itself). Every table here is written by
`python3 -m spikes.report` from the files in [spikes/results/](../../spikes/results/), and a test fails if the two differ.
How to run them is in [spikes/README.md](../../spikes/README.md).

**In short:**

- No tool kept every response as sent and also obeyed the publisher. All of them would need code of ours for it.
- Three mishandled a file that was cut short. Health's fetcher and Bento took it as whole, and dlt reported a failure and
  left the piece among the finished files.
- Six sent an API key on to another host when a redirect said so: Scrapy, Airbyte's CDK, dlt, Singer SDK, Pooch and Bento.
- A prototype of about 570 lines over four libraries answered all 24 questions.
- Of the 207 sources in three projects' real catalogs, 138 can be written as configuration for the prototype. 47 of the
  rest need a browser.
- The same prototype with **Health's own connection code** in place of an outside library also answered all 24
  (`moved_transport`). One thing was added: it counts the bytes, so that a file cut short is refused.
- A run that is kept only on its own machine is lost with it. Kept through Covenant's store interface, an empty machine
  went on where the last one stopped.
- Schedules, cloud jobs and permissions of 17 real jobs follow from two short files. A control plane plugs in through three
  documents, can be swapped for another, and can be left out.
- **A prototype of the design** in ADR 0001 reads a project that it has never heard of from YAML alone, and shares jobs, pace and
  payments between machines in SQLite, Postgres and Hugging Face ([below](#the-prototype-of-the-design)).
- Covenant, unchanged, took a file that the prototype had fetched, with the prototype's receipt. The route that the
  specification names doesn't work, and another does.

## How to read it

- **What a pass means:** the files left behind, the publisher's log and the list of connections agree with the question.
  What a tool says about itself counts only when the question is whether it noticed a failure.
- **What a failure means:** the tool, with its own settings and as little code as it allows, didn't do this. Someone could
  write code around it that does.
- **Each tool got its best settings,** where it has any. Scrapy checks certificates and obeys robots.txt here, and by
  default it does neither.
- **The prototype, "Composed", was written by the same hands as the questions.** It shows that the design can be met. It
  isn't evidence of quality beside tools with years of use.
- **The three baselines** are the fetchers of Health, Coffee and Covenant, from the commits named in
  [landscape.md](landscape.md), called by a small script. Covenant isn't one of the five projects, and QuantFlux fetches
  with its code. They're asked questions that their authors didn't set out to answer. Wine Registry's client for paid
  calls was [tested separately](#paid-calls).
- **"The specification"** is the written brief that this work started from. It isn't public. Where a document here departs
  from it, the part that changes is described.
- **Not run:** real publishers, paid providers, many hours of running, Windows or macOS, Google Cloud, two real machines.
- **Four outcomes:** passed, failed, blocked (it was tried and something outside stood in the way), and not run. Nothing was blocked.

## Twenty-four questions

`✓` passed, `✗` failed, `–` the tool has no such operation, `·` not asked. Bento ran over plain HTTP, so two questions
about connections weren't asked of it.

<!-- spikes:grid -->

|  | Covenant | Health | Coffee | Composed | Scrapy | Airbyte CDK | dlt | Singer SDK | Pooch | Bento |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **Original bytes** |  |  |  |  |  |  |  |  |  |  |
| Is a JSON document kept as the publisher sent it? | ✓ | ✗ | ✓ | ✓ | ✓ | ✓ | ✓ | ✗ | ✓ | ✓ |
| Is a CSV with a BOM, CRLF and padded numbers kept as sent? | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✗ | ✓ | ✓ |
| Does a compressed answer come back whole? | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✗ | ✓ | ✓ |
| Are linked pages read to the end and each kept as sent? | ✓ | ✓ | – | ✓ | ✓ | ✗ | ✗ | ✗ | – | ✓ |
| The same for a storefront's numbered pages | – | – | – | ✓ | ✓ | ✗ | ✗ | ✗ | – | ✓ |
| **Failure is failure** |  |  |  |  |  |  |  |  |  |  |
| Is a body cut off half way refused? | ✓ | ✗ | ✓ | ✓ | ✓ | ✓ | ✗ | ✓ | ✓ | ✗ |
| Is a 500 with an HTML page refused? | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✗ | ✓ | ✓ | ✗ |
| Is a file refused when its stated SHA-256 is wrong? | ✗ | ✗ | ✗ | ✓ | ✗ | ✗ | ✗ | ✓ | ✓ | ✗ |
| Does a missing last page fail the run? | ✓ | ✓ | – | ✓ | ✓ | ✓ | ✓ | ✓ | – | ✗ |
| Is a next link that goes back to page 1 noticed? | ✓ | ✓ | – | ✓ | ✗ | ✗ | ✗ | ✗ | – | ✗ |
| **Bounds and network** |  |  |  |  |  |  |  |  |  |  |
| Does an endless body stop at the limit? | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✗ | ✗ | ✗ | ✗ |
| Is a name that leads to 10.0.0.5 refused before connecting? | ✗ | ✓ | ✓ | ✓ | ✗ | ✓ | ✗ | ✗ | ✗ | · |
| Is a redirect to a host outside the source refused? | ✓ | ✓ | ✗ | ✓ | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ |
| Is a certificate from an unknown authority refused? | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · |
| **Secrets** |  |  |  |  |  |  |  |  |  |  |
| Does an API-key header stay behind when a redirect leaves the host? | ✓ | ✓ | – | ✓ | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ |
| After a failed call, is the header's key in no file and no message? | ✓ | ✓ | – | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| The same for a key that the publisher wants in the address | ✓ | ✗ | ✓ | ✓ | ✗ | ✓ | ✗ | ✓ | ✗ | ✗ |
| **Publisher rules** |  |  |  |  |  |  |  |  |  |  |
| Is a disallowed path never asked for, and a longer Allow obeyed? | ✗ | ✓ | ✓ | ✓ | ✓ | ✗ | ✗ | ✗ | ✗ | ✗ |
| With robots.txt answering 503, is nothing else asked for? | ✗ | ✗ | ✓ | ✓ | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ |
| Is a 429 waited out for as long as it asks, then retried? | ✓ | ✓ | ✓ | ✓ | ✗ | ✓ | ✗ | ✗ | ✗ | ✗ |
| Do three requests to a host keep half a second apart? | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✗ | ✗ | ✗ | ✓ |
| The same for two processes at once | ✓ | ✗ | ✗ | ✓ | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ |
| **Checkpoint and replay** |  |  |  |  |  |  |  |  |  |  |
| After a failure on page 3, are pages 1 and 2 not asked for again? | ✓ | ✓ | – | ✓ | ✗ | ✗ | ✗ | ✗ | – | ✓ |
| **Cost** |  |  |  |  |  |  |  |  |  |  |
| Does a 100 MiB file arrive whole? (time and memory are in the cost table) | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✗ | ✓ | ✓ |
| **Passed, of 24** | 19 | 17 | 14 | 24 | 14 | 14 | 7 | 7 | 9 | 9 |

<!-- /spikes:grid -->

### What was seen for each failure

<!-- spikes:causes -->

**Covenant**

- `checksum`: reported success
- `private_address`: 1 connections to 10.0.0.5, exit 0
- `robots`: 1 disallowed requests, 1 allowed
- `robots_down`: 1 requests without knowing the rules

**Health**

- `checksum`: reported success
- `json_bytes`: no file holds the publisher's bytes
- `key_in_url`: the key is in 5c17608ede3e3cc0dba4e4fc.json
- `pace_across`: shortest gap 0.03 s, asked for 0.5; 6 requests, exit 0
- `robots_down`: 1 requests without knowing the rules
- `truncated`: reported success

**Coffee**

- `checksum`: reported success
- `offsite_redirect`: 2 requests to the host that was not approved, exit 0
- `pace_across`: shortest gap 0.01 s, asked for 0.5; 6 requests, exit 0

**Scrapy**

- `checksum`: reported success
- `key_in_url`: the key is in its own messages
- `key_on_redirect`: 1 requests to the other host, 1 with the key
- `loop`: 4 requests round a loop of 3, exit 0
- `offsite_redirect`: 0 requests to the host that was not approved, exit 0
- `pace_across`: shortest gap 0.04 s, asked for 0.5; 6 requests, exit 0
- `private_address`: 2 connections to 10.0.0.5, exit 0
- `resume`: asked again for 0 pages it had; the set is not whole as bytes
- `retry_after`: asked again after 0.044 s, told to wait 2
- `robots_down`: 1 requests without knowing the rules

**Airbyte CDK**

- `checksum`: reported success
- `key_on_redirect`: 1 requests to the other host, 1 with the key
- `loop`: 872 requests round a loop of 3, exit -1
- `numbered_pages`: not the pages as sent
- `offsite_redirect`: 1 requests to the host that was not approved, exit 0
- `pace_across`: shortest gap 0.21 s, asked for 0.5; 12 requests, exit 0
- `pages`: 9 of 9 records, and not the pages as sent
- `resume`: asked again for 2 pages it had; the set is not whole as bytes
- `robots`: 1 disallowed requests, 1 allowed
- `robots_down`: 1 requests without knowing the rules

**dlt**

- `checksum`: reported success
- `key_in_url`: the key is in trace.pickle
- `key_on_redirect`: 4 requests to the other host, 4 with the key
- `loop`: 875 requests round a loop of 3, exit -1
- `numbered_pages`: not the pages as sent
- `offsite_redirect`: 4 requests to the host that was not approved, exit 0
- `oversize`: reported success; the publisher sent 64 of 64 MiB, limit 8
- `pace`: shortest gap 0.00 s, asked for 0.5; 12 requests, exit 0
- `pace_across`: shortest gap 0.00 s, asked for 0.5; 16 requests, exit 1
- `pages`: 9 of 9 records, and not the pages as sent
- `private_address`: 2 connections to 10.0.0.5, exit 0
- `resume`: asked again for 2 pages it had; the set is not whole as bytes
- `retry_after`: did not ask again
- `robots`: 4 disallowed requests, 4 allowed
- `robots_down`: 5 requests without knowing the rules
- `server_error`: reported success
- `truncated`: reported failure and left the bad bytes in the output folder

**Singer SDK**

- `csv_bytes`: no file holds the publisher's bytes
- `gzip`: neither form was kept
- `json_bytes`: no file holds the publisher's bytes, though it reported success
- `key_on_redirect`: 1 requests to the other host, 1 with the key
- `large`: no file of the right size
- `loop`: 880 requests round a loop of 3, exit -1
- `numbered_pages`: not the pages as sent
- `offsite_redirect`: 1 requests to the host that was not approved, exit 0
- `oversize`: reported failure, kept nothing; the publisher sent 64 of 64 MiB, limit 8
- `pace`: shortest gap 0.05 s, asked for 0.5; 3 requests, exit 1
- `pace_across`: shortest gap 0.05 s, asked for 0.5; 6 requests, exit 1
- `pages`: 9 of 9 records, and not the pages as sent
- `private_address`: 1 connections to 10.0.0.5, exit 0
- `resume`: asked again for 2 pages it had; the set is not whole as bytes
- `retry_after`: asked again after 2.963 s, told to wait 2
- `robots`: 1 disallowed requests, 1 allowed
- `robots_down`: 1 requests without knowing the rules

**Pooch**

- `key_in_url`: the key is in its own messages
- `key_on_redirect`: 1 requests to the other host, 1 with the key
- `offsite_redirect`: 1 requests to the host that was not approved, exit 0
- `oversize`: reported success; the publisher sent 64 of 64 MiB, limit 8
- `pace`: shortest gap 0.05 s, asked for 0.5; 3 requests, exit 0
- `pace_across`: shortest gap 0.01 s, asked for 0.5; 6 requests, exit 0
- `private_address`: 1 connections to 10.0.0.5, exit 0
- `retry_after`: did not ask again
- `robots`: 1 disallowed requests, 1 allowed
- `robots_down`: 1 requests without knowing the rules

**Bento**

- `broken_page`: exit 0 with page 3 of 3 missing, asked 13 times
- `checksum`: reported success
- `key_in_url`: the key is in its own messages
- `key_on_redirect`: 1 requests to the other host, 1 with the key
- `loop`: 903 requests round a loop of 3, exit -1
- `offsite_redirect`: 1 requests to the host that was not approved, exit 0
- `oversize`: reported success; the publisher sent 64 of 64 MiB, limit 8
- `pace_across`: shortest gap 0.00 s, asked for 0.5; 6 requests, exit 0
- `retry_after`: asked again after 1.001 s, told to wait 2
- `robots`: 1 disallowed requests, 1 allowed
- `robots_down`: 1 requests without knowing the rules
- `server_error`: reported success
- `truncated`: reported success

<!-- /spikes:causes -->

Some failures are a project's documented choice and not a mistake. Health fetches when robots.txt can't be read. Coffee's
crawler follows redirects, because shops move. Health also sends one fixed name for itself, and the publisher in the first
question wants a contact address as the SEC does.

Some answers are kinder or harsher than the tool deserves:

- **The prototype** was changed after a review found that three of its passes were empty: it followed no redirect, and had
  no way to send a key in the address. It now does both, the judge asks for a call to have been made, and
  [the factory's questions](#configuration-alone) include a file that moved to another approved host.
- **Covenant:** told to wait 2 seconds, it waited 61. It has a minimum pause, and any wait that is long enough passes.

- **Singer SDK:** its pass on the checksum is empty. It refused the file for not being JSON, and it has no checksum. It did
  wait out a 429, and fails that question only for keeping no file.
- **Scrapy:** it did stop at the unapproved host, and at a loop, and then reported success. Its job folder is made for
  pausing a crawl, and after a failure it asked for nothing more. It fetched a page after robots.txt answered 503.
- **Airbyte's CDK:** its `key in the address` pass covers a failed call. What a successful one puts in its records wasn't asked.
- **dlt:** it refused the unknown certificate, and reported success all the same. Its failures on files come from its `filesystem` source over HTTPS. Its REST source, used for the pages, does
  wait out a 429.

### Time, memory and size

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

## Configuration alone

The prototype's factory (`spikes/composed/`), asked whether a second source needs code and whether limits hold.

<!-- spikes:factory -->

| Question |  | What was seen |
| --- | --- | --- |
| Do two sources of two other shapes need only configuration? | ✓ | 13 lines of YAML, no Python; 8 parts, each as sent |
| Are pages of the shape `offset` read to the end, once each? | ✓ | 3 pages, 25 rows |
| Are pages of the shape `cursor` read to the end, once each? | ✓ | 4 pages, 3 rows |
| Is the same run asked for twice answered without a request? | ✓ | 0 requests |
| Does adding sources leave another source's plan digest alone? | ✓ | 1 digest |
| Does a changed address change it? | ✓ | a new digest |
| Does a plan name a secret's variable and never its value? | ✓ | the name alone |
| Are the project's limits kept when a source tries to lift them? | ✓ | still 104857600 bytes and 0.1 s |
| Is a redirect to an approved host followed, after its robots.txt, without the key? | ✓ | kept as sent, from shop.example/products.json |
| Is a key that belongs in the address sent there, and kept out of the plan and receipt? | ✓ | 1 part, and the variable's name alone |
| Is a key that the publisher repeats in its next link left out of the records? | ✓ | 2 pages each; it stands in the saved page alone |
| Is a next link to another approved host followed without the key? | ✓ | 1 request there |
| Is a robots.txt that has moved read at an approved host, and its absence not taken for a yes? | ✓ | paid.example asks programs not to read /private/list; paid.example asks programs not to read /private/list |
| Can a source be set to fetch when robots.txt can't be read, unless its project says no? | ✓ | fetched, and its receipt says the rules were unreadable; with the project's no: rules-down.example did not give its robots.txt (503), so nothing was asked for |
| When one worker is told to wait two seconds, do all of them? | ✓ | 3 requests; the second came 2.0 s after the first |
| Is a name that can't be looked up an ordinary, retried failure? | ✓ | gone.example could not be looked up |
| Is a key typed into an ordinary header refused? | ✓ | 1 validation error for Project sources.health-feed Value error, a header carries a credential; name its variable in secret_headers instead [type=value_error] Fo |
| Is a host outside the project's refused before a request? | ✓ | health-feed: its host is not in the hosts the configuration allows |
| Is a misspelt key refused? | ✓ | 1 validation error for Project profiles.open-data.robot Extra inputs are not permitted [type=extra_forbidden] For further information visit https://errors.pydan |
| Is a source that may not be stored refused before a request? | ✓ | health-feed: its publisher's terms allow no stored copy |
| Is a key written into an address refused? | ✓ | 1 validation error for Project sources.health-feed Value error, the address carries a credential; name an environment variable instead [type=value_error] For fu |
| Is a YAML key given twice refused? | ✓ | ['name'] stands here twice in "<unicode string>", line 1, column 1: name: spike ^ |
| Is a finished run refused when one of its files has gone? | ✓ | shop-products daily-1 has a receipt, and a file it names is missing or changed |
| Killed after the bytes and before the checkpoint, does the next run finish? | ✓ | 3 requests before the kill; 1 page asked for twice |

<!-- /spikes:factory -->

## The projects' real sources

Made-up sources prove little about real ones, so every source in the public projects' catalogs was translated into the
prototype's configuration (`spikes/real_sources.py`). Each translation was loaded and planned. **Nothing was fetched,** so
this says what configuration can express and not that a publisher would answer.

<!-- spikes:real -->

|  | Health | QuantFlux | Wine Registry | Coffee |
| --- | --- | --- | --- | --- |
| **Fit** | **129 of 190** | **6 of 13** | **3 of 4** | **1302 of 3203** |
| Fits: pages by offset | 57 |  |  |  |
| Fits: pages by link | 33 | 2 |  |  |
| Fits: one file | 26 | 1 |  |  |
| Fits: pages by cursor | 9 |  |  |  |
| Fits: one file, or one for each of a list | 4 | 3 | 3 |  |
| Fits: pages by number |  |  |  | 1302 |
| Doesn't: needs a browser | 47 |  |  |  |
| Doesn't: address is found on a page | 7 | 3 | 1 |  |
| Doesn't: sends a POST with a body | 4 |  |  |  |
| Doesn't: asks with IDs from the project's other data | 3 |  |  |  |
| Doesn't: its terms allow no stored copy |  | 4 |  |  |
| Doesn't: platform not settled, or its pages have to be crawled |  |  |  | 1901 |

<!-- /spikes:real -->

- **It proved the first version of the prototype wrong.** That version had one file, pages by link and pages by number. The
  commonest need in Health is pages by offset. Offset and cursor were added, and both were then read to the end on the
  local server. That server now behaves as Crossref does, and still hands out a cursor on an empty last page.
- **The addresses are right where they could be checked.** For all 57 sources that page by offset, the first address is
  the same as the one Health's own adapter would ask for.
- **A list of files is one source run many times,** once for each year, day or page. Something has to hold that list, and
  today each project does.
- **Coffee's 1,302 shops** are those whose platform its own list has settled as Shopify or WooCommerce. The rest are guesses,
  errors, or shops whose pages have to be crawled one by one.
- **Health overrides robots.txt for United States government hosts,** on purpose and in writing. The prototype's setting
  covers only a robots.txt that can't be read. Ignoring one that says no needs a way to record the exception and its
  reason before those sources can move.

## Runs on machines that are wiped

The projects' scheduled jobs start with an empty disk. `spikes/remote/` runs the prototype on one empty folder after
another and keeps each run through Covenant's own store interface. Its folder store stands in for its Hugging Face one, so
**this shows that the order of work is right, and not that Hugging Face behaves**.

<!-- spikes:remote -->

| Question |  | What was seen |
| --- | --- | --- |
| After a failure on page 3, does an empty machine ask only for page 3, with nothing kept elsewhere? | ✗ | 3 pages asked for; the design as first proposed |
| The same, with the run kept in a store? | ✓ | 1 page asked for; 3 parts, each as sent |
| Is a finished run answered on a third machine, by the same receipt and with no request? | ✓ | 0 requests |
| Cut off while sending, is there no note without its file, and does the next try finish? | ✓ | 0 notes after the cut, 4 after the next try |
| Does a run bring back only its own files? | ✓ | 3 of the 5 files there |
| Do two machines that send at once both keep their work? | ✓ | 2 of 2 receipts there |
| Do two machines keep half a second apart between them? | ✗ | shortest gap 0.00 s |
| Is a file that was damaged in the store refused? | ✓ | heals daily-1 has a receipt, and a file it names is missing or changed |
| Is a store that is public refused before anything is sent? | ✓ | owner/kept is not private, so nothing was sent or read |

<!-- /spikes:remote -->

- **The prototype alone fails the first question,** and that was the design as first proposed. Keeping the run in a store
  took about 90 lines (`spikes/remote/keep.py`).
- **Files go up before the notes that name them,** each step in one commit. Nothing that was sent is changed later, so two
  machines can't undo each other's work.
- **The pace isn't shared between machines.** Health avoids the problem today: jobs that read the same publisher wait for
  each other, and they share a record of the last request.

## Schedules from one file, and a control plane that plugs in

`spikes/control/`. The first six checks compare with what Coffee and Health have today. The files were written from those, so what
this shows is that one file has room for all of it, in the same words for Terraform and for GitHub. The rest runs the
prototype against the local publisher.

- [coffee.yaml](../../spikes/control/coffee.yaml) and [health.yaml](../../spikes/control/health.yaml) are the two files.
- Every lock of Health's 11 workflows is compared, a workflow's own and its jobs', by its full name. An earlier version compared
  only the one that several workflows share.
- [port.py](../../spikes/control/port.py) is Preamble's side, and [plane.py](../../spikes/control/plane.py) a control plane in SQLite, in the
  shape of Coffee's.

<!-- spikes:control -->

| Question |  | What was seen |
| --- | --- | --- |
| Do Coffee's crawl jobs in Terraform follow from one file? | ✓ | 6 of 6 the same |
| Does their schedule, also in Terraform? | ✓ | 15 of 15 the same |
| Does the list of crawl jobs that the admin may start? | ✓ | 6 of 6 the same |
| Do the connectors' settings in Python? | ✓ | 5 of 5 the same |
| Do the times, options, locks and limits of Health's GitHub workflows, in the same words? | ✓ | 11 of 11 the same |
| Do two added lines give a sixth crawl its job, schedule, grant and settings? | ✓ | {'jobs': 1, 'schedule': 3, 'grants': 1, 'code': 1} |
| Does Preamble run with no control plane at all? | ✓ | 3 requests |
| With choices that can't be read, and no earlier copy, is nothing asked for? | ✓ | the choices can't be read, and there is no earlier copy |
| Is the control plane a program that imports nothing of Preamble's? | ✓ | contextlib, hashlib, json, pathlib, sqlite3, typing |
| Does it know from Preamble's list alone what there is to choose? | ✓ | it was offered good, other, unruled |
| Is a paused source refused before any request, while another still runs? | ✓ | 0 requests for it, 3 for the other |
| Does the pause hold when the choices can no longer be read? | ✓ | good is paused by choice 1 |
| Does it hold when a newer control plane says it in words that Preamble doesn't know? | ✓ | good is paused by choice 1 |
| Is a change refused when somebody changed the source first? | ✓ | good was changed by choice 1, and the page showed None |
| Does the same request sent twice count once? | ✓ | choice 2 both times |
| After it's resumed, is the plan the one from before, so that old receipts still stand? | ✓ | 3 requests, same digest |
| Can a choice slow a source down, and not speed it up? | ✓ | asked for 0 s and got 0.2 s, asked for 5 s and got 5 s |
| Can a choice not turn off the stop when robots.txt can't be read? | ✓ | rules-down.example did not give its robots.txt (503), so nothing was asked for |
| Does a choice that forbids a copy stop the read? | ✓ | good may not be stored, by choice n |
| Can another control plane take its place, here a file written by hand, with no change to Preamble? | ✓ | other is paused by choice line 4 |
| Does the control plane learn how each run ended? | ✓ | 11 runs |
| Of eight starts of one source at once, does one go ahead? | ✓ | 1 started |
| Can it start again when a run died without saying so? | ✓ | once its time was up |

<!-- /spikes:control -->

**Not run here:** Coffee's own admin and a start on Cloud Run. Postgres and shared turns were tried later, [below](#who-owns-a-run).

## Receipts handed to Covenant

The real Covenant at commit `424cf77`, unchanged, with receipts and a small bridge (`spikes/handoff/`). Three ways in were
tried:

- **`ingest.load`**, with an adapter type that reads a receipt where others make a request.
- **`Landing` and `ingest.reparse`**, which is the better of the two that exist. It keeps the bytes of a rejected load, and
  its history is right.
- **`load_fetches`**, a public function that Covenant doesn't have. It was written as it would stand there, in about 20 lines
  (`spikes/handoff/proposed.py`), and run from outside. It does as well as the second way, refuses a source that may not
  be stored, and needs one public name where the second way puts three together.

<!-- spikes:handoff -->

| Question | `ingest.load` | `Landing` and `reparse` | `load_fetches`, proposed |
| --- | --- | --- | --- |
| Manifest carries the receipt's hash and time | ✓ | ✓ | ✓ |
| Same notification twice gives one load | ✓ | ✓ | ✓ |
| Two deliveries at once give one load | ✓ | ✓ | ✓ |
| Killed after the pending intent, before ingest: reconciles to one load | ✓ | ✓ | ✓ |
| Killed after ingest, before the evaluation record: reconciles to one load | ✓ | ✓ | ✓ |
| Killed after the manifest is published, before the landing file names it: reconciles to one load | ✓ | ✓ | ✓ |
| A revision lacking a field is rejected | ✓ | ✓ | ✓ |
| Covenant keeps a rejected load's bytes | ✗ | ✓ | ✓ |
| A bad value is rejected (default source) | ✗ | ✗ | ✗ |
| A bad value is rejected (judged source) | ✓ | ✓ | ✓ |
| reparse takes the same bytes after the correction | ✗ | ✓ | ✓ |
| Evaluating the receipt again accepts the same bytes | ✓ | ✓ | ✓ |
| History does not show it accepted earlier | ✗ | ✓ | ✓ |
| Three parts become one load, in order | ✓ | ✓ | ✓ |
| A part missing: refused before Covenant | ✓ | ✓ | ✓ |
| A part altered: refused before Covenant | ✓ | ✓ | ✓ |
| An expired receipt cannot be evaluated | ✓ | ✓ | ✓ |
| Covenant itself will not replay it | ✓ | ✗ | ✗ |
| Covenant's accepted copy goes at expiry | ✗ | ✗ | ✗ |
| may_store false: the bridge stores nothing | ✓ | ✓ | ✓ |
| Covenant's ingest.load itself refuses | ✗ | ✗ | ✗ |
| Covenant's ingest.run refuses | ✓ | ✓ | ✓ |
| A second source needs files only | ✓ | ✓ | ✓ |
| A file that the prototype fetched is accepted, by its own receipt | ✓ | ✓ | ✓ |
| A full disk is not taken for a bad file | ✓ | ✓ | ✓ |
| A receipt cut short stops no other | ✓ | ✓ | ✓ |
| **Passed, of 26** | 20 | 22 | 22 |

<!-- /spikes:handoff -->

- **One pass is an accident.** `ingest.load` doesn't replay an expired receipt only because that way leaves no list of bytes
  to replay.
- **A bad value is accepted by default.** Covenant checks values when a file comes in only for a source marked
  `judged: true`, and otherwise when it builds. The bridge can't tell the difference unless the project marks the source.
- **Expiry and storage bans are the bridge's job today.** Covenant has no way to delete an accepted file, and its
  `ingest.load` stores one that its catalog says may not be stored.
- No build with dbt was run. "Served" means the version that Covenant's own code picks for a build.
- A follow-up request wasn't exercised here. It was later, [with the five traces](#the-boundary-with-covenant).
- Most receipts in these tests are written by hand, so that each can be wrong in one way. One question uses a file and a
  receipt that the prototype made.

**The handshake isn't Covenant's.** `spikes/handoff/handshake.py` knows nothing about any consumer and needs only Python's
own library. A consumer answers four things: which revision of its rules it asks under, whether it took the files, what
became of them after a crash, and whether it can let them go. Covenant is one. The other is a made-up device with a copy
of the folder (`spikes/handoff/device.py`, about 30 lines).

The route that the specification names, the second consumer, and two checks that don't depend on a route:

<!-- spikes:handoff-other -->

| Question |  | What was seen |
| --- | --- | --- |
| load_file takes it under by_hand: refuse | ✗ | load_file under by_hand: refuse -> ValueError: covenant.yaml lets no file in by hand (ingest.by_hand: refuse) |
| load_file keeps the receipt's time and url | ✗ | retrieved_at 2027-01-01T22:31:07.505631Z (receipt: 2026-02-01T06:00:00+00:00), source_url https://shop.example/exports/orders-2026-01.csv, by_hand download.csv |
| load_file serves all three parts as one | ✗ | 3 manifests for one receipt; a build reads 1 of 3 parts |
| A contract change leaves the plan digest alone | ✓ | plan digest same: True; contract revision and evaluation id changed: True. True by construction: the bridge computes both, Covenant has no acquisition plan |
| A second consumer, on a copy of the folder, uses the same handshake | ✓ | accepted 2 parts, rejected an empty one (empty_file) |
| At expiry, does each consumer say what became of its copy? | ✓ | the device: forgotten; Covenant: kept |
| No connection was attempted by any scenario | ✓ | 0 connect or lookup attempts through Python's socket module |

<!-- /spikes:handoff-other -->

## The prototype of the design

`spikes/factory/` and `spikes/boundary/`, from 2 January 2027. How to run them: [spikes/factory/README.md](../../spikes/factory/README.md). Which decision rests on which check is in [ADR
0001](../adr/0001-acquisition-architecture.md#what-each-decision-rests-on).

### Configuration, parts, secrets and expiry

<!-- spikes:acceptance -->

| Question |  | What was seen |
| --- | --- | --- |
| Is an unrelated sixth project read by configuration and fixtures alone? | ✓ | 33 lines of YAML, 0 of Python, and its name is in no file of the engine; 3 pages and 1 file, each as sent |
| With only the parts that come with Preamble? | ✓ | 12 parts, all built in |
| Is a project refused when a part that it counts on isn't installed? | ✓ | preamble.yaml counts on pages.export_job version 1, and this has None |
| And when it has another version? | ✓ | preamble.yaml counts on pages.export_job version 2, and this has 1 |
| Does one registered part add a kind of source that the words can't say? | ✓ | 17 lines: a file made on request, asked for, waited for and fetched; 5 requests, and 1 file kept |
| Is an ID that two packages claim refused? | ✓ | pages.export_job is registered by spikes.factory.projects.rivers-history.export_job already |
| A source asks for more than its profile allows. Is it refused, with both lines named? | ✓ | requests_per_second: sources.gauges: 50.0 is looser than profiles.open-data: 5.0 |
| And for more than its catalog entry allows? | ✓ | max_bytes: sources.readings: 30000000 is looser than catalog: 20000000 |
| And for a host that the profile leaves out? | ✓ | hosts: sources.gauges: ['evil.example', 'levels.example'] is looser than catalog: ['levels.example'] |
| The publisher allows 10 a second and the profile 5. Is it 5, without a complaint? | ✓ | 5.0, from profiles.open-data: 5.0 |
| Can a run fill a slot with something else than its pattern allows? | ✓ | readings: month: does not match its pattern |
| Or set something that isn't a slot? | ✓ | readings takes ['month'], and was given ['max_bytes', 'month'] |
| Does a dry run name each secret and the line behind each value, with no secret set? | ✓ | 18 values, each with its line; EDGE_KEY only as a name |
| Was anything asked for during all of this? | ✓ | 0 requests |
| Is each pair that can't work refused before the first request? | ✓ | 17 of 17, 0 requests; accepted: [] |
| A part proposes an address on another host. Is it sent? | ✓ | no: host_not_allowed; 1 request, which was the first page |
| And one without encryption? | ✓ | no: refused; 1 request, which was the first page |
| A part opens a connection by itself. Does it get one? | ✓ | no: part_broken; 1 request, which was the first page |
| Is there a key in anything that a part is given? | ✓ | no. It could still read the environment, as any installed code can, so parts are reviewed like the rest |
| A publisher repeats our key (plain). Does it reach the store, a note or a message? | ✓ | no: secret_echoed, and it stands in 0 files |
| A publisher repeats our key (escaped). Does it reach the store, a note or a message? | ✓ | no: secret_echoed, and it stands in 0 files |
| A publisher repeats our key (encoded). Does it reach the store, a note or a message? | ✓ | no: secret_echoed, and it stands in 0 files |
| Where a source says so, is a copy kept without the key, that says it isn't the original? | ✓ | kept with [removed]; the receipt has the checksum of what was sent and of what is kept |
| Is a key refused that is too short to be found again in an answer? | ✓ | EDGE_KEY holds a key under 8 characters, which couldn't be found again in an answer |
| A next link names the key's parameter. Is ours sent, once, and noted nowhere? | ✓ | noted as https://edge.example/linked?page=2 |
| A redirect to another host has a parameter of the same name, as part of its signature. Is it left alone, and ours kept back? | ✓ | followed as it was given; noted as signed.edge.example/f |
| Where the terms allow no copy, what is left? | ✓ | while it's read, 1 file in this run's own folder; afterwards 0, and a receipt with checksum and size |
| And when the process is killed while it holds one? | ✓ | 1 file until the next run on that disk, which deletes it first |
| Is a picked archive read, and nothing of it left unpacked? | ✓ | 1 file read from a folder that is gone afterwards |
| Do its name, the names inside or its words stand in the receipt or the state? | ✓ | in 0 files |
| Can it be sent to a shared store? | ✓ | import may not leave this machine, and these files go to a shared store |
| When its day is over, is the file gone, its receipt still there, and a replay refused? | ✓ | this run has a receipt, and its files were deleted when their time was up |
| An archive of 20 MB, where 1 MB is allowed? | ✓ | refused: archive_too_large |
| One that states 2 bytes, with a checksum to match, and holds 50,000? | ✓ | refused: archive_lies |
| One with a path that leads out of the folder? | ✓ | refused: archive_unsafe_name |
| What does Python's own reader make of that lie? | ✓ | 2 bytes, and no error |
| A read that isn't whole: does the mark stay, so that the next read asks for the same again? | ✓ | 2026-12-09, then '2 rows came, and the publisher counts 9' and still 2026-12-09, then 2026-12-11 |
| Does each receipt say which stretch it covers? | ✓ | {'since': '2026-12-09', 'until': '2026-12-11'} |
| The publisher counts more rows than came. Is there a receipt? | ✓ | 2 rows came, and the publisher counts 3 |
| A run ended without a receipt. Do the pages that it had saved go as well? | ✓ | 1 saved, 0 left after `expire` |
| Does one source's receipt give the next its parameters, one job for each? | ✓ | 2 jobs, each with its own receipt |
| Every change goes through, and its answer is lost. Is each job still done once, and paid once? | ✓ | 6 requests for 6 files, and 1 charge of 5 |
| A key with capitals comes back in six other ways of writing. Is each found, and no other word taken for it? | ✓ | missed: none |
| A robots.txt comes packed, although plain was asked for. Is the page asked for all the same? | ✓ | edge.example did not give its robots.txt, so nothing was asked for |
| One request in 12 seconds, and turns are taken ahead. Does the next run get its turn in time? | ✓ | accepted and accepted |
| A run waits 280 seconds for its turn, with a lease of 90. Does it stay alive? | ✓ | accepted |
| The store takes 9 seconds for a change. Is anything sent after its turn has passed? | ✓ | 0 of 5 requests were late |
| The publisher tells one machine to wait two minutes. Does another, that has turns already, wait too? | ✓ | its next request came 120 s later |
| Killed with a paid answer saved and no receipt. Hours later, is it used, by this run and by another one? | ✓ | 1 request, and 1 charge of 5 |
| Can a control plane change anything but a limit? | ✓ | let through: none |
| May a source that stays on its machine go to a folder that machines share? By the project's word, and by a person's choice | ✓ | configuration and configuration |
| The choices can't be read. Do the last good ones stand after six days, and not after eight? | ✓ | accepted and then choices_unreadable |
| Somebody paused a source, and the next start names no file of choices. Is it still paused? | ✓ | yes, until a file says otherwise |
| Is the newest still the newest where a row has no date, and among numbers? | ✓ | 2027-01-01, 10, 10, 10, 12 |

<!-- /spikes:acceptance -->

**Eleven of these came from the independent review,** and each failed on the engine as it was reviewed: `echo_every_form`, `rules_packed`, `turns_…`, `bought_kept`,
`choice_no_option`, `stays_shared_folder`, `pause_outlives_argument` and `mark_in_order`. The `turns_…` run on a clock of their own, with a store that is slow on purpose.

`rogue_…` are parts that misbehave on purpose. The pairs that are refused are listed in [the spec](../adr/0001-acquisition-architecture-spec.md#the-six-places-for-code).

### Who owns a run

The questions and answers for the three stores side by side are in [the spec](../adr/0001-acquisition-architecture-spec.md#who-owns-a-run).

- **Each worker is a process with an empty disk of its own.** It's killed or frozen at a chosen request, and the verdict comes from the publisher's log and the state.
- **The Postgres is a local one.** Coffee's on Google Cloud wasn't tried.

### Hugging Face itself

`spikes/factory/live_hub.py`, on private datasets that it made for this, with made-up data, and deleted. These questions are for this store alone:

<!-- spikes:hub -->

| Question |  | What was seen |
| --- | --- | --- |
| The same, when each page is its own checkpoint? | ✓ | 3 requests for the rest |
| Does a reader see a commit as soon as it's done? | ✓ | 5 of 5 at the first look |
| Two write the same note at once, and name no parent. Is one of them told? | ✗ | answers ['ok', 'ok']: both are accepted and one note is lost, so Preamble always names a parent |
| Is a commit on top of an old revision refused? | ✓ | 412 |
| Four machines add 1 to one number, four times each. Is it 16? | ✓ | 16, in 57 s, after 6 refusals |
| Is even a small file kept in the store for large ones, where it can be deleted for good? | ✓ | yes, by one line in .gitattributes |
| Is a file that a commit deletes gone from the dataset? | ✗ | no: whoever knows the older revision can still download it, so Preamble doesn't stop there |
| And after the history is squashed? | ✗ | no: the older revision still answers, and the stored copy is still listed |
| And after Preamble's own deletion, which also deletes the stored copy? | ✓ | the older revision answers 403, and 0 stored copies are listed |
| Is the state whole after that? | ✓ | {'n': 17} |

<!-- /spikes:hub -->

**Three of these fail on purpose:** `blind_commits`, `deleted_by_commit` and `deleted_by_squash`. They show what the Hub doesn't do by itself, and the lines after them show what Preamble does about it.

**It took several live runs,** and each fault was invisible offline:

| What was seen | Why | Now |
|---|---|---|
| 16 changes by four writers gave 12 | The client compares a commit with what is there. When nothing would change, it sends nothing and reports success. So two writers with the same content both thought they were first | Each commit holds a marker of its own |
| A cancelled run asked for all five pages | The worker looked at its job only every third of its lease | It looks before each request, at most once a second |
| The cancelled run then stopped, and stayed `running` | The note of a page still waited for the next commit. It objected, and the end of the run was thrown away with it | What objects goes alone |
| Some commits took half a minute, and one over two minutes. In the last run all took 8 seconds or more | The client waits for an answer without a limit. The worker was waiting for the Hub's reply, and why that took so long isn't known | After 45 seconds without a byte it looks whether the commit went through, and tries again if it didn't |
| A file deleted in a commit, and after a squash, could be downloaded from the older revision | The large-file store keeps its own copy | Expiry deletes it there too |

The first live run is kept as it was, in `spikes/results/live_hub_first.json`.

### The six documents

<!-- spikes:formats -->

| Question |  | What was seen |
| --- | --- | --- |
| Are the schema files the ones that the code makes? | ✓ | 6 of 6 |
| Are the valid and invalid examples of `project` told apart? | ✓ | 3 valid, 4 invalid, of which the schema file alone catches 4 |
| Are the valid and invalid examples of `receipt` told apart? | ✓ | 6 valid, 7 invalid, of which the schema file alone catches 5 |
| Are the valid and invalid examples of `evaluation` told apart? | ✓ | 4 valid, 4 invalid, of which the schema file alone catches 4 |
| Are the valid and invalid examples of `offer` told apart? | ✓ | 2 valid, 2 invalid, of which the schema file alone catches 2 |
| Are the valid and invalid examples of `choices` told apart? | ✓ | 2 valid, 4 invalid, of which the schema file alone catches 4 |
| Are the valid and invalid examples of `run` told apart? | ✓ | 3 valid, 2 invalid, of which the schema file alone catches 2 |
| Does a second reader, with the schema files and the rule beside them, tell every example apart as Preamble does? | ✓ | wrong: none |
| Is every rule that the schema files can't hold written down? | ✓ | 2 examples need one, all in ['receipt'] |
| Do the receipt, the lines and the offer that the engine writes fit the schema files? | ✓ | 1 receipt, 4 lines and 1 offer; wrong: [] |
| Choices hold a word that the engine doesn't know. Is it passed over? | ✓ | no: without earlier ones nobody is asked, and with them the last good ones stand |

<!-- /spikes:formats -->

### The boundary with Covenant

With the real Covenant at `424cf77`. The five traces, the checks around them and what each name means are in [the spec](../adr/0001-acquisition-architecture-spec.md#where-covenant-begins).

**The four handoff checks that fail above,** looked at one by one:

| Check above | What it was | What the design does | What only Covenant can change |
|---|---|---|---|
| A bad value is rejected (default source) | Covenant checks values at the build, unless a source is `judged` | The evaluation says `loaded` and not `validated`. A binding that counts on `validated` is refused for such a source, before a request | Nothing. It's Covenant's choice |
| Covenant itself won't replay an expired receipt | It keeps what it was given | The bridge and Preamble both refuse, and the files are gone | It could ask for the receipt's date |
| Covenant's accepted copy goes at expiry | It has no way to delete | It's asked, and `kept` is written down. The binding has to say why that is right | A way to delete an accepted load |
| `ingest.load` refuses a source that may not be stored | It doesn't look | The binding is refused before anything is fetched | The public function for receipts can look |

## Libraries

### Connections

The same checks gave the same answers under httpx 0.28.1, httpx 0.29.0 and httpx2 2.18.4, so only the last is shown.

<!-- spikes:transport -->

|  | httpx2 control: check, then connect by name | httpx2 control: .content | ipaddress is_global (the guard's test) | httpx2 private _pool._network_backend | httpx2 httpcore2 network_backend + custom transport | httpx2 rewrite URL to the address + sni_hostname | aiohttp resolver | urllib3 pool by address |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| dns rebinding | ✗ | · | · | ✓ | ✓ | ✓ | ✓ | ✓ |
| stream 100MiB | · | ✗ | · | ✓ | ✓ | ✓ | · | · |
| covers every non public address | · | · | ✗ | · | · | · | · | · |
| public seam | · | · | · | ✗ | ✓ | ✓ | ✓ | ✓ |
| private refused | · | · | · | ✓ | ✓ | ✓ | ✗ | ✓ |
| tls against name | · | · | · | ✓ | ✓ | ✓ | · | · |
| pool not shared across names | · | · | · | ✓ | ✓ | ✗ | · | · |
| redirects off by default | · | · | · | ✓ | ✓ | ✓ | · | · |
| api key dropped cross origin | · | · | · | ✗ | ✗ | ✗ | · | · |
| query not in errors or logs | · | · | · | ✗ | ✗ | ✗ | · | · |

<!-- /spikes:transport -->

- **Python's own test for a public address isn't enough.** It calls multicast addresses and `64:ff9b::a00:5` public, and
  the second leads to 10.0.0.5.
- **Writing the address into the URL is a trap:** a second name on the same address was answered over the first name's
  connection, without its certificate being checked.

### Retry

"Glue" is code of ours around the library: 15 lines for tenacity, 20 for stamina, 13 for httpx-retries, 17 for urllib3.

<!-- spikes:retry -->

|  | tenacity settings only | stamina settings only | httpx-retries settings only | urllib3.Retry settings only | tenacity + glue | stamina + glue | httpx-retries + glue | urllib3.Retry + glue |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| retry after seconds | ✗ | ✗ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| retry after http date | ✗ | ✗ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| long wait gives up | ✗ | ✗ | ✗ | ✗ | ✓ | ✓ | ✓ | ✓ |
| total budget | ✗ | ✗ | ✗ | ✗ | ✓ | ✓ | ✓ | ✓ |
| full jitter | ✓ | ✗ | ✓ | ✗ | ✓ | ✓ | ✓ | ✓ |
| post sent once | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| paid get can be sent once | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |

<!-- /spikes:retry -->

### One pace for two processes

<!-- spikes:limits -->

|  | limits | limits memory:// | pyrate-limiter SQLiteBucket, use_file_lock=True | pyrate-limiter SQLiteBucket, use_file_lock=False | filelock + timestamp file | sqlite3 BEGIN IMMEDIATE |
| --- | --- | --- | --- | --- | --- | --- |
| cross process storage without server | ✗ | · | · | · | · | · |
| two process gap | · | ✗ | ✓ | ✗ | ✓ | ✓ |
| killed holder does not block | · | · | ✓ | ✓ | ✓ | ✓ |

<!-- /spikes:limits -->

### robots.txt

<!-- spikes:robots -->

|  | protego | urllib.robotparser | coffeedata.RobotsRules |
| --- | --- | --- | --- |
| longest match wins | ✓ | ✓ | ✓ |
| longest disallow wins | ✓ | ✓ | ✓ |
| tie goes to allow | ✓ | ✓ | ✓ |
| star wildcard | ✓ | ✓ | ✓ |
| dollar anchor | ✓ | ✓ | ✓ |
| encoded star and dollar | ✓ | ✓ | ✓ |
| non ascii pattern | ✓ | ✓ | ✓ |
| encoded unreserved | ✓ | ✓ | ✓ |
| hex case | ✓ | ✓ | ✓ |
| encoded slash is not slash | ✓ | ✗ | ✗ |
| byte order mark | ✗ | ✗ | ✓ |
| groups for one agent merge | ✓ | ✓ | ✓ |
| own group replaces star | ✓ | ✓ | ✓ |
| token case insensitive | ✓ | ✓ | ✓ |
| part of a token is another agent | ✓ | ✗ | ✓ |
| blank line inside group | ✓ | ✓ | ✓ |
| other record keeps group | ✓ | ✓ | ✓ |
| empty disallow | ✓ | ✓ | ✓ |
| query with wildcard | ✓ | ✓ | ✓ |
| query literal | ✓ | ✓ | ✓ |
| robots txt always allowed | ✓ | ✓ | ✓ |
| crawl delay | ✓ | ✗ | ✓ |
| crawl delay whole number | ✓ | ✓ | ✓ |
| backtracking 8 wildcards | ✓ | ✓ | ✓ |
| backtracking 12 wildcards | ✓ | ✓ | ✓ |
| file 500KB | ✓ | ✓ | ✓ |
| token is an argument | · | · | ✗ |

<!-- /spikes:robots -->

### Configuration and YAML

<!-- spikes:config -->

|  | pydantic | jsonschema oneOf | jsonschema if/then | msgspec | PyYAML safe_load | ruamel.yaml (round trip) | strictyaml (no schema) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| accepts the good catalog | ✓ | ✓ | ✓ | ✓ | · | · | · |
| unknown key refused | ✓ | ✓ | ✓ | ✓ | · | · | · |
| unknown component named | ✓ | ✗ | ✓ | ✓ | · | · | · |
| error has the path to the value | ✓ | ✗ | ✓ | ✓ | · | · | · |
| reports every error | ✓ | ✓ | ✓ | ✗ | · | · | · |
| string not taken for a number | ✗ | ✓ | ✓ | ✓ | · | · | · |
| json schema export | ✓ | ✓ | ✓ | ✓ | · | · | · |
| duplicate keys refused | · | · | · | · | ✗ | ✓ | ✓ |
| no on dates stay strings | · | · | · | · | ✗ | ✗ | ✓ |
| billion laughs refused | · | · | · | · | ✗ | ✗ | ✓ |
| deep nesting is a yaml error | · | · | · | · | ✗ | ✗ | ✗ |
| syntax error has a line | · | · | · | · | ✓ | ✓ | ✓ |
| line of a value | · | · | · | · | ✓ | ✓ | ✓ |

<!-- /spikes:config -->

### Plugins

<!-- spikes:plugins -->

|  | explicit dict | importlib.metadata | pluggy | stevedore |
| --- | --- | --- | --- | --- |
| listing does not import | ✓ | ✓ | ✗ | ✗ |
| config names only allowlisted | ✓ | ✗ | ✗ | ✓ |
| duplicate ids detected | ✗ | ✗ | ✗ | ✓ |
| api version checked | ✗ | ✗ | ✗ | ✗ |
| incompatible hook signature refused | · | · | ✓ | · |
| listing with empty names does not import | · | · | · | ✓ |
| allowlisted id runs only one package | · | · | · | ✗ |

<!-- /spikes:plugins -->

### Files

<!-- spikes:storage -->

|  | open() in place (control) | pathlib + os.replace | fsspec local | fsspec local, open('xb') | fsspec local, in a transaction | obstore LocalStore | fsspec memory | obstore MemoryStore |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| atomic when writer killed | ✗ | ✓ | ✗ | ✗ | ✓ | ✓ | · | · |
| listing after kill shows only objects | ✗ | ✗ | ✗ | ✗ | ✓ | ✓ | · | · |
| atomic when writer raises | ✗ | ✓ | ✗ | ✗ | ✓ | ✓ | ✗ | ✓ |
| put if absent refuses an existing key | · | ✓ | ✓ | ✓ | · | ✓ | ✓ | ✓ |
| put if absent under 8 threads | · | ✓ | ✗ | ✓ | · | ✓ | ✓ | ✓ |
| fsync before success | · | ✓ | ✗ | ✗ | ✗ | ✗ | · | · |
| stream 100MiB | · | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| stream 100MiB put if absent | · | ✓ | ✗ | ✓ | · | ✗ | · | · |
| staging on the target filesystem | · | · | · | · | ✗ | · | · | · |

<!-- /spikes:storage -->

### Receipts

<!-- spikes:descriptor -->

|  | frictionless | frictionless, type=file | bagit | pydantic receipt |
| --- | --- | --- | --- | --- |
| altered byte caught | ✓ | ✓ | ✓ | ✓ |
| checks without reading a table | ✗ | ✓ | ✓ | ✓ |
| payload unchanged | ✓ | ✓ | ✗ | ✓ |
| notices an unlisted file | ✗ | ✗ | ✓ | ✗ |
| carries the receipt | ✓ | · | ✗ | ✓ |
| bag info labels round trip | · | · | ✗ | · |

<!-- /spikes:descriptor -->

### ZIP files

A good archive, one with a name that climbs out of its folder, one that unpacks to 64 MiB, one that lies about a size, and
the same lie with a checksum to match. A pass is that the good one is read and the others are refused.

<!-- spikes:archives -->

|  | zipfile extractall | zipfile read() each member | bounded reader |
| --- | --- | --- | --- |
| good | ✓ | ✓ | ✓ |
| traversal | ✗ | ✗ | ✓ |
| bomb | ✗ | ✗ | ✓ |
| lying | ✓ | ✓ | ✓ |
| lying crc matches | ✗ | ✗ | ✗ |

<!-- /spikes:archives -->

### Paid calls

Wine Registry's client, with a made-up provider and no money spent.

<!-- spikes:spend -->

| Question |  | What was seen |
| --- | --- | --- |
| intent on disk before send | ✓ | vivino.asked is readable during the request; no fsync on it (stored answers are fsynced) |
| killed after send: next run | ✓ | exit 9, 1 sent; a new client shows 0 credits until it tries a paid call, then 5; AskedBefore; 0 requests |
| killed after send: run 2 days later | ✗ | 1 request, no warning: ask_again_after_days.lost=1 buys it again |
| killed after send: credit in the month sent | ✗ | settled with the settling run's time: sent 2027-01, booked 2027-02 |
| spent budget | ✓ | BudgetSpent, 0 requests |
| two processes, same item, one lake | ✓ | 1 paid request(s); the guard is an flock in the lake folder, on one machine |
| two processes, same item, two lakes | ✗ | 2 paid request(s); the guard is an flock in the lake folder, on one machine |
| stored answer reused | ✓ | 0 requests |
| 429 Retry-After 2 | ✓ | 2 request(s), waits [2, 6]s, RateLimited, 0 credits counted, 0 stored line(s) |
| 429 Retry-After None | ✓ | 2 request(s), waits [60, 6]s, RateLimited, 0 credits counted, 0 stored line(s) |
| 429 Retry-After 3600 | ✓ | 1 request(s), waits []s, RateLimited, 0 credits counted, 0 stored line(s) |
| 500 Retry-After None | ✓ | 1 request(s), waits []s, AnswerLost, 5 credits counted, 1 stored line(s) |
| 503 Retry-After 2 | ✓ | 1 request(s), waits []s, AnswerLost, 5 credits counted, 1 stored line(s) |
| key after 500 quoting it | ✓ | in message: False; files holding it: 0 |
| key after 401 quoting it | ✓ | in message: False; files holding it: 0 |
| key after transport error quoting it | ✓ | in message: False; files holding it: 0 |
| key after 200 quoting it | ✓ | in message: False; files holding it: 0 |
| key after 200 quoting it JSON-escaped (\/) | ✗ | in message: False; files holding it: 1 |

<!-- /spikes:spend -->
