# From the prototype to the package

Part of [ADR 0001](0001-acquisition-architecture.md), and proposed with it. Nothing here starts before that is accepted.

**The prototype isn't thrown away.** It took live runs and a review to find [18 faults](#what-was-found-and-what-catches-it), and a new beginning would
meet them again. So each part moves into `src/preamble/` by itself, and replaces nothing until the same checks pass on it.

## Component by component

**Keep** means that the code moves with its behaviour as it is. **Harden** means that it moves and something named is added. **Split** means that the behaviour stays and the code is
cut up. **Write** means that the prototype has only a stand-in.

| Part | Lines | | What has to be done, and why |
|---|---|---|---|
| Configuration and levels ([model.py](../../spikes/factory/model.py)) | 405 | Keep | The rules for joining, the origins and the refused pairs were tried and didn't change after the live runs |
| Parts ([parts.py](../../spikes/factory/parts.py), [lists.py](../../spikes/factory/lists.py)) | 360 | Harden | A project names a module by hand today. An installed package has to register its parts itself, by entry point, as the ADR says |
| Shared state ([state.py](../../spikes/factory/state.py)) | 180 | Harden | Postgres takes one lock for everything. That was right for a test and is too coarse for Coffee, so a lock for each key, with the same checks. Reads and lists don't all report an unreachable store in the same way |
| Hugging Face ([hub.py](../../spikes/factory/hub.py)) | 285 | Keep | Every line that looks odd answers something that was seen live. Thousands of notes in one dataset haven't been tried |
| The engine ([work.py](../../spikes/factory/work.py)) | 930 | Split | One class holds jobs, turns, requests, payments and expiry. They become modules along the headings that it has. The algorithms aren't rewritten |
| Connections ([transport.py](../../spikes/composed/transport.py)) | 90 | Write | Made for the rig: it goes to one local port. The real one is Health's and Coffee's guarded connection, and it's the part that hasn't met a real network |
| Keys ([secret.py](../../spikes/factory/secret.py)) | 125 | Keep | It finds each way of writing that an address, JSON, HTML and Base64 have. Its speed on very large answers is to be measured |
| Archives ([unpack.py](../../spikes/factory/unpack.py)) | 90 | Keep | |
| The six documents ([formats.py](../../spikes/factory/formats.py)) | 380 | Split | The models and schemas move. What compares them with examples becomes a test |
| Command line ([cli.py](../../spikes/factory/cli.py)) | 140 | Write | Against the accepted interfaces. Its exit codes and its words for an outcome stay |
| The bridge ([handover.py](../../spikes/boundary/handover.py)) | 305 | Harden | It becomes the optional package. It has to keep working without a line of Preamble's code |
| The bridge's Covenant side ([covenant_side.py](../../spikes/boundary/covenant_side.py)) | 57 | Write | On Covenant's public function, once that is there |
| Google's bucket, the list of opt-outs, the shared record of refusals, crawls, browser pages | | Write | Before the project that needs each one moves |
| The made-up publisher, the experiments, the report | | Stay | The publisher becomes test infrastructure. Experiments and reports remain in `spikes/` |

## In which order

Each step is one pull request with its own review, and `src/` is never ahead of its checks.

1. **The checks move first.** They run against the prototype from `tests/`, through the interfaces of the spec and not through its files. The list below is a part of it.
2. **Configuration, plan and the six documents.** No network, and nothing that waits.
3. **State:** SQLite, then Postgres, then Hugging Face. The same questions to each.
4. **The engine, split,** on the rig's connection.
5. **The real connection.** Until its own attacks are refused (private addresses, a name that changes its address, redirects, lies about a size), there is no live request.
6. **The bridge and the command line.** Then the first release.
7. **What Health needs,** and Health moves. Then Coffee, Wine Registry and QuantFlux, [as agreed](0001-acquisition-architecture.md#how-it-gets-there).

A part of the prototype is deleted when its replacement passes. So there's never a second engine to look after.

## What was found, and what catches it

These go along. A test fails when one of them has no check, or one that doesn't pass.

<!-- spikes:regressions -->

| Fault | Found | Caught by |
| --- | --- | --- |
| Two writers of the same content both thought they were first, because the client doesn't send a commit that changes nothing | live | `live_hub:four_writers`, `tests:test_two_writers_of_the_same_content_both_count` |
| A cancelled run went on, because it looked at its job too seldom | live | `live_hub:cancelled`, `runners:cancelled` |
| A cancelled run couldn't say that it ended, because an older note objected | live | `live_hub:cancelled`, `tests:test_a_cancelled_run_can_still_say_that_it_ended` |
| A commit waited for its answer without an end, and after a lost answer nobody knows whether it went through | live | `acceptance:answer_lost`, `tests:test_a_late_writer_decides_again_on_what_is_there_now` |
| A deleted file could still be read from an older revision | live | `live_hub:deleted_by_expiry`, `live_hub:files_ruled` |
| The pages of a run that ended without a receipt were never deleted | offline | `acceptance:failed_cleared` |
| A handover that was killed left its copy behind | offline | `boundary:handover_killed` |
| A paid answer was saved and then lost when the run died before its receipt | review | `acceptance:bought_kept` |
| The wait that a publisher asked for reached only the machine that was told | review | `acceptance:turns_told_to_wait` |
| A slow publisher's turns were taken for longer than the next run may wait | review | `acceptance:turns_slow_publisher` |
| A run that waited for its turn lost its lease | review | `acceptance:turns_lease` |
| Requests went out after their turn had passed, because the store was slow | review | `acceptance:turns_slow_store` |
| A control plane could change options, and not only tighten limits | review | `acceptance:choice_no_option` |
| The newest mark was the word None, or 9 where there was a 10 | review | `acceptance:mark_in_order`, `boundary:stretches_in_order` |
| A repeated key was found in some ways of writing it, and not in all | review | `acceptance:echo_every_form` |
| Packed robots rules counted as no rules | review | `acceptance:rules_packed` |
| A folder that machines share passed for one on this machine | review | `acceptance:stays_shared_folder` |
| A second reader took a time without its zone, because most readers don't check `format` | offline | `formats:read_by_another` |

<!-- /spikes:regressions -->

`live` was found on Hugging Face itself, `offline` by an experiment, and `review` by the independent reviewers. Checks of `live_hub` need a token and aren't run in CI. Those that could be
were written again with a pretended Hub that behaves as the real one was seen to (`tests`).

## What has to change in Covenant

Each is a pull request there, and none has been opened. jtouley/covenant#44 stays open.

| Change | Without it | Needed before |
|---|---|---|
| Files by path, and not as bytes | A set of files is in memory as a whole: 192 MiB in the test | QuantFlux moves, or any project with large sets |
| A way to delete an accepted load | Covenant can't be bound to a source whose publisher wants every copy gone. The bridge refuses it, so nothing is broken, and the source can't be used | The first such source |
| A public function that takes a receipt's files | The bridge uses an inner one, which may change in any release | The first release of the bridge |
| Reasons for a refusal as words from a list | The bridge reads the kind of error and falls back to a general word | Useful, and not in the way |
