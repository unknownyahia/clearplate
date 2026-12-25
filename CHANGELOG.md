# Changelog

The history of ClearPlate: what changed, when and why, newest first. Problems and decisions are linked where they explain a change. The full reasoning behind each decision is in [docs/decisions/](docs/decisions/), and every problem met so far is in [docs/problems/](docs/problems/).

This public repository starts on 23 December 2026 ([D-021](docs/decisions/D-021-publish-a-clean-snapshot-and-keep-the-full-history-private.md)). The entries before that point describe work whose commits are kept in a private archive.

## 25 December 2026: the county's credit on every page, and the README's counts

- **Dashboard.** Every page that shows the county's data now credits Wake County Open Data and links the CC BY 4.0 licence, in the sidebar and in the footer. The footer also says that the figures are aggregates computed from the data and that ClearPlate is not affiliated with or endorsed by the county. A synthetic demo bundle claims neither ([P-023](docs/problems/P-023-the-dashboard-did-not-credit-the-county.md)).
- **README.** The Highlights' counts were a day behind: 150 tests and 21 problems against 152 and 22. They now say 156 tests, 24 problems and 21 decisions, and a test counts all three again on every run ([P-024](docs/problems/P-024-the-readme-counts-went-stale.md)). The line on the capture names the capture behind the public release, which found more rows than the first live capture that day. The acceptance suite still passes 914 checks.
- **Project plan.** Section 9 lists the credit among what every dashboard page shows.
- **Guards.** `check_guards.py` puts 34 recorded mistakes back, and all 34 are caught.
- **Screenshots.** Taken again from public release `21e9e445`, so the five pictures show the credit in the sidebar and the footer. Nothing else on the pages changed. The walkthrough still shows the pages before the credit.

## 24 December 2026: the architecture figure in the dashboard's style

- **Architecture figure.** Redrawn to look like a page of the dashboard: a dark sidebar with the county's feeds, the backup target, the study protocol and the legend; white cards on the dashboard's light page; its chips, dark cards and typefaces (Space Grotesk, Inter and JetBrains Mono). The browser now shows the dashboard's own sidebar and pages, the crash-safe release is drawn like the trail on the Data reliability page, and the prediction clock like the forecast month on the Predictive research page. Every part, flow and date is as before; a few labels are shorter.
- **One source for the colours.** The figure reads its colours from the dashboard's `ui.py` each time it is rendered, so the two cannot drift apart. Space Grotesk and JetBrains Mono come with the figure's source, under the SIL Open Font License, and a label that uses a character their subsets lack stops the render. The Design canvas was redrawn from the same source.

## 24 December 2026: a longer walkthrough, and the monthly chart's axis

- **README.** The walkthrough is now an 80-second tour of all five pages, recorded from public release `21e9e445`. A drawn pointer clicks, types and hovers in the real dashboard: a tooltip on the monthly chart, the period widened to all years and shown as a table, a tooltip on violations per visit, a town and a year picked on Geography. A caption under the window says what each step shows. It is 1080 pixels wide instead of 960, so its text can be read when the GIF is opened at full size.
- **Overview chart.** Choosing "All years" after "5 years" drew 2022 to 2026 before 2013 to 2021, because the chart kept the months it already had in front. Every bar chart now orders its axis by value ([P-022](docs/problems/P-022-widening-the-period-put-the-years-out-of-order.md)).
- **Guards.** `check_guards.py` puts 30 recorded mistakes back, and all 30 are caught.

## 23 December 2026: a walkthrough at the top of the README

- **README.** A 20-second walkthrough of the five dashboard pages now opens the README, recorded from public release `21e9e445`. The Overview screenshot moved down to the Dashboard section with the other four. `take_screenshots.py --walkthrough` records it again.

## 23 December 2026: a summary at the top of the README

- **README.** Badges for the test workflow, the Python version and the data licence; a Highlights list of what the platform does, with the figures behind it; and the tools it is built with.

## 23 December 2026: the repository becomes public

- **A clean start.** The public repository begins with one commit that holds the project as it stood on 23 December 2026. The earlier prototype's files are not in it, and its commits use GitHub's no-reply address ([D-021](docs/decisions/D-021-publish-a-clean-snapshot-and-keep-the-full-history-private.md)).
- **The earlier prototype.** Its description was removed with its files; the two facts about its data that shape the study's cohorts moved to section 2 of the [project plan](PROJECT_PLAN.md#2-earlier-prototype-and-migration), and its two frozen exports stay in `reference/` ([D-012](docs/decisions/D-012-earlier-prototype-as-history.md)).
- **Credit for the data.** The README names Wake County's open data portal and the Creative Commons Attribution 4.0 licence the data is published under.

