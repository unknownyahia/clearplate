# ClearPlate

[![tests](https://github.com/unknownyahia/clearplate/actions/workflows/tests.yml/badge.svg)](https://github.com/unknownyahia/clearplate/actions/workflows/tests.yml) ![Python 3.13](https://img.shields.io/badge/python-3.13-blue) ![Data: CC BY 4.0](https://img.shields.io/badge/data-CC%20BY%204.0-lightgrey)

ClearPlate is a research platform for Wake County, North Carolina's public food-inspection records. It captures the county's three open feeds (inspections, violations and the restaurant inventory), keeps every capture as an immutable snapshot, builds versioned and verifiable data releases, publishes only aggregate statistics that pass disclosure checks, and runs a point-in-time study of whether a facility's inspection history helps forecast its next routine score. A Streamlit dashboard reads the published bundle.

![An 80-second walkthrough of the dashboard with a caption for each step: on the Overview, a tooltip on the monthly visits chart, the period widened to all years and the same numbers shown as a table; on Violation intelligence, a tooltip on violations per visit; on Geography, Cary picked on the town map and the year changed to 2015; then the forecasting study on Predictive research and the capture checks on Data reliability](docs/screenshots/walkthrough.gif)

ClearPlate is an independent research and decision-support prototype. It does not rank establishments, schedule inspections or judge food safety, and nothing it publishes identifies a facility. The plan, design and contracts that the code implements are in [PROJECT_PLAN.md](PROJECT_PLAN.md), [docs/SYSTEM_DESIGN.md](docs/SYSTEM_DESIGN.md), [docs/IMPLEMENTATION_PLAYBOOK.md](docs/IMPLEMENTATION_PLAYBOOK.md) and [docs/implementation/CONTRACTS.md](docs/implementation/CONTRACTS.md). The architecture is shown below and explained in [docs/architecture/](docs/architecture/). How the project handles problems, decisions and change is in [docs/PRINCIPLES.md](docs/PRINCIPLES.md).

The Python package and its command are named `wake-inspections`, as in the contracts.

The data comes from Wake County, North Carolina's [open data portal](https://data-wake.opendata.arcgis.com/): food inspections, violations and the restaurant inventory, published under the [Creative Commons Attribution 4.0](https://creativecommons.org/licenses/by/4.0/) licence. The figures, screenshots and reference exports in this repository are derived from it. ClearPlate is not affiliated with or endorsed by Wake County.

## Highlights

- **Verified capture.** Each week ClearPlate pages the county's three ArcGIS layers and checks every pull against the county's own counts, taken before and after it. The capture behind the public release of 22 December 2026 accepted 83,103 inspections, 318,300 violations and 4,193 facilities.
- **Versioned history.** Every change to a visit becomes a new version, so the research can ask what was known on any past date.
- **Immutable releases.** Each private release is verified by hash and installed crash-safe, with one writer at a time.
- **A pre-registered forecast study.** The protocol is frozen before the first forecast, with registration due in February 2027. Both models then seal their forecasts before each month begins, and outcomes are labelled only after a fixed evidence cutoff, so results cannot be tuned after the fact.
- **Aggregates only.** Every published cell covers at least 10 facilities, with complementary suppression and a ledger of everything released.
- **A dashboard** that reads only the published bundle and names the release behind every figure.
- **Engineering process.** 156 tests and a 914-check acceptance suite run in CI on every change, a health check follows every scheduled run, and 24 problems and 21 decisions are recorded with their root causes and the alternatives considered.

Built with Python 3.13, DuckDB, Parquet, NumPy, Streamlit, uv, pytest, ruff, GitHub Actions and launchd.

## Architecture

[![ClearPlate's architecture: the scheduler, maintainer and approver drive one worker that captures the county's three feeds, checks and versions them, installs private releases, runs the backup, health check and private study, and publishes only approved aggregate bundles, which the dashboard reads](docs/architecture/png/inspection-platform_architecture_expanded_600dpi.png)](docs/architecture/)

One Python worker, started by launchd on a Mac, is the only writer. It captures the three county feeds, checks and versions every visit, installs immutable private releases, and runs the private study and the historical analysis; after each scheduled run it checks its own health. Only aggregate bundles that a person has approved reach `public/`, which the dashboard reads. Each part of the figure names the code that runs it, and a test fails when a drawn part has none. The figure is drawn in the dashboard's own colours, type and shapes. [docs/architecture/](docs/architecture/) explains it part by part and has PDF, SVG and slide versions.

## Repository layout

| Path | Contents |
| --- | --- |
| `src/wake_inspections/` | The package: source acceptance, history, warehouse, releases, the public bundle and disclosure rules, backup and restore, live capture, the study (`research/`) and the dashboard (`dashboard/`) |
| `tests/` | Unit, end-to-end and acceptance tests, with the demo fixtures in `tests/fixtures/` |
| `protocols/` | The prospective study protocol `wake-next-routine-v1.toml` and its development variant |
| `docs/` | Principles, system design, playbook, contracts, the problem log (`docs/problems/`), the decision log (`docs/decisions/`), related work, reference cases, the checker `docs/implementation/check_examples.py`, the architecture figure (`docs/architecture/`), and the dashboard screenshots with the script that takes them (`docs/screenshots/`) |
| `deploy/` | The launchd job that runs the study cycle on a Mac |
| `reference/` | Frozen 2024–2025 exports from an earlier prototype on the same feeds, which the platform checks itself against |

## Setup

On macOS with [Homebrew](https://brew.sh):

```bash
brew install uv
git clone https://github.com/unknownyahia/clearplate.git
cd clearplate
uv sync
```

`uv sync` installs Python 3.13 if it is missing and creates `.venv` from `uv.lock`, with the development and dashboard dependencies. Every command below runs through `uv run`.

## Quick start (offline, about a minute)

```bash
uv run wake-inspections run --profile fixture --workspace .local/demo
uv run wake-inspections dashboard --workspace .local/demo
```

The first command builds a release from the synthetic demo snapshot in `tests/fixtures/demo/` and publishes its public bundle. The second opens the dashboard at <http://localhost:8501>. Workspaces under `.local/` are ignored by git.

## Commands

| Command | What it does |
| --- | --- |
| `run --profile fixture` | Builds from a synthetic input manifest (the demo by default) and publishes with a generated fixture approval |
| `run --profile replay --input-manifest FILE` | Rebuilds from pinned snapshot files, stages a public candidate and never publishes |
| `run --profile live` | Captures the three county feeds, then processes them like a replay; never publishes |
| `publish --candidate ID --approval FILE` | Promotes a staged public candidate with a human approval file |
| `rollback --channel public --release ID --approval FILE` | Points `public/current.json` back to an earlier bundle after rerunning the disclosure checks |
| `verify --release ID --channel private` (or `public`) | Re-hashes a release or bundle and repeats its structural checks |
| `backup --to DIR`, `restore --from DIR` | Copies what a restore needs; a restore runs five ordered checks |
| `research register`, `features`, `label`, `score`, `evaluate`, `approve-model` | The study commands (see below) |
| `dashboard` | Starts the read-only dashboard over `public/` |
| `cycle` | One scheduled step of the study: weekly capture, monthly sealing and due labels (see Running the study) |
| `analysis --protocol FILE` | The historical analysis of the current private release (see Historical analysis) |
| `health` | Measures captures, runs, the public bundle, the study and the disk's headroom, and lists problems; read-only, exits 1 on a problem (see Running the study) |

Every command that reaches its workspace takes a single writer lock and writes a receipt to `private/receipts/<run_id>/run.json`. Exit codes: `0` completed or no change, `1` `health` found a problem, `2` invalid arguments or target, `3` source, quality or maturity rejection, `4` integrity, resource, publication or internal failure, `75` writer lock busy, and `70` only for test failpoints.

## Live capture

```bash
uv run wake-inspections run --profile live --workspace .local/live
```

A live run reads the county's ArcGIS layers on `maps.wake.gov` (layer 1 inspections, 2 violations, 0 restaurants). For each layer it records the feature count, lists every OBJECTID, fetches the rows as OBJECTID ranges of at most 2,000 rows (three requests at a time, each retried with backoff), writes them as CSV in the layer's field order and records the count again. Dates are written in the time reference that the layer declares, Eastern Standard Time, so each date arrives as its local calendar day. A source whose count moves during the pull is captured once more and then rejected. Accepted bytes go to the raw store, and the run writes `input_manifest.json` and `live_capture.json` to its receipt folder, so the capture can be replayed exactly:

```bash
MANIFEST=$(ls -t .local/live/private/receipts/*/input_manifest.json | head -1)
uv run wake-inspections run --profile replay --workspace .local/live-replay --input-manifest "$MANIFEST"
```

The full pull is about 190 MB and takes about three minutes. Live and replay runs never publish. Each stages a public candidate under `private/candidates/<public_release_id>/`, and a person approves it with an approval file (section 14 of the contracts):

```bash
W=.local/live
C=$(ls -t $W/private/candidates | grep -v '\.' | head -1)
L=$(uv run python -c "import json,pathlib,sys; p=pathlib.Path(sys.argv[1]); print(json.loads(p.read_text())['public_release_id'] if p.is_file() else '')" $W/public/current.json)
PREVIOUS=$([ -n "$L" ] && echo "\"$L\"" || echo null)
cat > approval-$C.json <<EOF
{"approval_id": "appr-$C", "approved_at_utc": "$(date -u +%Y-%m-%dT%H:%M:%SZ)", "approver": "$(git config user.name)",
 "candidate_id": "$C", "channel": "public", "evidence": {}, "expected_previous_id": $PREVIOUS,
 "kind": "human", "rollback_target": null, "schema_version": 1, "scope": ["descriptive"]}
EOF
uv run wake-inspections publish --candidate $C --approval approval-$C.json --workspace $W
uv run wake-inspections dashboard --workspace $W
```

The block approves the newest staged candidate in your git name. `expected_previous_id` names the bundle that is live when you publish, and is `null` for the first one. Every command block in this README runs as written, with no placeholder to fill in ([P-006](docs/problems/P-006-placeholder-ran-literally.md)).

### First live capture, 22 December 2026

- All three sources were accepted and count-corroborated: 83,080 inspections, 318,195 violations and 4,191 restaurants, with no quarantined rows. A replay of the capture rebuilt the same release ID.
- The 2024–2025 slice matches the earlier prototype's frozen exports (`reference/prototype-2024-2025/`) exactly: 12,403 visits (6,236 in 2024 and 6,167 in 2025), a mean score of 97.09494, 21.54% of visits below 96, 145 scores below 90 and one score of zero. The same slice has 54,062 violation rows against the prototype's 55,252, and 4,763 rows without a code against 4,848. The county's Hub download of the violations still had the same bytes as the prototype's source (SHA-256 `d9cba987…`), so the two could be compared row by row with `docs/implementation/explain_violation_gap.py`. 1,554 rows are only in the old extract and 364 only in the layer. All 1,554 belong to 112 facilities that have no violation row left in the layer and are missing from today's inventory, and none of them reappears under another date. The difference is therefore the removal of those facilities' violation records plus later additions, not a counting error.
- The Hub CSV downloads on the county's open-data pages did not match their layers (81,528 inspection rows against 83,080, 315,059 violation rows against 318,195, 4,192 restaurants against 4,191). The inspection export ends on 14 September 2026, and all of its rows are in the layer, which has 1,552 more. A Hub download therefore cannot pass the count check, so the capture pages the layers instead. The details are in section 5 of [CONTRACTS.md](docs/implementation/CONTRACTS.md#5-source-acceptance). A file at `private/source_contract.json` in a workspace overrides any part of the capture settings in `src/wake_inspections/live.py`.
- The inspection feed's `TYPE` values are only `1 - INSPECTION` (81,937 rows) and `2 - RE-INSPECTION` (1,143), so the provisional visit-type mapping covers all of them.
- The state renumbered its inspection form on 1 October 2021: violation rows before that day use a 54-item form and later rows a 56-item form, which inserted item 2 (certified food protection manager) and item 5 (procedures for vomiting and diarrheal events). Item 47, for example, changed meaning, so ClearPlate keys every item by its form. In 2025, 1,038 violation rows fell on the two inserted items.
- The violations feed keeps records only for facilities on the county's current list: none of its 318,195 rows belongs to a facility missing from today's inventory, while the inspection feed keeps the visits of facilities that have left it (2,720 of 4,616 scored visits in 2013, 627 of 6,167 in 2025). Violations per visit is therefore counted over listed facilities only. `OBJECTID` is not a stable identity for violations either: of the prototype's 55,252 rows, 55,224 share their `OBJECTID` with a layer row about another facility.

## Running the study

The study needs a workspace that keeps capturing the county feeds and, once visit identity is settled, seals one batch of forecasts a month. These steps set it up on a Mac. The workspace lives in `~/ClearPlate`, outside the Downloads, Documents and Desktop folders, because macOS does not let background jobs read those.

1. **Capture and publish.** Run `run --profile live --workspace ~/ClearPlate/live`, approve its candidate with an approval file and `publish` it (see Live capture above), then start the dashboard with `--workspace ~/ClearPlate/live`.
2. **Develop the models.** For each monthly origin from January 2015 to May 2026, run `research features` and then `research label` with `--protocol protocols/wake-next-routine-dev.toml`, then `research evaluate` with the same protocol. This view orders events by date with an assumed publication lag, so it needs no capture history. On the capture of 22 December 2026 the evaluation used 282,361 facility-origins from 5,412 facilities in 41 rolling folds. It chose a depth-4 tree with sigmoid calibration over the last-score comparator, with a development Brier skill of 0.024 (95% interval 0.020 to 0.028) and 0.034 (0.017 to 0.052) on the held-back origins of April and May 2026.
3. **Schedule the cycle.** From the repository:

   ```bash
   UV_PROJECT_ENVIRONMENT=$HOME/ClearPlate/runtime uv sync --frozen --no-default-groups --no-editable --reinstall-package wake-inspections
   mkdir -p ~/Library/Logs/ClearPlate ~/Library/LaunchAgents
   sed "s#__HOME__#$HOME#g" deploy/com.clearplate.cycle.plist > ~/Library/LaunchAgents/com.clearplate.cycle.plist
   launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.clearplate.cycle.plist
   ```

   The first command installs a copy of the package in `~/ClearPlate/runtime`; run it again after changing the code. Keep `--reinstall-package`: without it, uv keeps the copy it built before, because the package version has not changed. launchd then runs `wake-inspections cycle --workspace ~/ClearPlate/live` at 10:17 and 22:47 local time, and a run missed while the Mac sleeps happens when it wakes. The log is `~/Library/Logs/ClearPlate/cycle.log`. To stop the schedule, run `launchctl bootout gui/$(id -u)/com.clearplate.cycle`.
4. **Promote the visit key (Step 5).** A live workspace starts with inspections in `snapshot_local` key mode, which records no visit history, so prospective `research features` and `research score` refuse with `NO_VISIT_HISTORY`. Once four weekly captures span at least 21 days (`wake-inspections health` then notes `STEP5_READY`), check the promotion rules in section 7 of the contracts and record the chosen mode as `key_modes.inspections` in `~/ClearPlate/live/private/source_contract.json`. The next capture then builds the history. On the capture of 22 December 2026, `OBJECTID` was unique and 99.97% of rows (83,052 of 83,080) had a unique `(facility_id, event_date, visit_type)`.
5. **Approve and register.** Approve both models for shadow scoring with `research approve-model` (an approval file with channel `model`, the model version as `candidate_id` and scope `["shadow_scoring"]`). Then freeze the prospective protocol with `research register --protocol protocols/wake-next-routine-v1.toml` (channel `protocol`, `candidate_id` `wake-next-routine-v1`, scope `["prospective"]`, and `candidate_model_version`, `baseline_model_version` and `prospective_from` in `evidence`). Registration refuses until its preconditions hold: the first origin is the next one and its scoring window has not opened, the workspace has eight consecutive weekly captures (the Gate B floor), Step 5 has built the visit history, and both models are approved. `wake-inspections health` notes `REGISTRATION_READY` when the captures and the key allow it. The first origin is 1 March 2027: the eighth weekly capture comes on 8 February, so register between then and 28 February at 08:00 Qatar time, when its scoring window opens ([D-019](docs/decisions/D-019-let-the-code-decide-when-to-register.md)).

Each `cycle` run does what is due:

- It captures when the newest completed live capture is six and a half days old, and again on the day before a scoring window opens unless a capture is under 20 hours old. It never starts a capture inside a scoring window. Labels need a capture at least every 14 days through each outcome window, and each capture adds about 190 MB to the raw store.
- Once the protocol is registered, it seals the next origin's forecasts inside its scoring window. The window runs from midnight to 23:45 New York time on the last day of each month, so the Mac must be awake at some point in it; an origin whose window passes unsealed has no forecast.
- It labels every sealed origin whose evidence cutoff has passed, 208 days after the origin.

Captures stage public candidates but never publish them, so the dashboard changes only when a person publishes a new bundle.

After its steps, each cycle runs the health check (section 19 of the contracts) and writes the result to the log. When a step failed or the check finds a problem, such as a failed or overdue capture, a run that never finished, a missed scoring window or overdue labels, the Mac shows a notification, at every cycle until it is fixed. Each cycle also records its run in `private/cycle_runs.jsonl`, so a schedule that stopped shows as `CYCLE_SILENT` once two days pass without a run. The check also weighs the free space on the workspace's disk against what a weekly capture adds, about 206 MB, and reports `DISK_LOW` eight weekly captures before `run` would stop; `run` refuses to start below 2 GB free ([P-020](docs/problems/P-020-the-disk-would-fill-before-the-study-ends.md)). A stopped schedule cannot show a notification itself, so run the same check by hand now and then:

```bash
uv run wake-inspections health --workspace ~/ClearPlate/live
```

## Dashboard

`wake-inspections dashboard --workspace DIR` starts Streamlit over `DIR/public` with the ClearPlate theme. It reads only the active public bundle and re-checks every file digest before it shows anything. Each page has its own address (`?page=overview`, `violations`, `geography`, `research`, `reliability`):

| Page | What it shows |
| --- | --- |
| Overview | The latest month against the same month a year earlier, visits per month, the score distribution with withheld bands, the share below 96 by year and mean scores by facility type |
| Violation intelligence | Violations per visit to facilities still on the county's list, outcomes, the most cited form items and how complete each violation field is (countywide totals) |
| Geography | The share of visits below 96 by town on a tile map, with a table of every place and its facility count |
| Predictive research | The study question, its pre-registered rules and progress, and the development result on past data, labelled as such; the study's own result appears only after outcomes mature |
| Data reliability | Source counts before and after each capture, the trail from snapshot to dashboard, the 2024–2025 check against the earlier prototype, and how many cells the release withholds |

A bundle built before the second slice catalog was approved (section 12 of the contracts) labels its Violation intelligence and Geography pages "Proposed view", and a bundle built from synthetic data says so on every page. A withheld figure is shown as hatched and never as a number. Every page that shows the county's data credits Wake County Open Data in the sidebar and the footer, links the CC BY 4.0 licence and says that the figures are aggregates computed from it.

[![The dashboard's Overview page: visits and mean score for November 2026, the share of visits below 96, the facilities on the county's list, visits per month since 2022, how 2025's visits scored with two bands withheld, the share below 96 by year since 2012, and mean scores by facility type](docs/screenshots/overview.png)](docs/screenshots/overview.png)

<table>
  <tr>
    <td width="50%"><a href="docs/screenshots/violations.png"><img src="docs/screenshots/violations.png" alt="Violation intelligence page: 2025 violations, violations per visit, the share corrected during the visit and on risk-factor items, the most cited form items, how violations were resolved, violations per visit since 2012 and how complete each field is"></a><br>Violation intelligence</td>
    <td width="50%"><a href="docs/screenshots/geography.png"><img src="docs/screenshots/geography.png" alt="Geography page: a tile map of the share of 2025 visits below 96 by town, with Rolesville withheld, the places with the fewest and most visits below 96, and a table of every place"></a><br>Geography</td>
  </tr>
  <tr>
    <td width="50%"><a href="docs/screenshots/research.png"><img src="docs/screenshots/research.png" alt="Predictive research page: the study question, its progress with registration next, how one forecast month works, the rules fixed before any result, and the development result on past data, labelled as not the study's answer"></a><br>Predictive research</td>
    <td width="50%"><a href="docs/screenshots/reliability.png"><img src="docs/screenshots/reliability.png" alt="Data reliability page: rows accepted and county counts before and after the capture for each feed, the trail from capture to dashboard, the check of the county's download files against its map layers, the check against the earlier prototype, and how many cells the release withholds"></a><br>Data reliability</td>
  </tr>
</table>

The walkthrough and the screenshots show public release `21e9e445`, published on 22 December 2026. The screenshots were taken on 25 December 2026 and show the credit line on every page; the walkthrough was recorded on 24 December 2026, before that line was added. To take them again from a workspace's current bundle (the first line downloads Chromium for Playwright once, about 150 MB):

```bash
uv run --with playwright playwright install chromium
uv run --with playwright python docs/screenshots/take_screenshots.py --workspace ~/ClearPlate/live
uv run --with playwright python docs/screenshots/take_screenshots.py --workspace ~/ClearPlate/live --walkthrough
```

## Historical analysis

```bash
uv run wake-inspections analysis --protocol protocols/historical-analysis-v1.toml --workspace ~/ClearPlate/live
RESULTS=$(ls -td ~/ClearPlate/live/private/analysis/historical-analysis-v1/*/ | head -1)results.json
python3 docs/implementation/reproduce_annual.py ~/ClearPlate/live --check "$RESULTS"
```

The first command writes `results.json`, `tables/*.csv` and `report.md` under `private/analysis/historical-analysis-v1/<data_release_id>/` (section 18 of the contracts). The second rebuilds the annual counts and score summary from the raw inspection rows with the standard library alone and compares them. The protocol was written after the data had been explored, so the results are exploratory. On the capture of 22 December 2026, for routine visits from 2013 to 2025:

- **Scores rose.** The mean routine score went from 95.91 in 2015 to 97.06 in 2025, and the share below 96 from 41.2% to 21.9%. With calendar month and facility type held fixed, scores rose 0.099 points a year (95% interval 0.090 to 0.109, clustered by facility). Within the same facilities they rose 0.081 a year (0.071 to 0.090), so most of the change happened inside facilities, not through which facilities were open.
- **Turnover explains little of it.** The 1,235 facilities inspected in both 2015 and 2025 gained 0.96 points (0.80 to 1.12), against 1.15 (1.03 to 1.27) for every facility inspected in those years.
- **Fewer violations are recorded per visit.** Over facilities still on the list, violation rows per visit fell from 7.31 in 2015 to 5.02 in 2025. The ratio over every visit seems to rise only because the violations of facilities that have left the list are gone from the feed; 59.7% of the 2013 routine visits that lost points belong to facilities with no violation record left, against 10.3% in 2025.
- **Scores carry over, and low scores bring follow-ups.** Consecutive routine scores at a facility correlate at 0.46 (0.41 to 0.52). A follow-up came within 60 days after 71.5% of routine visits below 90, and after almost none above.
- **Summer scores are lower.** The mean routine score is 96.2 to 96.3 from June to August, against 96.6 to 96.7 from November to March.
- **Coverage.** No month from 2013 to 2025 has fewer than half the median number of routine visits. 1,219 of the 4,191 facilities on today's list had no routine visit in 2024–2025, including all 756 food stands, 44 institutional food services, 31 limited food services and 7 elderly nutrition sites, so the inspection feed does not cover those types.
- **The earlier prototype is reproduced.** All 24 months of 2024–2025 match its frozen exports in visits and mean score, and the score distribution matches exactly.

## Study workflow on synthetic data

The study commands run on any workspace that has a release. To try them offline:

```bash
uv run python -m wake_inspections.synthetic .local/rdev-data
uv run wake-inspections run --profile fixture --input-manifest .local/rdev-data/input_manifest.json --workspace .local/rdev
export WAKE_TEST_HOOKS=1 WAKE_CLOCK=2025-02-01T12:00:00Z
for year in 2021 2022 2023; do for month in 01 02 03 04 05 06 07 08 09 10 11 12; do
  uv run wake-inspections research features --protocol protocols/wake-next-routine-dev.toml --origin $year-$month-01 --workspace .local/rdev
  uv run wake-inspections research label --protocol protocols/wake-next-routine-dev.toml --origin $year-$month-01 --workspace .local/rdev
done; done
uv run wake-inspections research evaluate --protocol protocols/wake-next-routine-dev.toml --workspace .local/rdev
unset WAKE_TEST_HOOKS WAKE_CLOCK
```

`evaluate` fits three comparators (prevalence, last score and trailing mean) and two candidate families (regularised logistic regression and a shallow tree, each with identity or sigmoid calibration) on rolling folds whose training rows matured before each fold's `fit_date`. It picks one comparator and one candidate, scores a held-back test block, and reports Brier skill with facility-cluster bootstrap intervals. After that, `approve-model` records a shadow-scoring approval for each model, `register` freezes `wake-next-routine-v1.toml` with both model versions, `score` seals predictions inside the 24-hour window before each origin, and `label` refuses origins whose evidence cutoff has not passed. Approval files follow section 14 of the contracts, and the test `tests/test_research.py::test_development_path_end_to_end` runs the whole sequence with one approval of each kind.

Results on synthetic data exercise the workflow; they say nothing about Wake County. `WAKE_TEST_HOOKS` and `WAKE_CLOCK` only fix the clock for a demonstration, and real runs use the system clock.

## Tests and checks

```bash
uv run pytest                      # unit and end-to-end tests (about a minute)
uv run pytest -m acceptance        # the checker's acceptance steps against the CLI
uv run python docs/implementation/check_examples.py --accept all --cli .venv/bin/wake-inspections
uv run python docs/implementation/check_examples.py --export .local/fixtures
uv run python -m wake_inspections.golden .local/fixtures .local/golden.json
uv run python docs/implementation/check_examples.py --compare .local/golden.json
uv run ruff check src tests && uv run ruff format --check src tests
uv run python docs/implementation/check_guards.py   # every recorded mistake, put back, is caught by its guard
```

`--accept all` covers playbook steps 1–4, 9 and 10. `--compare` checks the point-in-time, label, evaluation and disclosure groups against `docs/implementation/REFERENCE_CASES.json`.

## Status

Built: playbook steps 1–4 (foundation, source acceptance, warehouse, history and recovery), 6 (historical analysis), 7 and 8 (features, labels, models and sealed scoring), 9 (public bundle, disclosure rules D1–D4, publish, rollback and the dashboard) and 10 (backup and restore), plus the live capture and a second slice catalog (places, violation outcomes and form items), approved after a [disclosure review](docs/implementation/DISCLOSURE_REVIEW_V2.md) on 22 December 2026.

Still open:

- Step 5: source contracts and key-mode decisions recorded from several weeks of captures ([P-011](docs/problems/P-011-violation-objectids-renumbered.md)).
- A timed restore drill on the Mac, the last check of Step 10 ([P-012](docs/problems/P-012-restore-not-drilled-on-the-mac.md)).
- Room on the Mac's disk. Each weekly capture adds about 206 MB, and on 23 December 2026 the disk had 12.8 GB free, not enough to reach the end of the study. The health check warns eight weeks before captures would stop; the lasting fix, compressed raw payloads or a bigger disk, is due by 8 February 2027, before registration ([P-020](docs/problems/P-020-the-disk-would-fill-before-the-study-ends.md), [D-020](docs/decisions/D-020-measure-disk-headroom-and-stop-runs-before-the-disk-is-full.md)).
- An always-on host. The schedule runs on a Mac and misses a month's forecasts if the Mac sleeps through the whole scoring window; the health check now reports such a miss ([D-009](docs/decisions/D-009-schedule-on-the-mac-for-now.md)). A schedule that stops altogether shows only when the health check is run by hand; an external heartbeat would come with that host ([P-015](docs/problems/P-015-a-stopped-schedule-left-no-trace.md)).
- Gate B write-ups before registration, which fits between 8 and 27 February 2027 for a first origin of 1 March: the leakage audit and the readiness decision, against the standards in [D-018](docs/decisions/D-018-study-reporting-standards.md). The [related-work review](docs/RELATED_WORK.md) ends with three open questions for the owner, on inspector variation, forecast quality by group, and what the feed cannot show.
- Version 1 documents: technical report, model cards, operations guide, accessibility check and a scripted demo.
- Step 11: independent verification.

The full history of the project is in [CHANGELOG.md](CHANGELOG.md), its problems in [docs/problems/](docs/problems/) and its decisions in [docs/decisions/](docs/decisions/).

Prospective outcomes for an origin mature about seven months after it, so no prospective result exists yet.
