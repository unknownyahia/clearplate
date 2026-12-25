# Problems

Every problem the project meets is written down here, whatever its kind: in the data, the code, the operations, the documents or the way the work was done. Each one goes through the same loop until it is closed:

1. **Identify.** What happened, how it was noticed and what it affected. A problem is never tolerated or left unrecorded because it seems small.
2. **Diagnose.** The root cause, not the symptom: keep asking why until the answer is something that can be changed.
3. **Design.** The options for getting around it, with why each was taken or not. A choice with lasting effect also gets a [decision record](../decisions/).
4. **Push through.** What changed, and the evidence that it worked.
5. **Never again.** The guard that stops the same mistake from happening twice: a test, a check or a written rule, and the general lesson.

A closed problem names its guard in the `Guard` row, and `tests/test_process.py` fails if that guard does not exist. An open problem has a `Plan` and a `Due` date instead. Problems are never deleted; a problem that comes back is reopened in its own file, so its history stays together.

## To add a problem

Copy the newest file, give it the next number and a short slug, fill in the table and the five sections, and add a row below. The design review of 21 December 2026 found 16 earlier problems in the plan (F1 to F16); their resolutions are in [REVIEW_RESOLUTION.md](../implementation/REVIEW_RESOLUTION.md).

## Index

| ID | Problem | Part | Status |
| --- | --- | --- | --- |
| [P-001](P-001-hub-downloads-did-not-match-their-layers.md) | The county's CSV downloads did not match their layers | Capture | Closed |
| [P-002](P-002-long-pull-lost-its-connection.md) | A long pull lost its connection | Capture | Closed |
| [P-003](P-003-item-numbers-changed-meaning.md) | Form item numbers changed meaning when the state renumbered its form | Public bundle and dashboard | Closed |
| [P-004](P-004-violations-per-visit-looked-like-it-was-rising.md) | Violations per visit looked like it was rising | Public bundle and dashboard | Closed |
| [P-005](P-005-first-forecast-date-was-impossible.md) | The first forecast could not have been made on 31 December | Study | Closed |
| [P-006](P-006-placeholder-ran-literally.md) | A placeholder in a command block ran as written | Process | Closed |
| [P-007](P-007-runtime-kept-old-code.md) | Updating the scheduled job's runtime would have kept the old code | Operations | Closed |
| [P-008](P-008-check-in-date-computed-by-hand.md) | The Step 5 check-in date was computed by hand | Process and study schedule | Closed |
| [P-009](P-009-scheduled-failures-were-silent.md) | Failures of the scheduled job were silent | Operations | Closed |
| [P-010](P-010-figure-missed-a-command.md) | The architecture figure missed a command | Documentation | Closed |
| [P-011](P-011-violation-objectids-renumbered.md) | Violation OBJECTIDs are renumbered between extracts | Identity (Step 5) | Open |
| [P-012](P-012-restore-not-drilled-on-the-mac.md) | A restore has not been drilled on the Mac | Operations (Step 10) | Open |
| [P-013](P-013-nested-heredoc-ran-stray-lines.md) | A nested heredoc ran stray lines in my shell | Process | Closed |
| [P-014](P-014-related-work-row-summarised-loosely.md) | A related-work row summarised a paper loosely | Research (related work) | Closed |
| [P-015](P-015-a-stopped-schedule-left-no-trace.md) | A stopped schedule would have left no trace | Operations | Closed |
| [P-016](P-016-a-guard-covered-one-of-four-places.md) | A guard covered one of the four places it was meant to guard | Process | Closed |
| [P-017](P-017-the-first-origin-missed-a-gate-b-rule.md) | The first origin missed a Gate B rule | Study | Closed |
| [P-018](P-018-backups-left-out-the-step-5-decisions.md) | Backups left out the Step 5 decisions | Operations (backup and restore) | Closed |
| [P-019](P-019-the-figure-drew-parts-that-were-never-built.md) | The architecture figure drew parts that were never built | Documentation | Closed |
| [P-020](P-020-the-disk-would-fill-before-the-study-ends.md) | The Mac's disk would fill before the study ends | Operations | Open |
| [P-021](P-021-the-dashboard-showed-a-development-result-as-the-studys-result.md) | The dashboard showed a development result as the study's result | Dashboard | Closed |
| [P-022](P-022-widening-the-period-put-the-years-out-of-order.md) | Widening the period put the monthly chart's years out of order | Dashboard | Closed |
| [P-023](P-023-the-dashboard-did-not-credit-the-county.md) | The dashboard did not credit the county or its licence | Dashboard | Closed |
| [P-024](P-024-the-readme-counts-went-stale.md) | The README's counts went stale | Documentation | Closed |