## 23 December 2026: screenshots and the architecture in the README

- **README.** The dashboard's Overview page now heads the README. A new Architecture section shows the figure, and the Dashboard section shows the other four pages. All the screenshots come from public release `21e9e445`. `docs/screenshots/take_screenshots.py` takes them again from any workspace's current bundle.
- **Predictive research page.** It showed the development result on past data as "Results available". The header now says "No prospective result yet", and the card is titled "Development result" and says it is not the study's answer. The forecast example is worded as an example ([P-021](docs/problems/P-021-the-dashboard-showed-a-development-result-as-the-studys-result.md)).
- **Guards.** `check_guards.py` puts 28 recorded mistakes back, and all 28 are caught.

## 23 December 2026: the figure checked against the code

- **Architecture figure.** Checked part by part against the code. Retention and "resource guards" were drawn but never built, so the operations lane now shows what runs: Public Status and Health & Alerts. The figure adds the cycle's record of its runs, the approval file each receipt keeps, and what registration waits for. Each drawn part names the code that runs it, and a test fails when a part has none ([P-019](docs/problems/P-019-the-figure-drew-parts-that-were-never-built.md)).
- **Backups cover the whole workspace layout.** `backup` left out the Step 5 decisions, the cycle's record of its runs and the historical analysis; a restore would have passed its checks and gone back to the old visit keys. A test now compares the backup with the layout in the contracts ([P-018](docs/problems/P-018-backups-left-out-the-step-5-decisions.md)).
- **Disk headroom.** The Mac's disk was 95% used with 12.8 GB free, and each weekly capture adds 206 MB, which runs out before the study ends. `health` now measures the headroom in weekly captures and raises `DISK_LOW` eight weeks before `run` would stop, and `run` refuses to start below 2 GB free (`RESOURCE_LIMIT`). The lasting fix is due by 8 February 2027 ([P-020](docs/problems/P-020-the-disk-would-fill-before-the-study-ends.md), [D-020](docs/decisions/D-020-measure-disk-headroom-and-stop-runs-before-the-disk-is-full.md)).
- **Contracts.** The test hooks `WAKE_FAKE_LIVE` and `WAKE_FREE_BYTES`, the disk measure and `DISK_LOW`, the backup's coverage, and `RESOURCE_LIMIT`. A test now checks that every health code and test hook the code uses is listed there.
- **Guards.** `check_guards.py` puts 27 recorded mistakes back, and all 27 are caught.

## 23 December 2026: the study starts on 1 March 2027

- **First origin moved to 1 March 2027.** The playbook asks for eight consecutive weekly captures before Gate B; on the cycle's schedule only six would have existed before the 1 February window ([P-017](docs/problems/P-017-the-first-origin-missed-a-gate-b-rule.md), [D-019](docs/decisions/D-019-let-the-code-decide-when-to-register.md)).
- **Registration checks its own preconditions.** `research register` refuses unless the first origin is the next one and its window has not opened, there are eight weekly captures, Step 5 has built the visit history and both models are approved, and it records the evidence it was registered on. `health` notes `REGISTRATION_READY` when the study can be registered.
- **Figure.** The prediction clock shows the origin of 1 March 2027, its horizon end on 27 August and its evidence cutoff on 25 September 2027.
- **P-015's question answered.** The cycle's log on the Mac showed that the schedule had run on 22 December as planned.
- **Guards.** `check_guards.py` now puts 21 recorded mistakes back, four of them in registration, and all 21 are caught.

## 23 December 2026: the nine principles applied to every part

The owner set nine principles for the whole project ([docs/PRINCIPLES.md](docs/PRINCIPLES.md)). Applying them changed the following.

