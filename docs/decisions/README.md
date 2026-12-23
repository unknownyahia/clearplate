# Decisions

Every decision with lasting effect is recorded here with its reasons: the context, what was chosen, the alternatives and why each was not chosen, the consequences, and when to look at it again. Decisions are never deleted. A decision that changes keeps its file, takes the status `Superseded by D-xxx`, and the new record explains what was learned, so the history of the project's thinking stays readable.

The `Revisit when` row is how the project stays open-minded: it names the evidence that would reopen the decision. When that evidence appears, the decision is reviewed, whatever the effort already spent on it.

`tests/test_process.py` checks that every record has a status, a date, a revisit trigger, at least one alternative with its reason, and a history. To add one, copy the newest file, give it the next number, and add a row below.

## Index

| ID | Decision | Part | Status |
| --- | --- | --- | --- |
| [D-001](D-001-duckdb-and-parquet-storage.md) | Keep history in DuckDB and Parquet, without a lakehouse format | Storage | Accepted |
| [D-002](D-002-page-the-county-layers.md) | Capture by paging the county's layers, counted before and after | Capture | Accepted |
| [D-003](D-003-promote-visit-identity-on-evidence.md) | Start visit identity local to each capture and promote it only on evidence | Identity and history | Accepted |
| [D-004](D-004-aggregate-only-publication.md) | Publish aggregates only, with at least 10 facilities in every cell | Public bundle and disclosure | Accepted |
| [D-005](D-005-approve-slice-catalog-v2.md) | Approve slice catalog v2 on two conditions | Public bundle | Accepted |
| [D-006](D-006-count-violations-over-listed-facilities.md) | Count violations per visit over facilities still on the county's list | Public bundle | Accepted |
| [D-007](D-007-key-items-by-form.md) | Key violation items by the form in use on the event date | Public bundle and dashboard | Accepted |
| [D-008](D-008-prospective-registered-study.md) | A prospective, registered forecast study, from the origin of 1 March 2027 | Study | Accepted |
| [D-009](D-009-schedule-on-the-mac-for-now.md) | Run the scheduled job on the Mac for now | Operations | Accepted |
| [D-010](D-010-streamlit-over-the-public-bundle.md) | A Streamlit dashboard that reads only the public bundle | Dashboard | Accepted |
| [D-011](D-011-separate-runtime-for-the-schedule.md) | A separate runtime for the scheduled job, rebuilt on every update | Operations | Accepted |
| [D-012](D-012-earlier-prototype-as-history.md) | Keep the earlier prototype's exports as reference data | Repository | Accepted |
| [D-013](D-013-historical-analysis-is-exploratory.md) | Keep the historical analysis exploratory and apart from the registered study | Historical analysis (Step 6) | Accepted |
| [D-014](D-014-problems-and-decisions-in-the-repository.md) | Keep problems and decisions as files in the repository, checked by tests | Process | Accepted |
| [D-015](D-015-continuous-integration.md) | Run the lint and the full test suite on every push and pull request | Process | Accepted |
| [D-016](D-016-health-check-and-notifications.md) | Surface problems with a health check and Mac notifications | Operations | Accepted |
| [D-017](D-017-keep-approval-files-with-their-runs.md) | Keep every approval file in the receipt of the run that used it | Governance | Accepted |
| [D-018](D-018-study-reporting-standards.md) | Audit leakage with the model info sheet and report the study against REFORMS | Study (Gate B) | Accepted |
| [D-019](D-019-let-the-code-decide-when-to-register.md) | Start the study on 1 March 2027 and let the code decide when it can be registered | Study | Accepted |
| [D-020](D-020-measure-disk-headroom-and-stop-runs-before-the-disk-is-full.md) | Measure disk headroom in weekly captures and stop a run before the disk is full | Operations | Accepted |
| [D-021](D-021-publish-a-clean-snapshot-and-keep-the-full-history-private.md) | Publish a clean snapshot and keep the full history private | Repository | Accepted |
