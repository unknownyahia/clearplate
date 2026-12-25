# Principles

The project's owner set nine principles on 23 December 2026. They apply to every part of ClearPlate: the data, the code, the study, the operations, the documents, and the way the work is done, by people or by AI assistants. Each principle below gives the owner's words, what it means here, what carries it, and how it is checked. [Applied to each part](#applied-to-each-part) maps them onto the system, [How a change is made](#how-a-change-is-made) is the workflow, and the [working rules](#working-rules) are rules learned from problems.

## 1. Problems: the loop, and never the same mistake twice

> "in everything we should consider that mistakes can happen but the most important is we make the steps: Identify and don't tolerate problems, Diagnose problems to get at root causes, Design plans to get around them, Push designs through to results. I mean mistakes here not for design only or building only, but for everything […] also we should never make same mistake twice."

Every problem, of any kind and whoever caused it, is written down in [docs/problems/](problems/) and taken through the loop: identify, diagnose the root cause, design, push through, and never again. A problem is closed only when it leaves a guard behind: a test, a check or a written rule that would catch the same mistake. Problems are written about causes, not people.

- **Carried by:** the problem log; the guards it names; the health check, which looks for operational problems on its own and shows a notification at every cycle until they are fixed ([D-016](decisions/D-016-health-check-and-notifications.md)).
- **Checked by:** `tests/test_process.py` fails if a closed problem's guard does not exist, an open problem has no plan and due date, or the index disagrees with a file; it runs in CI on every push. A guard counts only once it has been seen to fail: `docs/implementation/check_guards.py` puts each recorded mistake back in a scratch copy and expects its guard to catch it ([P-016](problems/P-016-a-guard-covered-one-of-four-places.md)).

## 2. Evolution

> "our work should be evolutionary, everything should have ability to evolve, because nothing is constant, everything can be changed and we evolve."

Anything that can change carries a version and a way to change without losing the past:

- protocols are versioned files (`wake-next-routine-dev`, `wake-next-routine-v1`, `historical-analysis-v1`) with a declared status, and a registered protocol is replaced by a new version, never edited: the commands refuse a registered protocol whose file has changed (`PROTOCOL_MISMATCH`);
- the public slice catalog changes by version and approval (v1, then [v2](decisions/D-005-approve-slice-catalog-v2.md));
- releases are immutable and identified by hash; new evidence makes a new release;
- visit identity is promoted on evidence, one key mode at a time ([D-003](decisions/D-003-promote-visit-identity-on-evidence.md));
- a decision that changes is superseded by a new record, and a problem that comes back is reopened in its own file;
- code changes through a branch, a pull request and CI.

**Checked by:** every decision names the evidence that would reopen it, and `tests/test_process.py` checks that a superseded decision points to one that exists.

## 3. Full history

> "we need the full history of everything so we really learn from mistakes and we keep evolving."

| What | Where its history is kept |
| --- | --- |
| Code and documents | Git, and [CHANGELOG.md](../CHANGELOG.md) for what changed and why. The public repository starts on 23 December 2026; the history before it is kept in a private archive ([D-021](decisions/D-021-publish-a-clean-snapshot-and-keep-the-full-history-private.md)) |
| Every run | `private/receipts/<run_id>/`: `run.json` with status, reason and times, and the approval file the run used ([D-017](decisions/D-017-keep-approval-files-with-their-runs.md)); one line per scheduled cycle in `private/cycle_runs.jsonl` ([P-015](problems/P-015-a-stopped-schedule-left-no-trace.md)) |
| Every capture | The raw payloads by content hash, and the layer counts before and after (`live_capture.json`) |
| Every release and publication | Manifests with file hashes, the publication ledger, generations and rollback |
| Every problem and decision | [docs/problems/](problems/) and [docs/decisions/](decisions/), never deleted |
| The earlier prototype | Its two frozen exports in `reference/prototype-2024-2025/` ([D-012](decisions/D-012-earlier-prototype-as-history.md)) |

**Checked by:** the tests for receipts, releases and approvals, and `tests/test_process.py` for the logs.

## 4. Every decision with its why and its why not

> "in every decision we should know why we choose and what are the alternatives and why we didn't choose and everything should be part of history to make sure we learn and evolve."

Every decision with lasting effect gets a record in [docs/decisions/](decisions/): the context, the decision, each alternative with why it was not chosen, the consequences, the evidence that would reopen it, and its history. Smaller choices are explained where they are made: in the protocol files, the contracts and the code. A pull request that makes a lasting choice adds its record in the same pull request.

**Checked by:** `tests/test_process.py` fails if a record lacks a status, a date, a revisit trigger, an alternative with its reason, or a history.

## 5. Open-mindedness

> "we should open Mindedness so we can keep learning and never biased to something. this applies to everything"

- Every decision names the evidence that would reopen it, and its alternatives stay on record so they can be reconsidered instead of forgotten.
- Findings from exploring the data are labelled exploratory and kept apart from the registered study ([D-013](decisions/D-013-historical-analysis-is-exploratory.md)). The study is registered before its outcomes exist, and every model is judged against simple comparators ([D-008](decisions/D-008-prospective-registered-study.md)).
- The related-work review looks for evidence against current choices as well as for them: it found the open questions on inspector variation ([related work](RELATED_WORK.md#open-questions-for-gate-b)).
- Independent verification is a step of its own (Step 11), and the owner plans a separate independent review.

**Checked by:** `tests/test_process.py` requires a revisit trigger on every decision; protocols declare `exploratory` or `confirmatory`.

## 6. Radical transparency

> "we need Radical Transparency."

Transparency here covers the work itself: what was done, what went wrong, what is uncertain and what is still open.

- Problems are recorded whoever caused them. Most so far were the AI assistant's own mistakes or gaps in its designs ([P-005](problems/P-005-first-forecast-date-was-impossible.md) to [P-010](problems/P-010-figure-missed-a-command.md), [P-013](problems/P-013-nested-heredoc-ran-stray-lines.md), [P-015](problems/P-015-a-stopped-schedule-left-no-trace.md)), and they are written up like any other.
- The README's Status section lists what is open; open problems show their due dates.
- Every run leaves a receipt with its reason code, and the health check reports problems loudly instead of letting them pass in silence.
- Results state their denominators, coverage and uncertainty, and a source is cited with how it was read.

The boundary: transparency about the work never means exposing individual establishments. The public product stays aggregate-only ([D-004](decisions/D-004-aggregate-only-publication.md)), and restricted research values such as forecasts, labels and eligibility are never published.

**Checked by:** the disclosure tests; the health check's exit code 1; each pull request updates the Status section and the changelog.

## 7. Learn from what already exists

> "we should learn from already exists everything papers, code, enything. because this can save so much time"

Before something is built, papers, code and documentation are searched for what others learned. [RELATED_WORK.md](RELATED_WORK.md) keeps the dated search log, how each source was read, what ClearPlate takes or leaves, and the build-or-reuse choices. Decisions link the work they learned from.

**Checked by:** the review's date and its update in Gate B; [P-014](problems/P-014-related-work-row-summarised-loosely.md) made the reading level of each source mandatory.

## 8. No overengineering, no underengineering

> "no overengineering is very important and also no underengineering."

Build the simplest thing that meets a need that has been shown, and write down both what was deliberately not built and what is knowingly missing, each with the evidence that would change it.

**Deliberately not built**

| Not built | Instead | Built when |
| --- | --- | --- |
| A workflow orchestrator or cloud host | launchd on the Mac ([D-009](decisions/D-009-schedule-on-the-mac-for-now.md)) | A scoring window is missed, captures are overdue twice in a quarter, or before the release decision |
| A database server or lakehouse format | DuckDB and Parquet in one workspace ([D-001](decisions/D-001-duckdb-and-parquet-storage.md)) | The data outgrows one machine, or a second writer is needed |
| A machine-learning framework | Two model families in NumPy, saved as JSON ([related work](RELATED_WORK.md#build-or-reuse)) | The study needs a model family that NumPy cannot express in a short, tested function |
| A disclosure-control package | Rules D1–D4 with tests ([related work](RELATED_WORK.md#methods-and-standards)) | Published tables become hierarchical or linked beyond what the tests cover |
| Logins on the dashboard | It reads only the public bundle ([D-010](decisions/D-010-streamlit-over-the-public-bundle.md)) | Anything restricted is ever shown, which the design forbids |
| Type checks and a container smoke test in CI | Lint and the full suite ([D-015](decisions/D-015-continuous-integration.md)) | A container exists or a second contributor joins |
| Release retention: deleting releases no pointer, protocol or backup needs | Every release is kept; releases are 7% of what a week adds ([D-020](decisions/D-020-measure-disk-headroom-and-stop-runs-before-the-disk-is-full.md)) | Releases become a large share of the disk |

**Known gaps**

| Gap | Owned by | Due or trigger |
| --- | --- | --- |
| The schedule runs on a Mac that can sleep through a scoring window | [D-009](decisions/D-009-schedule-on-the-mac-for-now.md); the health check reports a miss | Before the release decision |
| A restore has not been drilled on the Mac | [P-012](problems/P-012-restore-not-drilled-on-the-mac.md) | 30 January 2027 |
| Visit identity is still local to each capture | [P-011](problems/P-011-violation-objectids-renumbered.md) | 30 January 2027 |
| Notifications appear only on the Mac | [D-016](decisions/D-016-health-check-and-notifications.md) | A notification is missed in practice |
| A schedule that stops cannot notify; it shows only in a health check run by hand or after it resumes | [P-015](problems/P-015-a-stopped-schedule-left-no-trace.md), [D-016](decisions/D-016-health-check-and-notifications.md) | An external heartbeat comes with the always-on host |
| The raw store adds 191 MB a week, and the Mac's disk would fill before the study ends | [P-020](problems/P-020-the-disk-would-fill-before-the-study-ends.md); the health check warns 8 weeks ahead and `run` stops at 2 GB free | 8 February 2027 |
| The leakage audit and readiness decision of Gate B | [D-018](decisions/D-018-study-reporting-standards.md) | Before registration, between 8 and 27 February 2027 ([D-019](decisions/D-019-let-the-code-decide-when-to-register.md)) |

**Checked by:** every row points to a decision or problem with a trigger or a due date.

## 9. Measure performance objectively

> "Measure performance objectively"

| What | Measured by | Fixed in advance by |
| --- | --- | --- |
| The study | Brier loss and paired Brier skill against a frozen comparator, with facility-clustered bootstrap intervals and calibration with its support | The protocol, registered before the first prospective origin ([D-008](decisions/D-008-prospective-registered-study.md)) |
| The historical analysis | An independent rebuild of the annual counts from the raw rows (`reproduce_annual.py`) and the reference comparison | The protocol file |
| Operations | The health measures: capture age, gaps and failures, runs that never finished, missed scoring windows, overdue labels and the disk's headroom in weekly captures, with exit codes | Thresholds in [contracts §19](implementation/CONTRACTS.md#19-health) |
| The code | Lint, the test suite, the acceptance checker and golden comparisons | CI on every push and pull request |
| The guards | `check_guards.py`: each recorded mistake put back must be caught (34 of 34 on 25 December 2026) | The problem log |
| The process | Each problem's found and closed dates; each open problem's due date | The logs |

A claim that something improved shows a number measured the same way before and after.

## Applied to each part

| Part | Problems | Decisions | History kept | Measured by | Open or limited on purpose |
| --- | --- | --- | --- | --- | --- |
| Capture | [P-001](problems/P-001-hub-downloads-did-not-match-their-layers.md), [P-002](problems/P-002-long-pull-lost-its-connection.md) | [D-002](decisions/D-002-page-the-county-layers.md) | Raw payloads by hash, layer counts before and after, a receipt per run | Counts corroborated before and after; capture age, failures and gaps in the health check | Depends on the county's query service |
| Identity and history | [P-011](problems/P-011-violation-objectids-renumbered.md) | [D-003](decisions/D-003-promote-visit-identity-on-evidence.md) | Every capture; identity local to each capture until promoted | Weekly captures and `STEP5_READY` in the health check | Key mode due 30 January 2027 |
| Warehouse and releases | | [D-001](decisions/D-001-duckdb-and-parquet-storage.md) | Immutable releases verified by hash, with pointers | `verify`; acceptance steps 1–4 | One machine, one writer |
| Historical analysis | [P-004](problems/P-004-violations-per-visit-looked-like-it-was-rising.md) | [D-013](decisions/D-013-historical-analysis-is-exploratory.md) | A results folder per release and protocol | Independent rebuild of the annual counts | Exploratory only |
| Study | [P-005](problems/P-005-first-forecast-date-was-impossible.md), [P-008](problems/P-008-check-in-date-computed-by-hand.md), [P-014](problems/P-014-related-work-row-summarised-loosely.md), [P-017](problems/P-017-the-first-origin-missed-a-gate-b-rule.md) | [D-008](decisions/D-008-prospective-registered-study.md), [D-018](decisions/D-018-study-reporting-standards.md), [D-019](decisions/D-019-let-the-code-decide-when-to-register.md) | Registered protocol with its approval, sealed forecasts, models as JSON with their evaluation | Brier skill with intervals; missed origins and overdue labels in the health check | Gate B; the [open questions](RELATED_WORK.md#open-questions-for-gate-b) |
| Public bundle and disclosure | [P-003](problems/P-003-item-numbers-changed-meaning.md), [P-004](problems/P-004-violations-per-visit-looked-like-it-was-rising.md) | [D-004](decisions/D-004-aggregate-only-publication.md), [D-005](decisions/D-005-approve-slice-catalog-v2.md), [D-006](decisions/D-006-count-violations-over-listed-facilities.md), [D-007](decisions/D-007-key-items-by-form.md), [D-017](decisions/D-017-keep-approval-files-with-their-runs.md) | Publication ledger, generations, rollback, approvals kept with their runs | Disclosure tests D1–D4; public status and waiting candidates in the health check | Aggregates only, by design |
| Dashboard | [P-021](problems/P-021-the-dashboard-showed-a-development-result-as-the-studys-result.md), [P-022](problems/P-022-widening-the-period-put-the-years-out-of-order.md), [P-023](problems/P-023-the-dashboard-did-not-credit-the-county.md) | [D-010](decisions/D-010-streamlit-over-the-public-bundle.md) | Reads only published bundles | Dashboard tests | Accessibility check is a version 1 document |
| Operations | [P-007](problems/P-007-runtime-kept-old-code.md), [P-009](problems/P-009-scheduled-failures-were-silent.md), [P-012](problems/P-012-restore-not-drilled-on-the-mac.md), [P-015](problems/P-015-a-stopped-schedule-left-no-trace.md), [P-018](problems/P-018-backups-left-out-the-step-5-decisions.md), [P-020](problems/P-020-the-disk-would-fill-before-the-study-ends.md) | [D-009](decisions/D-009-schedule-on-the-mac-for-now.md), [D-011](decisions/D-011-separate-runtime-for-the-schedule.md), [D-016](decisions/D-016-health-check-and-notifications.md), [D-020](decisions/D-020-measure-disk-headroom-and-stop-runs-before-the-disk-is-full.md) | Receipts, the cycle's record of its runs, and its log; backups that cover the whole layout | The health check with the disk's headroom, exit codes and notifications | Always-on host; restore drill; an external heartbeat; the raw store's growth |
| Documents and figure | [P-006](problems/P-006-placeholder-ran-literally.md), [P-010](problems/P-010-figure-missed-a-command.md), [P-019](problems/P-019-the-figure-drew-parts-that-were-never-built.md), [P-024](problems/P-024-the-readme-counts-went-stale.md) | [D-012](decisions/D-012-earlier-prototype-as-history.md) | Git and the changelog | `tests/test_docs.py`: runnable blocks, links, commands in the README and the figure, the code behind each drawn part, the health codes and test hooks in the contracts, and the README's counts | |
| Process | [P-013](problems/P-013-nested-heredoc-ran-stray-lines.md), [P-016](problems/P-016-a-guard-covered-one-of-four-places.md) | [D-014](decisions/D-014-problems-and-decisions-in-the-repository.md), [D-015](decisions/D-015-continuous-integration.md), [D-021](decisions/D-021-publish-a-clean-snapshot-and-keep-the-full-history-private.md) | The logs, never deleted | `tests/test_process.py`, `check_guards.py` and CI | Independent review (Step 11) |

## How a change is made

1. Start a branch from `main`.
2. If the change fixes a problem, write or reopen its file in [docs/problems/](problems/) first, with what happened and its root cause.
3. If it makes a lasting choice, write the decision record with its alternatives.
4. Make the change together with its guard: a test where one can be written, a check or a written rule where it cannot.
5. Run the checks:

   ```bash
   uv run ruff check src tests && uv run ruff format --check src tests
   uv run pytest -m "acceptance or not acceptance"
   uv run python docs/implementation/check_examples.py --accept all --cli .venv/bin/wake-inspections
   uv run python docs/implementation/check_guards.py
   ```

   A new guard gets an entry in `check_guards.py` that puts its mistake back, and the entry must be caught.

6. Add the change to [CHANGELOG.md](../CHANGELOG.md), and update the README's Status section if something opened or closed.
7. Open a pull request; its template asks for the problem, the decision, the guard and what was measured. CI must pass before it is merged.
8. After merging, bring the Mac up to date from its clone, so the scheduled job runs the new code:

   ```bash
   cd ~/ClearPlate/repo && git pull --ff-only
   UV_PROJECT_ENVIRONMENT=$HOME/ClearPlate/runtime uv sync --frozen --no-default-groups --no-editable --reinstall-package wake-inspections
   ```

## Working rules

Rules learned from problems. Each one names where it came from.

- A command block the owner will paste runs as written: no placeholders, and it works out its own values ([P-006](problems/P-006-placeholder-ran-literally.md), tested).
- Updating the scheduled job's runtime always rebuilds the package ([P-007](problems/P-007-runtime-kept-old-code.md), tested).
- A date that depends on rules is checked by the code that owns the rules, never chosen by hand: the schedule computes when captures happen, and registration refuses until every precondition holds ([P-005](problems/P-005-first-forecast-date-was-impossible.md), [P-008](problems/P-008-check-in-date-computed-by-hand.md), [P-017](problems/P-017-the-first-origin-missed-a-gate-b-rule.md), tested).
- Every command is in the README and in the figure's command bar ([P-010](problems/P-010-figure-missed-a-command.md), tested).
- When the same fact lives in two places, a test compares them; when a mistake turns out to be a kind of mistake, every instance of the kind is looked for at once. The figure draws only parts whose code exists, the backup covers the whole workspace layout, the contracts list every health code and test hook, and the README's counts match the repository ([P-018](problems/P-018-backups-left-out-the-step-5-decisions.md), [P-019](problems/P-019-the-figure-drew-parts-that-were-never-built.md), [P-024](problems/P-024-the-readme-counts-went-stale.md), tested).
- A licence's conditions travel with the data to every place that shows it: each dashboard page with the county's data credits the county and links the licence ([P-023](problems/P-023-the-dashboard-did-not-credit-the-county.md), tested).
- Instructions are run in a scratch workspace before they are given to the owner.
- In a shell, a heredoc never contains its own end marker; a long script is written to a file first ([P-013](problems/P-013-nested-heredoc-ran-stray-lines.md)).
- A summary of research says how its source was read and claims no more than that supports ([P-014](problems/P-014-related-work-row-summarised-loosely.md)).
- Every problem is logged, whoever caused it and however small it seems.

## Where the method comes from

The problem loop follows Ray Dalio's five-step process, the decision records follow Michael Nygard's architecture decision records, and the blameless style follows the postmortem culture of Google's site reliability engineers. Sources and what was taken from each are in [RELATED_WORK.md](RELATED_WORK.md#how-the-work-is-run).