- **Problems and decisions.** A problem log with the five-step loop ([P-001](docs/problems/P-001-hub-downloads-did-not-match-their-layers.md) to [P-016](docs/problems/P-016-a-guard-covered-one-of-four-places.md)) and a decision log with the alternatives and why each was not chosen ([D-001](docs/decisions/D-001-duckdb-and-parquet-storage.md) to [D-018](docs/decisions/D-018-study-reporting-standards.md)), both written back to the start of the project. `tests/test_process.py` fails if a closed problem's guard is missing or a decision lacks its reasons ([D-014](docs/decisions/D-014-problems-and-decisions-in-the-repository.md)).
- **Health check.** `wake-inspections health` measures captures, runs, the public bundle and the study against fixed thresholds, and exits 1 on a problem. Every `cycle` ends with it and shows a Mac notification while a problem lasts, then records its own run in `private/cycle_runs.jsonl`, so a schedule that stopped is reported as `CYCLE_SILENT` ([D-016](docs/decisions/D-016-health-check-and-notifications.md), [P-009](docs/problems/P-009-scheduled-failures-were-silent.md), [P-015](docs/problems/P-015-a-stopped-schedule-left-no-trace.md), [contracts §19](docs/implementation/CONTRACTS.md#19-health)).
- **Approvals kept with their runs.** `publish`, `rollback`, `research approve-model` and `research register` keep a copy of the approval file they used in the run's receipt ([D-017](docs/decisions/D-017-keep-approval-files-with-their-runs.md)).
- **Related work.** A dated review of papers, code and documentation, with what ClearPlate takes or leaves and three open questions for Gate B ([docs/RELATED_WORK.md](docs/RELATED_WORK.md)). Two rows of the plan's table were corrected ([P-014](docs/problems/P-014-related-work-row-summarised-loosely.md)); the leakage audit and the study report now follow published standards ([D-018](docs/decisions/D-018-study-reporting-standards.md)).
- **Guards that are seen to work.** `docs/implementation/check_guards.py` puts 17 recorded mistakes back, one at a time, and expects each guard to catch its own. Its first run caught 14: three commands that keep their approval file had no test, now added ([P-016](docs/problems/P-016-a-guard-covered-one-of-four-places.md)). All 17 are caught now.
- **Documents checked by tests.** `tests/test_docs.py` fails on a placeholder in a command block ([P-006](docs/problems/P-006-placeholder-ran-literally.md)), a runtime update that would not rebuild the package ([P-007](docs/problems/P-007-runtime-kept-old-code.md)), a command missing from the README or the figure ([P-010](docs/problems/P-010-figure-missed-a-command.md)), and a broken link between documents.
- **README.** The approval, replay and analysis-check blocks now run as written; a section on the health check; the Status section lists open problems and decisions.
- **Continuous integration.** Lint, formatting and the full test suite with acceptance run on every push and pull request, with a pull request template that asks for the problem, the decision, the guard and the measurement ([D-015](docs/decisions/D-015-continuous-integration.md)).
- **Architecture figure.** The command bar shows `health`, and the scheduler card names the health check.

## 22 December 2026

- The earlier prototype's frozen outputs moved to `reference/prototype-2024-2025/` ([D-012](docs/decisions/D-012-earlier-prototype-as-history.md)), and the design document was renamed `SYSTEM_DESIGN.md`.
- Architecture figure: `research approve-model` added to the command bar.
- The historical analysis of Step 6, with its protocol and an independent rebuild of the annual counts ([D-013](docs/decisions/D-013-historical-analysis-is-exploratory.md)); slice catalog v2 after a disclosure review ([D-005](docs/decisions/D-005-approve-slice-catalog-v2.md)); violations per visit counted over listed facilities ([D-006](docs/decisions/D-006-count-violations-over-listed-facilities.md), [P-004](docs/problems/P-004-violations-per-visit-looked-like-it-was-rising.md)); the figure updated.
- The study cycle (`cycle`) and its launchd schedule on the Mac ([D-009](docs/decisions/D-009-schedule-on-the-mac-for-now.md), [D-011](docs/decisions/D-011-separate-runtime-for-the-schedule.md)).
- The dashboard design, the proposed views, and violation items keyed by the form in use ([D-007](docs/decisions/D-007-key-items-by-form.md), [P-003](docs/problems/P-003-item-numbers-changed-meaning.md)).
- The implementation: capture, identity and history, warehouse and releases, research features, labels, models and sealed scoring, public bundle and disclosure, backup and restore, the dashboard, and the test suite ([D-001](docs/decisions/D-001-duckdb-and-parquet-storage.md), [D-003](docs/decisions/D-003-promote-visit-identity-on-evidence.md), [D-004](docs/decisions/D-004-aggregate-only-publication.md), [D-008](docs/decisions/D-008-prospective-registered-study.md), [D-010](docs/decisions/D-010-streamlit-over-the-public-bundle.md)).
- The reviewed plan before implementation: project plan, system design, playbook, contracts, reference cases, the acceptance checker and the architecture figure.
