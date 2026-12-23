# Implementation contracts

Exact names, formats and rules for the Public Health Inspection Intelligence Platform. The [system design](../SYSTEM_DESIGN.md) explains the reasons. This file fixes the details that code, tests and the reference checker must share. When a name here differs from older prose, this file wins and the prose should be corrected.

[Conventions](#1-conventions) · [Workspace](#2-workspace-layout) · [Commands](#3-commands) · [Input manifests](#4-input-manifests) · [Source acceptance](#5-source-acceptance) · [Receipts](#6-run-and-source-receipts) · [Identity and history](#7-identity-and-history) · [Releases](#8-releases-and-pointers) · [Reports](#9-private-tables-and-reports) · [Research files](#10-research-files) · [Labels](#11-labels-and-adjudication-evidence) · [Public bundle](#12-public-bundle) · [Disclosure](#13-disclosure-rules) · [Approvals](#14-approvals) · [Backup and restore](#15-backup-and-restore) · [Test hooks](#16-test-hooks) · [Acceptance](#17-acceptance-commands) · [Historical analysis](#18-historical-analysis) · [Health](#19-health)

## 1. Conventions

| Item | Rule |
| --- | --- |
| Text files | UTF-8 without BOM, `\n` line endings and a trailing newline. |
| JSON files | Sorted keys and a two-space indent. Values hashed for an identifier use canonical JSON: sorted keys, separators `(",", ":")`, `ensure_ascii=False`, UTF-8. |
| CSV written by the platform | Header row, comma delimiter, `"` quoting only when needed, `\n` terminator, empty field for null, no BOM. |
| Timestamps | UTC instants written as `YYYY-MM-DDTHH:MM:SSZ`. |
| Dates | Civil dates written as `YYYY-MM-DD` in `America/New_York`. Event dates, origin dates and horizons are civil dates. |
| Digests | Lowercase hexadecimal SHA-256, 64 characters. |
| Release IDs | The first 32 hexadecimal characters of the SHA-256 of an identity envelope (sections 8 and 12). |
| Snapshot IDs | Lowercase UUID strings. Fixtures use the IDs written in their manifests; live captures use `uuid4`. |
| Numbers in reports | Score sums with two decimals (`1920.00`), means with four (`96.0000`), research metrics rounded half-even to six decimals. The checker compares counts, IDs and text exactly and other numbers with an absolute tolerance of `1e-6`. |

## 2. Workspace layout

Everything below lives under `--workspace PATH`. In the repository, put workspaces under `.local/`, which the root `.gitignore` ignores. Only the worker writes; the dashboard mounts `public/` read-only.

```text
private/
  catalog.duckdb                                 control, silver and history tables
  locks/writer.lock                              exclusive advisory lock (fcntl.flock)
  raw/sha256/<h0h1>/<sha256>.csv                 accepted payload bytes; <h0h1> = first two hex characters
  receipts/<run_id>/run.json                     run receipt (section 6)
  receipts/<run_id>/sources/<source>.json        one per manifest member or live source attempt
  receipts/<run_id>/rejected/<source>.csv        bytes of a rejected payload, kept for diagnosis
  receipts/<run_id>/restore.json                 restore checks (section 15)
  receipts/<run_id>/approval.json                the exact approval file the run was given (section 14)
  staging/<run_id>/                              work files of one run; removed once its release is installed
  releases/<data_release_id>/                    immutable private release (section 8)
  releases/.failed/<data_release_id>-<run_id>/   installed release that failed verification
  current.json                                   private pointer
  candidates/<public_release_id>/                staged public bundle awaiting an approval (section 12)
  source_contract.json                           Step 5 decisions that override the live defaults (section 5)
  research/<protocol_id>/                        section 10
  models/<model_version>/                        section 10
  analysis/<protocol_id>/<data_release_id>/      historical analysis (section 18)
  ledger/public_exposure.csv                     section 13
  ledger/contributions/<public_release_id>.parquet
  cycle_runs.jsonl                               one line per scheduled cycle run (section 19)
public/
  releases/<public_release_id>/                  immutable public bundle (section 12)
  current.json                                   public pointer and the dashboard's only selector
  status.json                                    sanitized freshness status
```

The three source names are `inspections`, `violations` and `inventory` everywhere: manifests, receipts, file names and tables.

## 3. Commands

Every command takes `--workspace PATH`. Arguments other than `--input-manifest`, `--protocol`, `--approval`, `--to` and `--from` must resolve inside the workspace; reject traversal and symbolic links that leave it.

| Command | Lock | Behaviour |
| --- | --- | --- |
| `run --profile fixture [--input-manifest PATH]` | writer | Synthetic inputs, no network. The clock is `WAKE_CLOCK` (section 16) or else the latest `received_at_utc` in the manifest. The default manifest is `tests/fixtures/demo/input_manifest.json`. From Step 9 it also builds a public candidate and publishes it with a generated fixture approval. |
| `run --profile replay --input-manifest PATH` | writer | Pinned inputs, no network. Builds a private release and, from Step 9, stages a public candidate. Never publishes. |
| `run --profile live` | writer | One bounded three-source capture (section 5), then the replay build path. Writes the capture's `input_manifest.json` into its receipt directory, with `file` paths that point into the raw store, so the capture can be replayed. Never publishes. |
| `publish --candidate ID --approval PATH` | writer | Promotes a staged public candidate (section 12). |
| `rollback --channel public --release ID --approval PATH` | writer | Repoints `public/current.json` to an earlier bundle after re-running the disclosure checks against the ledger. |
| `verify --release ID --channel private\|public` | writer | Re-hashes every file listed in the release manifest and repeats its structural checks. Writes a receipt; exit 0 or 4. |
| `dashboard` | none | Reads `public/` only. |
| `research register --protocol PATH --approval PATH` | writer | Freezes a protocol: copies it and records its SHA-256 under `research/<protocol_id>/`. Refuses unless the approval's `evidence` names `prospective_from`, both model versions approved for shadow scoring (exit 2 `NO_FIRST_ORIGIN` or `NO_REGISTERED_MODELS`, exit 4 `MODEL_NOT_APPROVED`), `prospective_from` is the next origin and no scoring window is open (exit 3 `FIRST_ORIGIN_NOT_NEXT`, `SCORING_WINDOW_OPEN`), a workspace with live captures has 8 consecutive weekly ones as section 19 counts them (exit 3 `TOO_FEW_WEEKLY_CAPTURES`), and an `observed_as_of` protocol has visit history (exit 3 `NO_VISIT_HISTORY`). A workspace without live captures registers only to rehearse. |
| `research features --protocol PATH --origin DATE` | writer | Writes eligibility, features and feature provenance for one origin. No scoring. |
| `research score --protocol PATH --origin DATE` | writer | Features plus both registered models' predictions, sealed in one batch. Returns the existing receipt (exit 0) when a sealed batch exists for that protocol, origin and model pair; discards an unsealed partial batch. |
| `research label --protocol PATH --origin DATE` | writer | Labels at the protocol's evidence cutoff (section 11). Before the cutoff it exits 3 with `LABEL_NOT_MATURE`. |
| `research evaluate --protocol PATH` | writer | Development splits, comparators, candidates, calibration and metrics (section 10). |
| `analysis --protocol PATH [--release ID]` | writer | The historical analysis of a private release, the current one by default (section 18). |
| `health [--protocol-id ID] [--json]` | none (read-only) | Measures the workspace's runs and lists its problems (section 19). Exits 1 when it finds a problem. |
| `cycle [--protocol-id ID]` | none; each step takes the writer lock | One scheduled cycle (below). Calls the other commands as child processes, so every step keeps its own lock, receipt and exit code, and exits with the worst code of the steps it started. |
| `backup --to DIR` | writer | Section 15. |
| `restore --from DIR` | writer of the new workspace | Section 15. Here `--workspace` names the new workspace, which must not exist or must be empty. |

Before Step 3 exists, every `run` only records sources. From Step 3 on it builds private releases.

Take the writer lock with `fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)` on `private/locks/writer.lock`. If another process holds it, write a `SKIPPED_BUSY` receipt and exit 75 without waiting.

Exit codes: `0` completed or no change; `1` `health` found a problem; `2` invalid arguments, configuration or target; `3` source, quality or maturity rejection; `4` integrity, resource or publication failure; `70` test failpoint fired (section 16); `75` writer lock busy. A command that reaches its workspace writes a receipt, including exits 3, 4 and 75. An exit 2 may happen before any receipt exists.

`run` stops before it captures or builds anything when the disk that holds the workspace has less than 2 GB free: exit 4, `RESOURCE_LIMIT`. The health check warns eight weekly captures before that (section 19). Other commands are not stopped: sealing writes little and must not miss its scoring window, and `backup` writes to its own target.

Scheduling: one weekly `run --profile live` (initial slot Wednesday 03:17 local). Each monthly `research score` runs in the scoring window `[origin_utc − 24 h, origin_utc − 15 min)` and retries every 10 minutes after exit 75. No refresh starts inside a scoring window. `research label` runs after the evidence cutoff.

`cycle`, run once or twice a day, implements this schedule. It starts `run --profile live` when the newest live receipt with exit 0 started at least 6 days 12 hours earlier, and also when the next scoring window opens within 36 hours and that capture is at least 20 hours old, but never inside a scoring window. When `private/research/<protocol_id>/registration.json` exists, it runs `research score` with the frozen `protocol.toml` inside the upcoming origin's window unless the origin is already sealed, retrying up to six times, 10 minutes apart, after exit 75. It runs `research label` for each sealed origin past its evidence cutoff that has no `labels.parquet`. The upcoming origin is the first day of the month after the current date in the protocol's time zone.

## 4. Input manifests

Fixture, replay and acceptance inputs use `input_manifest.json` schema version 2.

```json
{
  "data_class": "synthetic",
  "key_modes": {"inspections": "object_id", "inventory": "facility_id", "violations": "object_id"},
  "policy_versions": {"contract": "sources-1", "history": "history-1", "quality": "quality-1", "transform": "transform-1"},
  "schema_version": 2,
  "snapshot_sets": [
    {
      "members": [
        {
          "bytes": 1534,
          "corroboration": {"count_after": 30, "count_before": 30, "method": "declared_count"},
          "file": "inspections.csv",
          "payload_sha256": "c54a3e5a5ea15dbac42a5ac687bd58dde9d9f4c62351a681a97e045793df6d11",
          "received_at_utc": "2024-02-05T12:00:00Z",
          "snapshot_id": "00000000-0000-0000-0000-000000000001",
          "source": "inspections"
        }
      ],
      "pull_id": "demo-2024-02-05"
    }
  ]
}
```

| Field | Rule |
| --- | --- |
| `data_class` | `synthetic` for fixtures, `archived` for the earlier prototype's or other older bytes, `observed` for the platform's own captures. |
| `key_modes` | `object_id`, `natural_key` or `snapshot_local` for `inspections` and `violations`; `facility_id` for `inventory` (section 7). |
| `snapshot_sets` | In observed order. Each set has exactly one member per source. |
| `file` | Relative to the manifest's directory. |
| `corroboration.method` | `declared_count` (fixtures and replays of corroborated captures), `arcgis_layer_count` (live) or `none`. Counts are null for `none`. |
| `key_modes` in a replay | May differ from the original capture's. After a key-mode decision (section 7), replay the stored captures in order with the promoted mode to build history. |

## 5. Source acceptance

Each member passes these checks in order. The first failure sets the member's `reason_code`, and the run ends `REJECTED` with exit 3. Accepted members of a rejected set keep their receipts and raw bytes as observations, but no release is built from the set.

| Order | Reason code | Check |
| --- | --- | --- |
| 1 | `MANIFEST_PAYLOAD_MISSING` | The payload file exists. |
| 2 | `MANIFEST_HASH_MISMATCH` | The bytes hash to `payload_sha256` and their length equals `bytes`. |
| 3 | `SOURCE_BYTE_LIMIT` | At most 512 MiB per member and 1 GiB per set. |
| 4 | `CSV_ENCODING` | Valid UTF-8 after an optional BOM. |
| 5 | `CSV_MISSING_TERMINATOR` | A non-empty payload ends with `\n`. Step 5 confirms that the live files do; record the result in the source contract. |
| 6 | `CSV_PARSE` | `csv.reader(strict=True)` over the decoded text, opened with `newline=""`, raises nothing. An unclosed quote fails here. |
| 7 | `CSV_HEADER_DUPLICATE` | No two header names are equal after canonicalization (lowercase, non-alphanumerics removed). |
| 8 | `CSV_HEADER_MISSING_REQUIRED` | Required canonical names exist. Inspections: `objectid`, `hsisid`, `date`, `score`, `type`. Violations: `objectid`, `hsisid`, `inspectdate`, `violationcode`. Inventory: `objectid`, `hsisid`, `facilitytype`. |
| 9 | `CSV_ROW_WIDTH` | Every record has the header's width. |
| 10 | `CSV_EMPTY` | At least one record. |
| 11 | `COMPLETENESS_SOURCE_CHANGED_DURING_PULL` | With a count method, `count_before == count_after`. |
| 12 | `COMPLETENESS_COUNT_MISMATCH` | With a count method, the parsed record count equals `count_before`. |
| 13 | `LOAD_COUNT_MISMATCH` | The rows DuckDB loads equal the strict-parse count. This runs on every member at run time, not only in tests. Load with a pinned dialect: `read_csv(path, header=true, delim=',', quote='"', escape='"', auto_detect=false, all_varchar=true, parallel=false, columns={...})`. DuckDB 1.5.5 and 2.0.1 silently drop a final record with an unclosed quote under a pinned dialect, so the count comparison is what catches it there. |

An accepted member is `CORROBORATED` when a count method passed checks 11 and 12, otherwise `STRUCTURAL_ONLY`. A `STRUCTURAL_ONLY` member can feed a descriptive release that shows warning `STRUCTURAL_ONLY_INPUT`. It never records an absence (section 7), never confirms a removal and never counts as a coverage capture for labels (section 11).

Live corroboration (`arcgis_layer_count`): query the feature layer behind each catalog item with `where=1=1&returnCountOnly=true&f=json` immediately before and after the pull and store both counts. Step 5 evidence from the first live capture (22 December 2026): the Hub CSV exports did not match their layers (81,528 inspection rows against a layer count of 83,080, 315,059 violation rows against 318,195, 4,192 restaurants against 4,191); the inspection and violation export counts are the ones the archive's preflight recorded. The inspection export is a stale extract: its last event date is 14 September 2026, every one of its rows appears in the layer under the same OBJECTID, and the layer holds 1,552 more rows, with events through 18 December 2026. In the restaurant export, 3,006 OBJECTIDs name a different facility than the same OBJECTID in the layer. The live capture therefore pages the layer itself (`capture_mode = "layer_query"`): one `returnIdsOnly` list, OBJECTID ranges of at most `maxRecordCount` rows, attributes in the layer's field order. Date fields are written as wall time in the layer's declared `dateFieldsTimeReference`; the county's layers declare Eastern Standard Time without daylight saving, and every stored value is 05:00 UTC, so each date arrives as `YYYY/MM/DD 00:00:00+00`, and a value that is not a local midnight keeps its time and is quarantined. Each live run records what the layers declared in `live_capture.json` in its receipt folder. A workspace's `private/source_contract.json` overrides any part of the source contract.

Row parsing for accepted members:

| Field | Rule |
| --- | --- |
| Facility ID | `HSISID` as text, trimmed, leading zeros kept. A trailing `.0` is stripped only when the source contract sets `strip_decimal_zero = true` after a collision test. Empty gives `MISSING_FACILITY_ID`. |
| Record ID | `OBJECTID` as text, trimmed. Empty gives `MISSING_RECORD_ID`. |
| Event date | The whole value matches `YYYY-MM-DD`, `YYYY/MM/DD` or `YYYY/MM/DD 00:00:00+00`. The civil date is the date part, with no time-zone conversion. Any other form or an impossible date gives `INVALID_EVENT_DATE`. |
| Score | Blank gives null with `score_status = BLANK`. A decimal with at most two fraction digits in [0, 100] gives `SCORED`; zero adds warning `ZERO_SCORE`. Anything else gives `score_status = INVALID` and disposition `QUARANTINED` with reason `INVALID_SCORE`. The visit still enters history (section 7) so a label can be marked unresolved. |
| Visit type | Keep the raw `TYPE`. Canonical mapping, provisional until Step 5 confirms the full vocabulary: `1 - INSPECTION` → `ROUTINE`, `2 - RE-INSPECTION` → `FOLLOW_UP`, other non-blank → `OTHER`, blank → `UNKNOWN`. |
| Violation code | A blank `VIOLATIONCODE` gives a null code with `code_status = MISSING_CODE`. `QUESTIONNO` is never used as a code. |
| Violation detail | Optional columns; a missing column reads as blank. `QUESTIONNO` gives `form_item` when it is one to three ASCII digits, else null. `SHORTDESC` gives `item_text` with runs of whitespace collapsed (blank → null). `VIOLATIONTYPE` gives `outcome_code`, upper-cased (blank → null). `POINTVALUE` gives `points` when it is a decimal with at most three integer and two fraction digits, else null. None of them quarantines a row. |

Item numbers on the state inspection form. Measured on the live capture of 22 December 2026: violation rows dated before 1 October 2021 use a 54-item form (foodborne illness risk factors and interventions on items 1–27, good retail practices on 28–54), and rows from that day a 56-item form (risk factors 1–29, good retail 30–56). Within each form every item number carries exactly one description, and no description crosses the date. The 56-item form inserted item 2 (certified food protection manager) and item 5 (procedures for vomiting and diarrheal events); every other item moved down by one or two places, so item 47 means "non-food-contact surfaces clean" before the change and "equipment, food and non-food-contact surfaces approved, cleanable, properly designed, constructed and used" after it. An item number is therefore only comparable within one form. `FORM_SWITCH` and `FORMS` in `public.py` hold these facts, and the public views carry the form's name (section 12).

Violation retention. Measured on the capture of 22 December 2026: every violation row in the layer belongs to a facility in the current inventory, while the inspections layer keeps the visits of facilities that have left it. The county's Hub download (an extract taken by 14 September 2026, byte-identical to the earlier prototype's source) holds 1,554 rows dated 2024–2025 for 112 facilities that have no violation row in the layer and are missing from the inventory; 364 rows dated 2024–2025 are in the layer only. A facility's violation records therefore leave the violations layer when the facility leaves the inventory, and violation measures across years must be counted over listed facilities. Violation `OBJECTID`s are renumbered between the two: 55,224 of the 55,252 shared values name another facility. `docs/implementation/explain_violation_gap.py` repeats the comparison from the two files.

