# Implementation playbook

Build the Public Health Inspection Intelligence Platform in eleven steps. Each step says what to build, which contracts it uses and which command shows it is done. Exact names and formats are in the [implementation contracts](implementation/CONTRACTS.md). The [system design](SYSTEM_DESIGN.md) explains the reasons, and the [project plan](../PROJECT_PLAN.md) sets research scope and release gates. Every step follows the [principles](PRINCIPLES.md): a problem met on the way goes into the problem log with its guard, a lasting choice gets a decision record, and a change goes through a pull request with CI.

## Before Step 1

Run these from the repository root with Python 3.11 or newer. They need only the standard library.

```sh
python3 docs/implementation/check_examples.py                          # recompute and verify every reference group
python3 docs/implementation/check_examples.py --export .local/fixtures # the target must not exist yet
mkdir -p tests/fixtures && cp -R .local/fixtures/demo tests/fixtures/demo
```

Workspaces and exports live under `.local/`, which the root `.gitignore` ignores. The export holds the demo, the acquisition scenarios, an eight-capture history sequence, the research and disclosure cases, and `expected.json`. Its README says which step uses each folder.

The demo has 30 facilities with one routine visit each on 1 February 2024. Dates use the live feed’s form, `2024/02/01 00:00:00+00`, and the type is `1 - INSPECTION`. Ten visits score 94, ten score 98 and ten are blank, and the 20 violation rows have a BOM and quoted multiline comments. The first report must show **30 recorded visits, 20 scored, 10 unscored, a score sum of 1920.00 and a mean of 96.0000** for February 2024, marked `PARTIAL`.

The checker tests the application in two ways:

| Mode | What it checks | Steps |
| --- | --- | --- |
| `--accept STEP --cli CMD` | Runs the step’s commands on fresh workspaces, then reads the receipts, reports, Parquet tables, pointers and public files that the CLI wrote. | 1–4, 9, 10 |
| `--compare FILE` | Compares the golden groups (`point_in_time`, `labels`, `evaluation`, `disclosure`) that your own functions computed from the exported research files. | 7–9 |

```sh
uv run python docs/implementation/check_examples.py --accept step1 --cli ".venv/bin/wake-inspections"
uv run python docs/implementation/check_examples.py --compare .local/golden.json
```

`--accept` exits 0 only when every check passes. On a failure it lists each failed check and keeps the workspaces; `--keep` keeps them after a pass too. Once a step passes, run its acceptance in CI, and run `--accept all` before each gate. [Contracts §17](implementation/CONTRACTS.md#17-acceptance-commands) lists what each step runs and checks.

## Implement in this order

Start with native DuckDB, Parquet, one writer, a filesystem registry and Streamlit. The approved fixture bundle and the live bundle use the same reader. Keep source interpretation and public access decisions outside the dashboard. Keep the statistical and modelling functions out of notebooks, so the CLI and independent verification can run from pinned artifacts.

Steps 1–4 build the offline data path on fixtures. Weekly raw capture starts at the end of Step 2, so source evidence accumulates while the rest is built. Step 5 turns that evidence into source contracts. Use the scientific and release gates before making claims from live data.

### Step 1 · Runnable foundation

- **Build.** `pyproject.toml`, `uv.lock` and the `wake_inspections` package with `cli.py`, typed configuration and a workspace module. Implement `run --profile fixture` and `run --profile replay` over an input manifest ([§4](implementation/CONTRACTS.md#4-input-manifests)), the writer lock and exit codes ([§3](implementation/CONTRACTS.md#3-commands)), run and source receipts ([§6](implementation/CONTRACTS.md#6-run-and-source-receipts)), the content-addressed raw store and the test hooks ([§16](implementation/CONTRACTS.md#16-test-hooks)). Until Step 3 a run only records sources.
- **Done when.** `--accept step1` passes. The demo run completes with three accepted, corroborated source receipts whose hashes, byte counts and raw paths match. An unknown profile and a workspace that is a file both exit 2.

### Step 2 · Accept and preserve source captures

- **Build.** The 13 ordered acceptance checks and their reason codes, including the blocking comparison of the strict-parse count with DuckDB’s loaded count ([§5](implementation/CONTRACTS.md#5-source-acceptance)). Keep rejected bytes under the run’s receipt. Add the live adapter: streamed downloads, byte limits, the `returnCountOnly` count before and after each download, and a fake transport for timeouts and rejected responses. Defer HTTP validators, 304 handling and the paged-query fallback until live evidence needs them.
- **Done when.** `--accept step2` passes. The 12 acquisition scenarios give their expected status and reason code, and the demo bytes under new snapshot IDs end `NO_CHANGE` with three new observations and no new raw file. A first live capture of the three feeds is accepted, or the disagreement between the layer count and the download is measured and recorded.
- **Then start weekly capture.** On the always-on host, schedule `run --profile live` once a week. Until Step 3 exists it records bytes and receipts only. By Gate B each feed needs at least eight consecutive weekly receipts.

### Step 3 · Warehouse and first report

- **Build.** Typed parsing and row dispositions ([§5](implementation/CONTRACTS.md#5-source-acceptance)), the tables and the five reports ([§9](implementation/CONTRACTS.md#9-private-tables-and-reports)), and the private release with its manifest, install and pointer ([§8](implementation/CONTRACTS.md#8-releases-and-pointers)). Write the data dictionary: for each table, the raw field, canonical field, type, grain, unit, null rule, keys, allowed values, normalization rationale and test.
- **Done when.** `--accept step3` passes. The demo reports match row for row, `dim_facility` keeps leading zeros, and the facility-date case gives two visits and two violation rows in one facility-month, not four.

### Step 4 · History, recovery and replay

- **Build.** `control.history_apply`, `silver.visit_version` and the `admissible_visit_versions` view ([§7](implementation/CONTRACTS.md#7-identity-and-history)). Release identity, the `NO_CHANGE` rule, install with reuse or quarantine, readiness and recovery ([§6](implementation/CONTRACTS.md#6-run-and-source-receipts), [§8](implementation/CONTRACTS.md#8-releases-and-pointers)). The failpoints and `hold_lock` ([§16](implementation/CONTRACTS.md#16-test-hooks)). Materialize only the latest snapshot in `silver.inspection`.
- **Done when.** `--accept step4` passes. The 12-run sequence gives the expected statuses, pointers and recovery actions. The corrupted install is quarantined under `releases/.failed/`, the release left without `ready.json` gets a repaired one, the run started during the held lock exits 75, and the final release’s `visit_version.parquet` holds the 35 expected rows.

### Step 5 · Real feeds and source contracts

- **Build.** From the weekly captures, write one source contract per feed: endpoint and layer, terms, header and date forms, the `TYPE` vocabulary and its mapping, whether files end with a terminator, the corroboration method and any measured lag, the key-mode decision and its evidence ([§7](implementation/CONTRACTS.md#7-identity-and-history)), and removal semantics. After the key-mode decision, replay the stored captures in order with the promoted mode to build history. Produce the month-by-source coverage ledger and pin a verified input set for an independent rebuild.
- **Done when.** Each feed has a recorded contract and key-mode decision. The first complete pull reconciles with the layer counts, coverage shortfalls have explicit statuses, and the coverage ledger reports retention per feed. Cohorts and coverage denominators use only facility types that the inspection feed covers; the archive shows 834 facilities (20.1%) in four types with no inspection rows in 2024–2025 ([project plan, section 2](../PROJECT_PLAN.md#2-earlier-prototype-and-migration)).

### Step 6 · Historical analysis

- **Build.** Score, facility and violation measures in the metric registry, the versioned statistical protocol, and the coverage and survivorship comparisons. Start with the `latest` and `stable_panel` populations. `observed_history` and `high_coverage` equal `latest` until months of snapshots exist.
- **Done when.** A reviewer reproduces an annual count and score summary from raw rows. The 2024–2025 slice of the first live build is compared with the earlier prototype's frozen exports (12,403 visits: 6,236 in 2024 and 6,167 in 2025; 21.54% of visits below 96), and each difference is explained by population or cutoff. [Statistical programme](../PROJECT_PLAN.md#6-statistical-research-programme).

### Step 7 · Features and labels

- **Build.** `research register`, `research features` and `research label` ([§3](implementation/CONTRACTS.md#3-commands), [§10](implementation/CONTRACTS.md#10-research-files), [§11](implementation/CONTRACTS.md#11-labels-and-adjudication-evidence)): the origin clock, eligibility, the as-of query, features with provenance, adjudication evidence records and the ten label rules. Add the `event_order_only` view for development data. Defer the cold-start evaluation, which no acceptance rule uses.
- **Done when.** Your functions, run on the exported `research/point_in_time_case.json` and `research/label_cases.json`, pass `--compare` for `point_in_time` and `labels`. A later correction never changes a sealed feature file, a synthetic future feature fails the availability check, and every origin reports eligible, scored and unresolved counts.

### Step 8 · Models and controlled scoring

- **Build.** Split manifests with `fit_date` ([§10](implementation/CONTRACTS.md#10-research-files)); the prevalence, last-score and trailing-mean baselines; logistic regression and the shallow tree; calibration, metrics and the facility-cluster bootstrap; the registry; and `research score` with sealing, idempotent re-runs and the scoring window. Ensembles and SHAP stay conditional.
- **Done when.** `--compare` passes for `evaluation`: Brier skill 0.127036 by facility-month and −0.793103 by unique visit. The split test rejects a training row whose evidence cutoff falls after `fit_date`. A second `research score` for a sealed origin returns the same receipt, and scoring held behind the lock finishes after the lock is released, inside its window.
- **Then preregister.** Write the protocol with numeric definitions, including the reversal rule and the coverage floors set from development data. [Prospective criteria](../PROJECT_PLAN.md#confirmatory-acceptance-and-stopping-rules).

### Step 9 · Public bundle and dashboard

- **Build.** The public bundle, slice catalog v1, disclosure rules D1–D4 and the ledger ([§12](implementation/CONTRACTS.md#12-public-bundle), [§13](implementation/CONTRACTS.md#13-disclosure-rules)), `publish` and `rollback` with approval files ([§14](implementation/CONTRACTS.md#14-approvals)), and the Overview and Data reliability pages over the read-only `public/` mount. The fixture profile publishes with its generated approval; replay and live never publish. Add the Violation, Geography and Predictive research pages only when their slices pass disclosure.
- **Done when.** `--accept step9` passes and `--compare` passes for `disclosure`. The chart, table and CSV show the same values from one `public_release_id`, and keyboard use, empty results, pending research and a stale refresh have explicit states.

### Step 10 · Operations

- **Build.** The locked Linux image, the worker and dashboard containers, the scheduler (the weekly refresh, and scoring windows with retry after exit 75), resource guards tested with a fake clock (built as the disk floor and headroom check, tested with `WAKE_FREE_BYTES`: [D-020](decisions/D-020-measure-disk-headroom-and-stop-runs-before-the-disk-is-full.md)), and `backup` and `restore` ([§15](implementation/CONTRACTS.md#15-backup-and-restore)). With a local deployment, keep the spend caps as written policy and skip metering code.
- **Done when.** `--accept step10` passes: a restore passes its five checks, and a corrupted file, a missing pinned payload and a non-empty target are refused with their reason codes. A drill on the target host restores the latest release within two hours and records the time.

### Step 11 · Independent verification and release scope

- **Build.** Collect the raw input manifest, dependency lock, clean build evidence, quality and recovery receipts, aggregate bundle, study versions and independent calculations. Apply the go/no-go matrix by claim and release scope.
- **Done when.** A reviewer reproduces the claimed analytics and available study results without the production calculation helpers. The approver records the exact release, allowed claims, unresolved evidence, rollback target and prospective status. Forecasting and experiment design become later work packages after the core gates close. [Release decision matrix](../PROJECT_PLAN.md#release-decision).

## Decisions to make before the step that needs them

| Decision | Needed by | Status |
| --- | --- | --- |
| The always-on capture host and its filesystem | End of Step 2 | Open |
| Count corroboration per feed | Step 2, confirmed in Step 5 | `arcgis_layer_count` over a paged layer query; the Hub exports failed the count check on 22 December 2026 ([§5](implementation/CONTRACTS.md#5-source-acceptance)) |
| Key mode per feed and the routine `TYPE` values | Step 5 | Rules and a provisional mapping in [§5](implementation/CONTRACTS.md#5-source-acceptance) and [§7](implementation/CONTRACTS.md#7-identity-and-history). Violation `OBJECTID`s were renumbered between the Hub extract and the layer, and 99.97% of inspection rows had a unique natural key on 22 December 2026; decide after four weekly captures |
| Threat model and v1 slice catalog | Step 9 | Proposed in [§12–13](implementation/CONTRACTS.md#12-public-bundle); confirm |
| Slice catalog v2 (places, violations and form items) | Before those views are published | Approved on 22 December 2026 with two conditions ([DISCLOSURE_REVIEW_V2.md](implementation/DISCLOSURE_REVIEW_V2.md)) |
| Coverage floors, reversal rule and fold layout | Step 8 preregistration | Rules proposed; set the floors from development data |
| Who records adjudication evidence and who reviews it | Step 7 | Maintainer records; independent reviewer reviews ([§11](implementation/CONTRACTS.md#11-labels-and-adjudication-evidence)) |
| Independent reviewer and release approver | Step 7 and Gate D | Open |

## Evidence that requires a live run

| Finding | Implementation path |
| --- | --- |
| The earlier prototype's raw CSVs or catalog are unavailable | Keep its frozen outputs for historical regression and verify the new pipeline against newly pinned source snapshots. Record that exact archive replay is still open. |
| A source lacks durable event identity | Keep snapshot-local keys, source-row facts and independently verified aggregate measures. Record a readiness issue when prospective event identity cannot be established. |
| Missingness, closures or feed gaps prevent a mature score | Retain the coverage or unresolved status and its evidence. The binary label stays null, and eligible records stay in follow-up coverage totals. |
| Candidate fails coverage, calibration or baseline criteria | Preserve verified results and the baseline. Report the prospective scope and limits under the registered criteria. |
| A refresh crosses a resource or integrity limit | Halt that run, keep the last verified release, record the fault, and use the recovery procedure. Recheck the next candidate before moving the pointer. |

## Working rule for each change

Start from the named fixture or pinned manifest, implement one slice through its normal entry point, and recreate it from a clean workspace. Keep every passed `--accept` step in CI. Save the relevant artifact IDs, verification receipts and remaining evidence. Use the live and deployment gates for the behaviour they need to establish. The [review resolution](implementation/REVIEW_RESOLUTION.md) records which review finding each contract and check answers.