Row dispositions: `ACCEPTED`; `DUPLICATE` (an identical canonical row under the same key, where the lowest ordinal wins); `QUARANTINED` (the reasons above, or `CONFLICTING_KEY` when different rows share a key in one snapshot, which quarantines all of them); `OUT_OF_SCOPE` (outside a scoped build's dates; unused in v1). For each source, `parsed = accepted + duplicate + quarantined + out_of_scope`.

## 6. Run and source receipts

A run writes `run.json` with `status = STARTED` as soon as it holds the lock, then replaces it atomically (temporary file, `os.replace`) when it ends. A busy run writes its receipt directly with `SKIPPED_BUSY`. A crashed run's receipt stays `STARTED`, and the next lock holder records what it repaired.

| `run.json` field | Meaning |
| --- | --- |
| `schema_version` | `1` |
| `run_id` | UUID |
| `run_seq` | +1 for each lock-holding run in the workspace; null for `SKIPPED_BUSY` |
| `command`, `profile` | For example `run` and `fixture` |
| `input_manifest_sha256` | SHA-256 of the manifest file used, or null for live |
| `started_at_utc`, `ended_at_utc` | Ended is null while `STARTED` |
| `clock_source` | `env` when `WAKE_CLOCK` was used, else `system` |
| `status` | `STARTED`, `COMPLETED`, `NO_CHANGE`, `REJECTED`, `FAILED` or `SKIPPED_BUSY` |
| `exit_code` | Null while `STARTED` |
| `reason_code` | Null or the first failing reason |
| `failpoint` | Null or the armed failpoint (section 16) |
| `snapshot_ids` | Accepted snapshot IDs used by the run, in manifest order |
| `new_observations` | Snapshots first recorded by this run |
| `content_set_digest` | Section 7, or null |
| `history_position_max` | After this run; 0 before history exists |
| `data_release_id` | The release this run installed or confirmed as current, or null |
| `private_pointer_before`, `private_pointer_after` | Release IDs or null |
| `public_pointer_before`, `public_pointer_after` | Public release IDs or null |
| `recovered_runs` | List of `{"action": ..., "run_id": ...}` with actions `DISCARDED_STAGING`, `REUSED_INSTALLED_RELEASE`, `QUARANTINED_RELEASE` or `COMPLETED_READINESS`. `run_id` names the crashed run: the owner of the staging folder, the pointer's `updated_by_run_id` for `COMPLETED_READINESS`, or the installed release manifest's `built_by_run_id` for the two release actions |
| `warnings` | List of codes such as `STRUCTURAL_ONLY_INPUT` or `ZERO_SCORE` |
| `code_revision`, `config_digest` | Text |

`COMPLETED` means the run's work finished: sources recorded before Step 3, a release installed or reused from Step 3 on. `NO_CHANGE` means the accepted set's `content_set_digest` equals the current private release's, and `silver.visit_version` has no row with a `history_position` above that release's `history_position_max`. Before any release exists, compare with the previous accepted set. A `NO_CHANGE` run still records its observations and their history position, and its `data_release_id` is the current release.

`sources/<source>.json` fields: `schema_version`, `run_id`, `source`, `attempt`, `status` (`ACCEPTED` or `REJECTED`), `reason_code`, `snapshot_id`, `pull_id`, `payload_sha256`, `bytes`, `parsed_rows`, `loaded_rows`, `count_before`, `count_after`, `completeness_level` (`CORROBORATED`, `STRUCTURAL_ONLY` or null), `received_at_utc`, `accepted_at_utc`, `raw_path` (workspace-relative, null when rejected) and `new_observation`.

## 7. Identity and history

| Identifier | Derivation |
| --- | --- |
| `facility_id` | The normalized `HSISID` (section 5). |
| `visit_key` | `inspections:oid:<OBJECTID>` in `object_id` mode; `inspections:nk:<facility_id>\|<event_date>\|<visit_type>` in `natural_key` mode; `inspections:row:<snapshot_id>:<ordinal>` in `snapshot_local` mode. Never null. |
| `inspection_id`, `violation_id` | Gold fact keys within one release: the event's key in its source's key mode (`violations:oid:<OBJECTID>`, and so on). |
| `snapshot_set_id` | SHA-256 of canonical JSON `[[source, snapshot_id, payload_sha256], ...]` sorted by source. |
| `content_set_digest` | SHA-256 of canonical JSON `[[source, payload_sha256], ...]` sorted by source. It ignores snapshot IDs and times. |
| `history_position` | +1 for each applied snapshot set (one `control.history_apply` row), starting at 1. Re-applying an applied set adds nothing. |

Key-mode promotion happens in Step 5. Every source starts in `snapshot_local`. Promote `inspections` to `object_id` after at least four consecutive `CORROBORATED` weekly captures spanning at least 21 days in which:

1. `OBJECTID` is unique in every capture;
2. no `OBJECTID` changes `facility_id`;
3. at least 99.9% of the `OBJECTID`s present in consecutive captures keep their event date;
4. no `OBJECTID` returns after an absence with a different facility or date.

Otherwise, try `natural_key`: promote it when at least 99.9% of rows have a unique `(facility_id, event_date, visit_type)` in every capture, and treat duplicated natural keys as `AMBIGUOUS`. Record the decision and its evidence in the source contract. Without either mode, prospective research is not ready.

### Version history

`silver.visit_version` in the catalog is copied into every private release as `history/visit_version.parquet`. It holds one row per meaningful change of one inspection visit. Only `object_id` and `natural_key` modes produce rows.

| Column | Type | Rule |
| --- | --- | --- |
| `visit_key` | VARCHAR NOT NULL | Above |
| `version_seq` | INTEGER | 1, 2, … per `visit_key` |
| `history_position` | BIGINT | The apply that produced the row |
| `snapshot_id` | VARCHAR | The inspections snapshot that produced the row |
| `received_at_utc` | TIMESTAMPTZ | That snapshot's receipt time |
| `change_kind` | VARCHAR | `ADDED`, `CORRECTED`, `ABSENT`, `RETURNED` or `KEY_REASSIGNED` |
| `state` | VARCHAR | `PRESENT` for `ADDED`, `CORRECTED` and `RETURNED`; `ABSENT`; `AMBIGUOUS` for `KEY_REASSIGNED` |
| `facility_id`, `event_date`, `visit_type_raw`, `visit_type` | VARCHAR, DATE | `ABSENT` rows repeat the last `PRESENT` values; `AMBIGUOUS` rows carry the new row's values |
| `score` | DECIMAL(5,2) | Null unless `score_status = SCORED` |
| `score_status` | VARCHAR | `SCORED`, `BLANK` or `INVALID` |
| `row_fingerprint` | VARCHAR | SHA-256 of canonical JSON `[facility_id, event_date, visit_type_raw, score_text]` |

For each applied inspections snapshot, compare every key with its latest version:

- a key never seen before → `ADDED`;
- the same key and `facility_id` with a different fingerprint → `CORRECTED`;
- the same key with a different `facility_id` → `KEY_REASSIGNED`; from then on the key is frozen as `AMBIGUOUS` and gets no further rows;
- a key whose latest state is `PRESENT`, missing from a `CORROBORATED` snapshot → `ABSENT` (a `STRUCTURAL_ONLY` snapshot records no absences);
- a key whose latest state is `ABSENT`, present again → `RETURNED` with the returned values;
- anything unchanged → no row.

A version becomes available when the first ready private release covering its history position becomes ready:

```sql
CREATE VIEW admissible_visit_versions AS
SELECT v.*,
       (SELECT min(r.ready_at_utc)
          FROM control.release r
         WHERE r.ready_at_utc IS NOT NULL
           AND r.history_position_max >= v.history_position) AS ready_at_utc
FROM silver.visit_version v;
```

Development data without history uses the `event_order_only` view: one row per latest-snapshot inspection with `visit_key = inspections:row:<snapshot_id>:<ordinal>`, `version_seq = 1`, `history_position = 0` and `ready_at_utc` = local midnight of `event_date + assumed_lag_days`.

## 8. Releases and pointers

A run builds a new private release only when its accepted set's `content_set_digest` differs from the current release's or history gained version rows. Otherwise the run is `NO_CHANGE` and the pointer stays.

`data_release_id` is the first 32 hexadecimal characters of the SHA-256 of canonical JSON `{"code_revision", "content_set_digest", "history_digest", "history_position_max", "policy_versions", "release_schema": 1}`. `history_digest` is the SHA-256 of canonical JSON `[[history_position, snapshot_set_id], ...]` for every apply up to `history_position_max`.

```text
private/releases/<data_release_id>/
  manifest.json                    identity fields, inputs, parent_release_id, built_by_run_id, files {path: sha256}
  tables/<table>.parquet           section 9
  history/visit_version.parquet    section 7
  reports/<report>.csv             section 9
  ready.json                       written after the pointer swap; not listed in files
```

Install and recovery:

1. Write the candidate under `private/staging/<run_id>/release/` and fsync its files and directories.
2. If `releases/<id>/` exists, verify it by re-hashing every listed file. If it is valid, reuse it and discard staging (`REUSED_INSTALLED_RELEASE`). If it is invalid, rename it to `releases/.failed/<id>-<run_id>/`, using the current run's ID (`QUARANTINED_RELEASE`), and continue.
3. Rename `staging/<run_id>/release/` to `releases/<id>/`, fsync `releases/`, remove `staging/<run_id>/`, and verify again in place.
4. Swap `private/current.json`: write a temporary file in the same directory, fsync it, `os.replace` it, fsync the directory.
5. Write `ready.json` the same way as `{"data_release_id", "observed_by_run_id", "ready_at_utc", "repaired": false}` and set `control.release.ready_at_utc`.

When a run takes the lock it first scans receipts still `STARTED`. If `staging/<run_id>/` of such a run exists, it is removed (`DISCARDED_STAGING`). A current release without `ready.json` gets one with the current clock and `"repaired": true` (`COMPLETED_READINESS`). An installed release that is not current is handled by step 2 of the next build.

`private/current.json` holds `{"data_release_id", "generation", "manifest_sha256", "schema_version": 1, "updated_at_utc", "updated_by_run_id"}`.

Release states (`control.release.state`): `INSTALLED`, `READY`, `SUPERSEDED`, `FAILED`, `WITHDRAWN`. Public bundle states (`control.public_release.state`): `CANDIDATE`, `ACTIVE`, `SUPERSEDED`, `ROLLED_BACK`, `WITHDRAWN`.

Retention never removes the current or previous release of either channel, a release pinned by a registered protocol, or anything listed in the latest verified backup. Other releases and staging may expire under the retention policy.

## 9. Private tables and reports

Tables in `private/releases/<id>/tables/`:

| Table | Key | Columns |
| --- | --- | --- |
| `fact_inspection` | `inspection_id` | `visit_key, facility_id, inspection_date, visit_type_raw, visit_type, score, score_status, identity_status (VERIFIED_KEY, NATURAL_KEY, SNAPSHOT_LOCAL, AMBIGUOUS), snapshot_id, source_row_ordinal` |
| `fact_violation` | `violation_id` | `facility_id, violation_date, violation_code, code_status (KNOWN, MISSING_CODE), severity, observation_type, cdc_risk_factor, form_item, item_text, outcome_code, points, snapshot_id, source_row_ordinal`. Releases built before ClearPlate 0.2 lack the four detail columns |
| `dim_facility` | `facility_id` | `identity_status, in_latest_inventory`. One row per `facility_id` seen in any accepted source of the release |
| `facility_inventory` | `(facility_id, snapshot_id)` | `facility_type, inventory_as_of_utc` |
| `dim_date`, `dim_visit_type`, `dim_violation_code` | day, type or code | Continuous calendar; `UNKNOWN` members allowed |
| `row_disposition` | `(snapshot_id, source_row_ordinal)` | `source, disposition, reason_code, record_key` |

Facts come from the latest accepted snapshot of each source. Quarantined rows stay out of facts but remain in `row_disposition`.

Reports in `private/releases/<id>/reports/`:

| File | Columns | Rows |
| --- | --- | --- |
| `inspection_monthly.csv` | `month, visit_type, recorded_visits, scored_visits, unscored_visits, score_sum, mean_score, distinct_facilities, coverage_status` | One per month for `ALL` and for each canonical visit type with records. `mean_score` is empty when nothing is scored. |
| `source_reconciliation.csv` | `source, snapshot_id, parsed_rows, accepted_rows, duplicate_rows, quarantined_rows, out_of_scope_rows, completeness_level` | One per source |
| `violation_code_coverage.csv` | `month, violation_rows, known_code_rows, missing_code_rows` | One per month |
| `coverage_month.csv` | `source, event_month, snapshot_id, observed_records, distinct_facilities, status` | One per event month of `inspections` and of `violations` |
| `facility_month_activity.csv` (restricted) | `facility_id, month, recorded_visits, violation_rows` | Each fact aggregated to facility-month separately, then joined |

Coverage status of a source's event month in a snapshot: `PARTIAL` for the local month that contains `received_at_utc` and for the feed's first month; `GAP` for a month with no records between the first and last observed months; `OBSERVED` for other months with records. Months outside that span are not listed.

## 10. Research files

A protocol file is TOML and is frozen by `research register`:

```toml
protocol_id = "wake-next-routine-v1"
timezone = "America/New_York"
origin_rule = "monthly_first"
scoring_lead_minutes = 15          # seal at least this long before origin_utc
horizon_days = 180                 # event dates origin_date .. origin_date + 179
grace_days = 28
threshold_below = 96
material_gap_days = 14
returning_lookback_months = 24
routine_types = ["ROUTINE"]
covered_facility_types = []        # from the Step 5 coverage ledger; empty means every type with inspection rows
evidence_mode = "observed_as_of"   # or "event_order_only"
assumed_lag_days = 14              # event_order_only only; replace with the Step 5 p90 publication delay
feature_spec = "features-v1"
label_version = "labels-v1"
review_capacity_fraction = 0.05
bootstrap_replicates = 2000
bootstrap_seed = 20270101
logit_clip = 1e-6
```

Files under `private/research/<protocol_id>/`:

| File | Key | Columns or content |
| --- | --- | --- |
| `protocol.toml`, `registration.json` | — | Frozen copy; `protocol_sha256, registered_at_utc, approval_id, candidate_model_version, baseline_model_version, prospective_from`, and the evidence it was registered on: `weekly_live_captures, visit_history_rows` |
| `origins/<origin_date>/eligibility.parquet` | `(origin_date, facility_id)` | `protocol_id, cohort (RETURNING, COLD_START), eligible, eligibility_reason (ELIGIBLE, NO_SCORED_ROUTINE_IN_LOOKBACK, CONFIRMED_EXIT, AMBIGUOUS_IDENTITY, TYPE_NOT_COVERED), input_release_id, pinned_history_position, evidence_mode, scoring_started_at_utc` |
| `origins/<origin_date>/features.parquet` | same | `feature_spec, last_routine_score, days_since_routine, mean_score_365d, min_score_365d, sd_score_365d, scored_routine_365d, routine_visits_365d, followup_visits_365d, score_trend, origin_month, available_history_days, earliest_contributing_date, latest_contributing_date, latest_contributing_ready_at_utc` |
| `origins/<origin_date>/feature_provenance.parquet` | `(origin_date, facility_id, visit_key)` | `version_seq, history_position, ready_at_utc, feature_family` |
| `origins/<origin_date>/predictions.parquet` | `(origin_date, facility_id, model_version)` | `protocol_id, model_role (CANDIDATE, BASELINE), probability, scored_at_utc, feature_set_sha256, model_artifact_sha256, input_release_id, score_status (SCORED, MISSING_FEATURES)` |
| `origins/<origin_date>/score_receipt.json` | — | `sealed_at_utc, predictions_sha256, eligible_rows, scored_rows, models` |
| `origins/<origin_date>/labels.parquet` | `(origin_date, facility_id, label_version)` | Section 11 |
| `adjudication/<record_id>.json` | — | Section 11 |
| `splits/<split_id>.json` | — | `folds: [{fold, fit_date, train_origins, calibration_origins, eval_origins}], test_origins` |
| `evaluations/<evaluation_id>/metrics.json` | — | Brier, skill, intervals, calibration, average precision, capacity metrics and counts |

In `observed_as_of` mode, `research features` and `research score` exit 3 with `NO_VISIT_HISTORY` when no admissible visit version exists at or below the pinned history position, which is the case while inspections are in `snapshot_local` key mode (section 7). Nothing is written for the origin.

Origin clock: `origin_utc` is local midnight at the start of `origin_date`, converted to UTC. `research score` starts no earlier than `origin_utc − 24 h`, pins the latest release with `ready_at_utc < scoring_started_at_utc`, and seals before `origin_utc − scoring_lead_minutes`. Features use versions with `event_date < origin_date`. The outcome window starts on `origin_date`, so every visit falls on exactly one side.

As-of selection, run in a UTC session (parameters: origin date and the pinned release's `history_position_max`):

```sql
WITH latest AS (
  SELECT v.*,
         row_number() OVER (PARTITION BY v.visit_key ORDER BY v.version_seq DESC) AS rn
  FROM admissible_visit_versions v
  WHERE v.history_position <= $pinned_history_position
)
SELECT *
FROM latest
WHERE rn = 1
  AND state = 'PRESENT'
  AND event_date < $origin_date;
```

Rank each `visit_key` before filtering facility, state or date, so that a correction can never bring back an older version.

Splits: `fit_date` is the fold's first evaluation origin. Training and calibration rows need `evidence_cutoff_utc <= fit_date` at local midnight. With the default protocol that is a gap of at least 208 days between the last training origin and the first evaluation origin. No `target_visit_key` may appear on both sides of a split.

Model registry `models/<model_version>/registry.json`: an append-only list of `{"at_utc", "by", "evidence", "reason", "scope", "state"}` with states `experimental`, `validated`, `rejected` and `retired`. A separate `shadow_scoring` approval entry is what permits `research score`.

## 11. Labels and adjudication evidence

Statuses in `labels.parquet`: `OBSERVED` (label 0 or 1), `NO_OBSERVED_VISIT`, `CONFIRMED_EXIT`, `COVERAGE_GAP`, `UNRESOLVED_ORDER`, `UNRESOLVED_IDENTITY`, `UNRESOLVED_WITHDRAWAL` and `UNRESOLVED_SCORE`. Readiness reports also count `OPEN_HORIZON` for origins that have not matured; `research label` never writes it.

`labels.parquet` columns: `protocol_id, origin_date, facility_id, label_version, status, label, target_visit_key, target_event_date, target_score, horizon_start, horizon_end, evidence_cutoff_utc, evidence_record_ids, adjudication_rule_version, labelled_at_utc`.

Windows: `horizon_start = origin_date`; `horizon_end = origin_date + (horizon_days − 1)`; `evidence_cutoff_utc` is local midnight at the start of `horizon_end + grace_days + 1 day`, in UTC. A version counts only if received strictly before the cutoff, and an evidence record only if recorded strictly before it. Later evidence goes into a later label vintage for sensitivity analysis.

Rules, in order, for one eligible facility and origin:

1. **Coverage.** A material gap gives `COVERAGE_GAP`. A gap is material when more than `material_gap_days` pass without a `CORROBORATED` inspections capture inside `[origin_utc, evidence_cutoff_utc)`, counting from `origin_utc` to the first capture and from the last capture to the cutoff.
2. **Candidates.** The pool is every visit with at least one visible version for this facility. Take each visit's latest visible version. A candidate's latest version has `event_date` in the horizon and `visit_type` in `routine_types`, and the visit has no `VOID_EVENT_VERIFIED` record.
3. **Exit.** A `CONFIRMED_EXIT` record with `exit_date` on or before `horizon_end` and before the earliest candidate's date (or with no candidates) gives `CONFIRMED_EXIT`.
4. **No visit.** No candidates gives `NO_OBSERVED_VISIT`.
5. **Order.** Two or more candidates on the earliest date give `UNRESOLVED_ORDER`.
6. **Identity.** An earliest candidate in state `AMBIGUOUS` gives `UNRESOLVED_IDENTITY`.
7. **Withdrawal.** For an earliest candidate in state `ABSENT`, an `ADMIN_REMOVAL_VERIFIED` record lets its last `PRESENT` version stand; without one the result is `UNRESOLVED_WITHDRAWAL`.
8. **Withdrawn score.** After a `SCORE_WITHDRAWN` record recorded at time t, only a `PRESENT` version received after t with `score_status = SCORED` can supply the score; otherwise the result is `UNRESOLVED_SCORE`.
9. **Missing score.** A `score_status` other than `SCORED` gives `UNRESOLVED_SCORE`.
10. **Outcome.** Otherwise the status is `OBSERVED`, with `label = 1` when `score < threshold_below` and 0 otherwise.

Adjudication evidence records are immutable JSON files; a correction adds a new record with `supersedes`:

```json
{
  "assertion": "ADMIN_REMOVAL_VERIFIED",
  "exit_date": null,
  "facility_id": null,
  "notes": "",
  "record_id": "adj-2027-0001",
  "recorded_at_utc": "2027-05-10T09:00:00Z",
  "recorded_by": "maintainer",
  "reviewed_by": null,
  "schema_version": 1,
  "source_reference": "https://... or the SHA-256 of a filed document",
  "supersedes": null,
  "visit_key": "inspections:oid:123456"
}
```

Assertions: `ADMIN_REMOVAL_VERIFIED`, `VOID_EVENT_VERIFIED` and `SCORE_WITHDRAWN` use `visit_key`; `CONFIRMED_EXIT` uses `facility_id` and `exit_date`. The maintainer records evidence. The independent reviewer reviews every record that changes a label and every contested case.

## 12. Public bundle

```text
public/releases/<public_release_id>/
  manifest.json      public_release_id, data_release_id, published_at_utc, metric and policy versions, files {path: sha256}
  metrics.json       {catalog, data_class, definitions, forms, versions}: each view's catalog status, the release's
                     data class (observed or synthetic), metric definitions, the state inspection forms that item
                     slices refer to, and metric versions
  filters.json       allowed slice_id values per view, with labels
  views/<view>.parquet
  csv/<view>.csv     the same rows as the Parquet view; what the dashboard downloads
```

`public_release_id` is the first 32 hexadecimal characters of the SHA-256 of canonical JSON `{"data_release_id", "disclosure_policy", "files", "metric_versions"}`, where `files` maps every path except `manifest.json` to its SHA-256.

View columns: `metric_id, slice_id, period_start, period_end, visit_type, facility_type, value, numerator, denominator, interval_low, interval_high, value_status, data_release_id`. `value_status` is `released`, `partial`, `suppressed`, `no_records`, `pending` or `unknown`. A suppressed row keeps its keys and status and leaves every number blank. A `no_records` row has value 0 for counts and blank means.

`public/current.json` holds `{"generation", "manifest", "manifest_sha256", "public_release_id", "published_at_utc", "schema_version": 1}`, where `manifest` is the bundle's manifest path relative to `public/`. `public/status.json` holds `{"data_vintage_utc", "last_attempt_at_utc", "last_attempt_status", "last_good_at_utc", "last_good_public_release_id", "schema_version": 1, "warning"}` and is written with a temporary file and `os.replace`. `last_attempt_status` is `OK`, `STALE` or `FAILED`; `warning` is `NONE`, `SOURCE_REFRESH_FAILED`, `SOURCE_STALE` or `STRUCTURAL_ONLY_INPUT`.

Slice catalog v1:

| View | `slice_id` | Metrics |
| --- | --- | --- |
| `inspection_monthly` | `county.month.ALL`, `county.month.ROUTINE`, `county.month.FOLLOW_UP` | `recorded_visits`; `scored_visits`; `mean_score` with numerator `score_sum` and denominator `scored_visits` |
| `score_distribution` | `county.year.band` | Scored visits per left-closed band: `<80`, `80–<90`, `90–<93`, `93–<96`, `96–<98`, `98–100` (100 included) |
| `facility_type_annual` | `type.year.<facility_type>` | `scored_visits`, `mean_score`. Uses the named inventory snapshot. A type below the floor in any published year merges into `OTHER_TYPES` |
| `source_reliability` | `source.<source>` | Last accepted check, latest event date, completeness level, record count, and the feature counts the source reported just before and after the capture (`count_before`, `count_after`) |
| `research_summary` | `research.<protocol_id>.<origin_date or all>` | Cohort counts, coverage, Brier loss and skill, calibration, intervals, prospective status |

Slice catalog v2. These views pass D1–D4 like the rest and were approved after a person's disclosure review on 22 December 2026 ([DISCLOSURE_REVIEW_V2.md](DISCLOSURE_REVIEW_V2.md)), on two conditions. Wherever violations per visit appears, on a page, in a note or in its definition in `metrics.json`, it says that it counts facilities still on the county's list. A cross-tabulation, such as place by type, place by month or item by place, or a facility-level field needs a new review before it is added. `metrics.json` marks these views `v2`. A bundle built before the approval marks them `v2-proposed`, and the dashboard labels its pages "Proposed view".

| View | `slice_id` | Metrics |
| --- | --- | --- |
| `place_annual` | `place.year.<place>` | `facilities_inspected`, `scored_visits`, `mean_score` (numerator `score_sum`), `share_below_96` (numerator: visits below 96). A place is the city on the facility's record in the release's latest inventory, in its most common spelling; facilities not in that inventory form `NOT_IN_INVENTORY`, and a record without a city gives `UNSPECIFIED`. Each year, places with fewer than 10 inspected facilities that year merge into `OTHER_PLACES`; D2 then runs across that year's places |
| `violation_annual` | `county.year.violations` | `violation_rows`; `violations_per_listed_visit` (numerator: violation rows of facilities on the release's latest inventory, denominator: scored visits of those facilities; the violations feed keeps records only for listed facilities, section 5); outcome counts `outcome_corrected` (CDI), `outcome_repeat` (R), `outcome_verification` (VR), `outcome_other`, `outcome_missing`; form sections `section_risk_factor`, `section_good_retail`, `section_unknown`, decided by the form in use on the violation date; `zero_point_rows`; and field fill counts `filled_form_item`, `filled_code`, `filled_outcome`, `filled_severity`, `filled_cdc_risk_factor` |
| `violation_items_annual` | `item.year.<form>.<item>` | `violation_rows` per item of the form in use (`form54` or `form56`, two-digit item number); the label is the item number and its description |

D2 runs on every group of `violation_annual` that splits the year's rows: the outcomes, the sections, and each fill count together with its unpublished remainder. Items run D2 across all of the year's items, with rows that have no item number as the unpublished remainder. A release built before ClearPlate 0.2 has no violation detail, so its violation views are empty.

Every slice in the catalog gets a row for each published period and metric; a slice with no contributing records is `no_records`. A period whose coverage status is `PARTIAL` is published with `value_status = partial` once it passes the disclosure rules. The demo therefore publishes nine `inspection_monthly` rows: three metrics for `ALL` and `ROUTINE` (`partial`) and for `FOLLOW_UP` (`no_records`).

## 13. Disclosure rules

Threat model: the source feeds already publish facility names, addresses, inspector names and per-visit scores. The public product must not add establishment-level outputs (rankings, profiles, facility-level predictions or labels). It also must not reveal values derived from restricted research data: predictions, labels, adjudication states and eligibility.

| Rule | Applies to | Requirement |
| --- | --- | --- |
| D1 floor | Every cell | Release a cell only when at least 10 distinct facilities contribute after filtering. A cell with none is `no_records`; 1–9 is `suppressed`. |
| D2 complement | Every total with children | If exactly one child of a released total is suppressed, also suppress the smallest released sibling. If the total is below the floor, suppress it and every child. |
| D3 differencing | Research cells only | Compare each cell with its latest published value in the ledger. If the change is attributable to fewer than 10 facilities (from the private contribution index), hold the previous value and its vintage. |
| D4 consistency | Every view | A value suppressed in one view stays suppressed in every view, CSV, chart and tooltip that shows the same cohort. |

Descriptive cells are not held across releases. Corrections and late records appear in the next release with that release's vintage.

The ledger `private/ledger/public_exposure.csv` has columns `public_release_id, view, metric_id, slice_id, period_start, cell_key, value, value_status, contributor_count, contributors_digest, published_at_utc`. The private contribution index `private/ledger/contributions/<public_release_id>.parquet` has `cell_key, facility_id, contribution`.

## 14. Approvals

```json
{
  "approval_id": "appr-2027-0001",
  "approved_at_utc": "2027-02-02T04:00:00Z",
  "approver": "release approver",
  "candidate_id": "<public_release_id, protocol_id or model_version>",
  "channel": "public",
  "evidence": {"disclosure_receipt_sha256": "...", "verify_receipt_sha256": "..."},
  "expected_previous_id": null,
  "kind": "human",
  "rollback_target": null,
  "schema_version": 1,
  "scope": ["descriptive"]
}
```

`channel` is `public`, `protocol` or `model`. Only the fixture profile accepts `kind = fixture`.

`publish`, `rollback`, `research approve-model` and `research register` copy the approval file they were given, byte for byte, to `receipts/<run_id>/approval.json` before checking it, so the workspace keeps the record of who approved what, refused attempts included, even when the original file is moved or deleted. A file that changes while the command reads it is refused (exit 4, `APPROVAL_CHANGED`).

## 15. Backup and restore

`backup --to DIR` takes the writer lock and checkpoints the catalog. It copies `private/catalog.duckdb`; every raw payload of the current and previous private releases and of registered protocols; the current and previous releases of both channels; `private/research`, `private/models`, `private/ledger`, `private/receipts`, `private/candidates` and `private/analysis`; the Step 5 decisions in `private/source_contract.json` and the cycle's record `private/cycle_runs.jsonl`; `public/status.json`; and both pointers. So every part of the layout in section 2 is copied, the releases and payloads only as far as just described, except `private/locks` and `private/staging`, which hold nothing to keep. `LEFT_OUT` in `backup.py` names those two with the reasons, and a test fails when the layout gains a part that is neither copied nor named there. It writes `DIR/backup_manifest.json` as `{"created_at_utc", "files": {path: sha256}, "history_position_max", "private_pointer", "public_pointer", "schema_version": 1}`.

`restore --from DIR --workspace PATH` refuses a target that exists and is not empty (exit 2, `RESTORE_TARGET_NOT_EMPTY`). It copies the files, runs the checks below in order, and writes `private/receipts/<run_id>/restore.json` in the new workspace as `{"checks": [{"name", "status", "reason_code", "elapsed_seconds"}], "elapsed_seconds", "schema_version": 1}`, with `status` `PASS`, `FAIL` or `SKIPPED` (every check after the first failure). The first failure sets the run's `reason_code` and exit 4, and the target keeps the copied files and receipts for diagnosis. Paths in `backup_manifest.json` are relative to `DIR` and mirror the workspace layout.

| `name` | Check | Failure reason |
| --- | --- | --- |
| `files_present` | Every listed file exists | `RESTORE_MISSING_FILE` |
| `digests` | Every file matches its SHA-256 | `RESTORE_DIGEST_MISMATCH` |
| `pinned_payloads` | Every snapshot in the current private release's inputs has its raw payload | `RESTORE_MISSING_PINNED_PAYLOAD` |
| `releases_verify` | `verify` passes for the current private and public releases | `RESTORE_RELEASE_INVALID` |
| `replay` | Replaying the current release's inputs from the restored raw bytes reproduces its `content_set_digest` and report file hashes | `RESTORE_REPLAY_MISMATCH` |

## 16. Test hooks

These variables work only when `WAKE_TEST_HOOKS=1`:

- `WAKE_CLOCK=<UTC timestamp>` fixes the clock for the whole command.
- `WAKE_FAKE_LIVE=<folder>` makes `run --profile live` read the three layers from `<folder>/<source>.csv` and their counts from `<folder>/counts.json` (each source mapped to `[count_before, count_after]`) instead of the county's servers; an optional `<folder>/errors.json` maps a source to the reason code to raise.
- `WAKE_FREE_BYTES=<bytes>` stands in for the free space on the workspace's disk, for `run` and `health` (sections 3 and 19).
- `WAKE_FAILPOINT=<name>` exits immediately with code 70 (`os._exit(70)`, no cleanup) at `after_stage` (staging written, nothing installed), `after_install` (release installed, pointer not moved) or `after_private_pointer` (pointer moved, no `ready.json`). History is already committed at all three. `WAKE_FAILPOINT=hold_lock:<seconds>` sleeps that long right after writing the `STARTED` receipt and then continues. The receipt records the armed name in `failpoint`.

Fixture and replay profiles open no network connections. The acceptance harness points `HTTP_PROXY`, `HTTPS_PROXY` and `ALL_PROXY` at `http://127.0.0.1:9` and sets `UV_OFFLINE=1`, so any attempt fails.

## 17. Acceptance commands

```sh
python3 docs/implementation/check_examples.py                          # verify every reference group; standard library only
python3 docs/implementation/check_examples.py --export DIR             # fixture inputs and expected results
python3 docs/implementation/check_examples.py --compare results.json   # golden groups computed by your functions
uv run python docs/implementation/check_examples.py --accept step3 --cli ".venv/bin/wake-inspections"
```

`--accept` exports fresh fixtures into a temporary directory, runs one step's commands with the test hooks on and the network blocked, and reads the artifacts those commands wrote. It exits 0 when every check passes. Otherwise it prints each failed check and keeps the directory; `--keep` keeps it after a pass too. Reading Parquet needs `duckdb`, so run it in the project environment.

| Step | Commands it runs | What it checks |
| --- | --- | --- |
| `step1` | `run --profile fixture` on the demo; an unknown profile; a workspace that is a file | Run receipt fields, three source receipts, raw paths and bytes; exit 2 for the bad arguments |
| `step2` | `run --profile replay` on each of the 12 acquisition scenarios; the demo, then its bytes under new snapshot IDs | Status, exit code and reason code per run and source; where raw and rejected bytes are kept; `NO_CHANGE` with three new observations |
| `step3` | `run --profile fixture` on the demo and on the facility-date case | The five reports row by row, the reconciliation identity, `dim_facility` IDs and release manifest digests |
| `step4` | The 12-run sequence in `REFERENCE_CASES.json`, with failpoints, a corrupted install and a held lock | Statuses, exit codes, pointers, `history_position_max`, recovered runs, `ready.json`, `.failed/` and the 35 `visit_version` rows |
| `step9` | `run --profile fixture` twice | Public pointer, bundle digests, the nine public rows, `status.json`, no identifiers in public files, and an unchanged pointer after `NO_CHANGE` |
| `step10` | `backup`, `restore`, and three restores that must fail | Backup digests, the restored pointer, `restore.json` check order, reason codes and exit codes |
| `all` | Every step above | |

`--compare` takes a JSON object with any of `point_in_time`, `labels`, `evaluation` and `disclosure`, each shaped like the same group in the exported `expected.json`. Compute them with your own functions from the exported `research/` and `disclosure/` files. Counts, IDs and text must match exactly, and other numbers within `1e-6`.

## 18. Historical analysis

`analysis --protocol PATH` reads one private release and writes `private/analysis/<protocol_id>/<data_release_id>/`:

| File | Content |
| --- | --- |
| `results.json` | The protocol's ID, SHA-256 and parameters; the measure registry; population sizes; and every estimate below |
| `tables/annual.csv`, `violations.csv`, `seasonality.csv`, `trend.csv`, `reference_months.csv` | The same numbers as tables |
| `report.md` | A readable report of the results, with the protocol status and the limits |

A second run with the same protocol file on the same release reports the existing folder and changes nothing. A protocol is TOML with `protocol_id`, `status` (`exploratory` or `confirmatory`), `first_year`, `last_year`, `panel_start`, `panel_end`, `threshold_below`, `low_threshold`, `quantiles`, `routine_types`, `follow_up_types`, `follow_up_window_days`, `form_switch`, `small_group_facilities`, `bootstrap_replicates`, `bootstrap_seed` and `reference_exports` (a folder relative to the protocol file, or empty). `protocols/historical-analysis-v1.toml` was written after the first capture had been explored, so it is `exploratory`.

Populations: `latest` is every facility in the release; `stable_panel` keeps the facilities with a scored routine visit in both `panel_start` and `panel_end`. `observed_history` and `high_coverage` equal `latest` until several months of captures exist. Facility types come from the release's latest inventory, with types of fewer than `small_group_facilities` facilities pooled.

Measures and methods:

- Per year and population: scored routine visits, facilities, the visit-weighted and facility-weighted mean, quantiles (linear interpolation), the shares below `threshold_below` and `low_threshold`, zero scores, and scored follow-ups.
- Trend: ordinary least squares of the routine score on the centred year, alone, with calendar-month and facility-type terms, and within facility (facility means removed). Standard errors are cluster-robust by facility (CR1); intervals are ±1.96 standard errors.
- Change between `panel_start` and `panel_end` in the visit-weighted mean, for `latest` and `stable_panel`, with a facility-cluster percentile bootstrap.
- Violations per year: rows, rows per scored visit, rows per scored visit of listed facilities (`violations_per_listed_visit`), the share with a code, facilities, rows per form, and the share of routine visits below 100 whose facility has no violation row in the release.
- Calendar months: routine visits per year and mean score. Consecutive routine scores within a facility: the correlation with a facility-cluster bootstrap, and the share of routine visits followed by a follow-up within `follow_up_window_days`, by score band.
- Coverage: months with fewer than half the median routine visits, and inventory facilities by type with and without a scored routine visit in the last two years.
- Reference comparison: 2024–2025 against `reference_exports` (`monthly_visits.csv` by month and `score_distribution.csv` by score), after checking both against the folder's `manifest.json`.

`docs/implementation/reproduce_annual.py WORKSPACE --check results.json` rebuilds the annual routine counts, facilities, mean, median, share below 96 and follow-ups from the raw inspection rows with the standard library alone, and exits 1 on any difference.

## 19. Health

`health --workspace PATH [--protocol-id ID] [--json]` measures a workspace from what its runs recorded: the receipts under `private/receipts/`, the cycle's record `private/cycle_runs.jsonl`, `public/current.json`, `public/status.json`, `private/source_contract.json`, the private releases' sizes, the free space on the workspace's disk and, once a protocol is registered, `private/research/<protocol_id>/`. It takes no lock and writes nothing. The cycle runs the same check after every run, writes the findings to its log and, on a Mac, shows a notification when a step failed or the check found a problem. Last, the cycle appends one JSON line about the run to `private/cycle_runs.jsonl`: `started_at_utc`, `ended_at_utc`, `finished` (false when the run stopped on an error), `exit`, the `steps` it planned (`capture`, the `score` origin or null, the `label` origins) and the codes of the `problems` its check found. A run in a folder without `private/` records nothing.

| Measure | Definition |
| --- | --- |
| `captures` | Completed and failed live captures (exit 0, and exits other than 0 and 75), the start of the newest completed one and its age in days, the longest gap between completed captures, and their median duration in minutes |
| `weekly_captures` | The latest unbroken run of weekly captures: each completed capture at least 6 days after the previous one counted, and a gap of more than 8 days starting the run again. Its count, first and last start, span in days, and `key_promotion_ready` (at least 4 captures over at least 21 days, section 7), with the key modes in force |
| `runs` | Receipts per command and status |
| `cycle` | Cycle runs recorded, those that ended in the last 7 days, when the newest ended and its age in days, and its exit |
| `public` | The live bundle, its publication time, the public status and warning, the newest staged candidate and whether it awaits approval |
| `study` | For a registered protocol: origins expected since `prospective_from` whose scoring window has closed, origins sealed, origins missed, and origins whose labels are due or overdue |
| `disk` | Free bytes on the disk that holds the workspace; `weekly_growth_bytes`, what a weekly capture adds: the payloads that each of the latest four completed live captures stored first plus the private release it installed, averaged (null before the first); `weeks_left`, the free bytes above the 2 GB floor of section 3 divided by that growth; and the floor |

Problems, each with a code and a message:

| Code | Raised when |
| --- | --- |
| `CAPTURE_FAILING` | A live capture ended with an exit other than 0 or 75 after the newest completed one |
| `CAPTURE_OVERDUE` | The newest completed live capture started more than 8 days ago (the cycle captures every 6.5 days) |
| `RUN_INTERRUPTED` | A receipt is still `STARTED` more than 6 hours after its run began |
| `LAST_RUN_FAILED` | The newest receipt of a command other than a live capture ended `FAILED` or `REJECTED` |
| `CYCLE_SILENT` | The cycle has recorded runs and the newest ended more than 2 days ago (it runs twice a day) |
| `PUBLIC_STATUS` | `public/status.json` reports a last attempt other than `OK` |
| `ORIGIN_MISSED` | An expected origin's scoring window closed without sealed forecasts |
| `LABELS_OVERDUE` | A sealed origin is more than 2 days past its evidence cutoff without labels |
| `DISK_LOW` | The disk has less than 2 GB free, so `run` stops (`RESOURCE_LIMIT`, section 3), or room for fewer than 8 more weekly captures above that floor |

Notes, which ask for an action but are not problems: `NO_LIVE_CAPTURES`, `NO_CYCLE_RUNS` (the cycle has recorded no run in this workspace), `REGISTRATION_READY` (at least 8 weekly captures, inspections promoted from `snapshot_local`, and the protocol not yet registered), `STEP5_READY` (the weekly captures meet section 7 while inspections are still in `snapshot_local`) and `CANDIDATE_WAITING` (the newest staged candidate differs from the live bundle). The command exits 1 when it lists a problem and 0 otherwise.

