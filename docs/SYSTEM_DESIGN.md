# System design

Public Health Inspection Intelligence Platform for Wake County, North Carolina

This specification defines the target data contracts, execution paths, scientific rules, release mechanics and test cases. The [implementation playbook](IMPLEMENTATION_PLAYBOOK.md) orders the build and provides runnable reference fixtures. The [project plan](../PROJECT_PLAN.md) supplies scope and release gates. Section 2 of the project plan summarises the [earlier prototype](../PROJECT_PLAN.md#2-earlier-prototype-and-migration) that came before ClearPlate. Exact names, formats and rules that code, tests and the reference checker share are fixed in the [implementation contracts](implementation/CONTRACTS.md). Where this design and that file differ, the contracts file wins.

[Architecture](#2-architecture-and-workspace) · [CLI](#3-command-and-configuration-contracts) · [Acquisition](#4-source-contracts-and-acquisition) · [Warehouse](#5-storage-and-key-contracts) · [Publication](#6-build-validation-and-atomic-publication) · [Prediction](#8-point-in-time-prediction-data) · [Dashboard](#10-dashboard-and-public-disclosure) · [Implementation sequence](#13-implementation-sequence-and-contract-tests) · [Feasibility evidence](#14-feasibility-probes)

## 1. Scope and design decisions

The first release is an end-to-end research prototype. It ingests three Wake County feeds, preserves observation history, builds independent inspection and violation facts, publishes checked aggregate results, and supports a separate future-inspection prediction study. The public interface contains aggregate data and study status. Facility-level predictions, raw source records, row exceptions and model inputs stay in restricted storage. A negative or inconclusive model study can accompany a verified research release.

| Decision | Implementation choice |
| --- | --- |
| Execution and dependencies | Python 3.13 as the deployment target, `pyproject.toml`, `uv.lock`, typed configuration, and a single package named `wake_inspections`. Use Python’s standard library for local files, locking, logging and fixture transport. Use Requests for live streamed acquisition, DuckDB for SQL and Parquet, SciPy and Statsmodels for inference, scikit-learn for modelling, and Streamlit with Plotly for serving. Lock selected releases when the package is created. |
| Storage | Use a native, private DuckDB catalog for control data and compact observation history. Use Parquet for portable analytical artifacts and a separate allowlisted public bundle. Start with complete Gold builds from accepted inputs. The new package does not use DuckLake. The earlier prototype's frozen 2024–2025 exports in `reference/prototype-2024-2025/` serve as regression references. |
| Concurrency and deployment | Begin on a single Linux host with a local filesystem. One private worker owns the state database and publication locks. The dashboard sees immutable files on a read-only volume. Use an OS scheduler or the deployment platform’s single-job timer. Use Docker and a locked environment for clean builds. |
| Publication | A private release is eligible for research after validation. A separate, explicitly approved public bundle exposes only checked aggregate artifacts. Each channel has one manifest pointer and independently traceable release decisions. Model approval and predictive research are separate workflows. |
| Scientific boundaries | Use actual acquisition and availability timestamps for point-in-time studies. Latest-snapshot experiments with assumed lags are retrospective development evidence. The target is a score at a future observable routine inspection. Historical coverage, event linkage and generalization depend on verified evidence. |
| Extension policy | Workload forecasting and an experiment-design toolkit are later extensions. The base package and first release need one scheduler, one writer, one local registry and one web application. |

This design uses DuckDB’s normal single-writer deployment and separates dashboard readers from the mutable catalog. The probes used the cached DuckDB 1.5.5 wheel on Python 3.14.10 for the SQL and DuckLake checks. Confirm the Python 3.13 Linux build in CI before adopting the dependency lock. [DuckDB concurrency](https://duckdb.org/docs/current/connect/concurrency), [DuckDB Parquet documentation](https://duckdb.org/docs/stable/data/parquet/overview).

## 2. Architecture and workspace

```mermaid
flowchart LR
    Feeds[Wake County source adapters] --> Bronze[Immutable payloads and source receipts]
    Fixture[Fixture or pinned replay manifest] --> Bronze
    Bronze --> Checks[Strict parsing and source completeness gate]
    Checks --> Silver[Typed observations and version history]
    Silver --> Gold[Checked facts dimensions and coverage]
    Gold --> Private[Immutable private release]
    Private --> Research[Statistical reports and point-in-time study]
    Private --> Candidate[Aggregate candidate and disclosure checks]
    Research --> Candidate
    Candidate --> Approver[Release decision and prior-output comparison]
    Approver --> Public[Approved read-only aggregate bundle]
    Public --> UI[Dashboard and aggregate CSVs]
```

### Package ownership and interfaces

| Package | Responsibilities and callable boundary |
| --- | --- |
| `cli.py` and `config.py` | Parse commands, validate immutable settings, select the profile, construct the logger and run context, and display the terminal receipt. Keep command orchestration here and domain SQL in the relevant package. |
| `ingest/` | `acquire_source(contract, run) -> SnapshotReceipt` streams, fingerprints, validates and registers an observation. `load_input_set(manifest, run) -> SnapshotSet` verifies a pinned replay or fixture without issuing network requests. |
| `warehouse/` | `build(snapshot_set, settings, run) -> PrivateCandidate` creates typed input stages, records snapshot-to-snapshot observations, builds dimensions and Gold facts, and writes portable artifacts. Own schema migrations and transaction-scoped SQL operations. |
| `quality/` | `evaluate(candidate, policy) -> QualityReport` reports per-source dispositions, coverage, key and arithmetic assertions, schema changes, publication blockers and warnings. Source parsing and quality code share typed input contracts. |
| `analysis/` and `reporting/` | `analyze(private_release, analysis_spec) -> ReportBundle` builds reproducible descriptive and inferential outputs. `prepare_public(private_release, report_bundle, policy) -> PublicCandidate` produces approved metric shapes and runs disclosure controls. |
| `features/` | `build_features(origins, input_releases, protocol) -> FeatureSet` freezes eligibility, values and provenance. `adjudicate(origins, observation_manifest, protocol) -> LabelSet` produces reproducible label evidence. |
| `models/` and `evaluation/` | `evaluate_study(feature_set, label_set, protocol) -> EvaluationBundle` builds splits, fits comparators, trains and calibrates candidates and produces metrics. Restricted prospective scoring uses a separately approved frozen model bundle. |
| `monitoring/` | Resource and freshness checks, operation receipts, label-maturity metrics, model registry approvals and recovery commands. Avoid a separate service for these jobs in the first release. |
| `dashboard/` | Render a pinned approved release. Consume only the public bundle schema and allowed filter values. A request uses the same `public_release_id` for every table and chart. |

Use concrete typed dataclasses for `RunContext`, `SnapshotReceipt`, `SnapshotSet`, `QualityReport` and release references. Pass the run’s timestamp and scoped paths into services. Inject a transport client and a clock at the CLI boundary so tests can simulate HTTP and publication timing. A small package-local SQL function can accept a DuckDB connection and typed parameters. Introduce a wider interface only when it has a second real use.

### Workspace paths and access

Track package source, SQL, configuration schemas, synthetic fixtures, research protocols and docs in the repository. Keep the runtime workspace in an ignored path. The path layout is relative to `--workspace`. [Contracts §2](implementation/CONTRACTS.md#2-workspace-layout) gives the exact layout, including rejected payloads, failed installs and the disclosure ledger.

```text
private/
  catalog.duckdb                    Worker-owned metadata and observation history
  raw/sha256/<prefix>/<sha256>.csv  Immutable, content-addressed provider payloads
  receipts/<run_id>/                Attempts, validation and run evidence
  staging/<run_id>/                 Isolated work files and candidate artifacts
  releases/<data_release_id>/        Private manifest, typed Parquet and reports
  releases/.failed/                 Installed releases that failed verification
  current.json                      Current verified private release
  research/<protocol_id>/            Input, outcome and prediction provenance
  models/<model_version>/            Restricted artifacts, metrics and model cards
  locks/writer.lock                  Single-worker advisory file lock
  ledger/                           Public exposure ledger and contribution index
public/
  releases/<public_release_id>/      Immutable public manifest and aggregate views
  current.json                      Sole public release selector for dashboard
  status.json                       Sanitized freshness and last-attempt status
```

Put staging and its release destination on the same filesystem for each publication. If private and public volumes differ, copy the approved aggregate candidate into hidden staging on the public volume, verify its manifest there, and publish within that volume. Only the worker can write. Use read-only access to `public/` as the dashboard’s entire data mount. Keep synthetic demos and live data under separate workspaces. Restrict scratch storage and state backups to the worker and authorized reviewers.

## 3. Command and configuration contracts

| Command | Purpose |
| --- | --- |
| `wake-inspections run --profile fixture` | Synthetic demo inputs, a deterministic clock and the normal data and quality path, with network I/O forbidden. From Step 9 it also publishes the demo bundle with a generated fixture approval. |
| `wake-inspections run --profile replay --input-manifest PATH` | Re-verifies every pinned byte and builds a private release and a public candidate. Missing payloads or contract versions fail explicitly. Never publishes. |
| `wake-inspections run --profile live` | One bounded three-feed capture, then the replay build path. Writes the capture’s input manifest so it can be replayed. Never publishes. |
| `wake-inspections verify --release ID --channel private\|public` | Re-hashes a release and repeats its structural checks. The independent reference analysis uses separately specified inputs and code. |
| `wake-inspections publish --candidate ID --approval PATH` | Promotes a staged public candidate after its disclosure, operational and approval checks and a prior-head check. |
| `wake-inspections rollback --channel public --release ID --approval PATH` | Repoints to an earlier approved bundle after re-checking it against the exposure ledger, and records the reversal. |
| `wake-inspections research register\|features\|score\|label\|evaluate` | Freezes a protocol, builds features, seals both registered models’ predictions, labels at the evidence cutoff, and runs the development evaluation. None changes an approved model or public pointer. |
| `wake-inspections backup --to DIR` and `restore --from DIR` | Section 11. |
| `wake-inspections dashboard` | Reads only the mounted `public/` paths. |

Every command takes `--workspace PATH`. [Contracts §3](implementation/CONTRACTS.md#3-commands) gives each command’s exact arguments and the lock it takes.

Use CLI arguments for explicit paths and profile, version-controlled TOML files for operational policy, and environment or a deployment secret store for credentials if a source later requires them. A profile can override limits within the tested policy. Unknown keys fail validation. Resolve artifact paths inside the configured workspace, enforce known filenames and reject traversal or symbolic links outside the workspace. Never deserialize a model artifact from an untrusted source. Structured errors carry a stable `reason_code`, scope, affected source or release, and remediation context without raw rows or secrets.

Exit codes are `0` for completed or no change, `2` for invalid arguments or configuration, `3` for a source, quality or maturity rejection, `4` for an integrity, resource or publication failure, `70` for an armed test failpoint and `75` when the writer lock is busy. A busy run records `SKIPPED_BUSY` and does not wait; scheduled scoring retries until its seal deadline (section 9). A failure leaves a receipt even when no candidate is publishable. [Contracts §6](implementation/CONTRACTS.md#6-run-and-source-receipts) lists the receipt fields. Scripts and CI consume exit codes and receipts. Release scope and approvals are explicit parameters, with no model retraining triggered by a data refresh.

| Policy input | Key settings to put in typed configuration |
| --- | --- |
| Source contract | Source name and layer ID, allowlisted URLs, file content type/encoding, relevant official licensing reference, header rules, alias maps, permitted date layouts, score scale, approved key mode and source-specific completeness checks. |
| Run profile | Fixture/replay/live transport, workspace, scheduling window, request and data caps, worker limits, freshness rules and expected input set. |
| Quality policy | Required fields, known null tokens, stop versus quarantine rules, per-source warning/stop thresholds for changes and quarantine, calendar and coverage status vocabulary, schema compatibility version. |
| Publication policy | Allowed aggregate definitions, geography and filter options, minimum distinct contributing facilities, comparison to prior public output and permitted audiences. |
| Research protocol | Cutoffs and timezone, cohort definitions, outcome days and analytic threshold, grace days, feature version, label policy, estimators, split, metrics, evidence floors and stopping rule. |

## 4. Source contracts and acquisition

### Contracts for the three exports

Use the official links and publication metadata inventoried in the [plan](../PROJECT_PLAN.md#4-source-audit-historical-rebuild-and-ongoing-acquisition). Record the real access date, actual endpoint, response metadata and use terms. The source publication notes say that closures may remove rows from all three extracts and ownership changes can produce a new permit. Historical windows are described as available published records for their identified vintage. [Wake County inspection catalog](https://catalog.data.gov/dataset/food-inspections-f168d), [violation catalog](https://catalog.data.gov/dataset/food-inspection-violations), [inventory catalog](https://catalog.data.gov/dataset/restaurants-in-wake-county).

| Source | Canonical fields and release rules |
| --- | --- |
| Inspections | `HSISID` maps to `source_facility_id`, `DATE_` to `inspection_date`, `TYPE` to raw and normalized visit type, `SCORE` to nullable `DECIMAL(5,2)`, `OBJECTID` to candidate row ID. Preserve exact source score text for adjudication if a new version exceeds the scale or precision contract. Retain description, inspector data and permit text in Bronze only unless an approved private analysis explicitly needs them. |
| Violations | `HSISID`, `INSPECTDATE`, and candidate `OBJECTID` supply the analogous facility, event date and row ID. Keep `VIOLATIONCODE`, `CATEGORY`, `STATECODE`, `SEVERITY`, `OBSERVATIONTYPE`, `VIOLATIONTYPE` and `CDCRISKFACTOR` as provenance-bearing categories where present. Missing code is null with a reason. `QUESTIONNO` and `VIOLATIONCODE` stay distinct until a documented crosswalk establishes a relationship. Comments, reporter details and unused columns stay in Bronze. |
| Facility inventory | `HSISID` is the source facility identifier and `FACILITYTYPE` is as-observed category. Keep date, city, postal code, raw geographic fields and geocode status privately where the field meaning is verified. Convert `X`, `Y` or geometry only after CRS validation, then produce a coarse, versioned geography. Name and address can aid restricted reconciliation. Attributes start at snapshot observation unless independent evidence establishes a historical valid interval. |

Treat IDs as strings and preserve leading zeros. Any source-specific normalization such as decimal suffix removal needs collision tests and a signed contract rule. Test header aliases after canonicalizing for comparison, and reject multiple raw columns matching one required canonical field. Additive optional fields can remain in raw storage while their contract is reviewed. Missing required headers, ambiguous normalization and incompatible semantic changes block the affected build. Trim dates and match the whole value against a known source format. For timestamp-shaped ArcGIS dates, decide from source evidence whether the field is a civil date encoded at UTC midnight or a true instant. Store the original value, event `DATE` and timestamp with offset only where verified. Reject invalid calendar values. Preserve a valid recorded zero score and flag it for investigation. A blank score can describe a visit with an unavailable score. A nonblank invalid score quarantines the input row while retaining the valid event metadata as unresolved evidence for label review.

### Weekly pull and required evidence

1. Schedule one live job weekly in the initial profile. Assign a `run_id` and one stable scheduled `pull_id`. Reuse the same `pull_id` for transient retries of that occurrence. Treat an explicitly requested larger rebuild as a separate run. Network requests use TLS, bounded connect/read deadlines, and a verified source host allowlist through redirects. Stream bytes into a private `.part` file and enforce the source and aggregate byte limits during transfer.
2. Validate HTTP status, allowed redirects, encoding, expected response shape, full header and logical record widths. Bind the receipt hash to the CSV body exactly as stored before normalization. Compare `Content-Length` only when it describes those same bytes or track transport and decoded lengths separately. Reject provider error documents, partial transfer and repeating pages. Corroborate completeness with the feature layer behind each catalog item: query its record count (`returnCountOnly`) immediately before and after the download, and accept the capture only when both counts equal the strict-parse count ([contracts §5](implementation/CONTRACTS.md#5-source-acceptance)). A capture without that evidence is `STRUCTURAL_ONLY`. It can feed a descriptive release that shows a warning, but it never records an absence, confirms a removal or counts as label coverage.
3. Scan CSV with BOM-aware strict decoding and `csv.reader(handle, strict=True)` over a text file opened with `newline=''`. Number logical records from 1 after the header, allow quoted multiline comments, and require row width to match the schema. Validate header uniqueness before SQL parsing, and require a final record terminator. In DuckDB use a pinned dialect (`auto_detect=false`, explicit columns, `all_varchar=true`, `parallel=false`) and assign `row_number() OVER ()` on the direct CSV scan before joins or filtering. Compare DuckDB’s loaded count with the strict-parse count on every run, not only in tests; a mismatch rejects the source with `LOAD_COUNT_MISMATCH`. DuckDB 1.5.5 and 2.0.1 both silently drop a final record with an unclosed quote under a pinned dialect. A truncation at a complete-row boundary still parses, so the count corroboration in step 2 is what catches it. [DuckDB insertion order](https://duckdb.org/docs/current/sql/dialect/order_preservation), [CSV probe](#14-feasibility-probes).
4. Commit complete content to the hash-derived location after verifying the bytes. Preserve an attempt receipt and an observation with its own timestamp even when the payload hash matches a previous accepted pull. Accept HTTP 304 only with a matching validated previous payload and a trustworthy validator for that endpoint. Record the current check time and the original payload’s first-seen time separately. Retain already accepted source observations if another feed fails. A private publication requires an accepted member for each of the three feeds under the same scheduled pull or explicit pinned replay set.
5. Use a catalog-provided ArcGIS query endpoint only if the primary CSV proves unreliable and the configured layer advertises compatible query capability. Fetch a bounded identifier set or use documented stable ordering, reconcile returned IDs and rows against the matching reference query, and retry or halt if the feed changes during paging. Treat paged retrieval as observed data with a start/end range. Advance an update watermark only after a later engineering decision verifies update semantics, backfill, and removals. [ArcGIS layer query reference](https://developers.arcgis.com/rest/services-reference/enterprise/query-map-service-layer/).

Respect `Retry-After` only within the end-to-end budget. Retry transient connection failures, throttling and appropriate server failures. A schema mismatch, blocked cap or verified completeness failure requires an investigation or a new accepted capture. The published release remains readable with stale status. The default cadence, retries and resource values are listed under [operations](#11-deployment-operations-and-security).

### Timing, immutability and replay

| Clock | Recorded time and use |
| --- | --- |
| `event_date` | Verified civil date of an inspection or violation. Eligibility and horizon comparisons use Wake County calendar dates. |
| `received_at_utc` | End of a successful full transfer or validated unchanged check, captured by the worker. It bounds what was observed from this run. |
| `publisher_updated_at_utc` | Nullable. Capture only from a verified row- or feed-level signal and store its scope. Catalog modification time describes the catalog entry. |
| `accepted_at_utc` | Time the snapshot passed the applicable structural and completeness checks. Retrospective transformation can occur later. |
| `ready_at_utc` | Time an already committed and readable private release is observed after installation. This is the conservative platform availability timestamp for choosing real inputs at a study cutoff. Missing readiness evidence makes the artifact ineligible. A visit version becomes available at the `ready_at_utc` of the first ready release whose history prefix contains it ([contracts §7](implementation/CONTRACTS.md#version-history)). |
| `evidence_cutoff_utc` | Exclusive cutoff for the versions and adjudication evidence that labels may use (section 8). Label production may run later on the pinned evidence. |

An `input_manifest.json` ([contracts §4](implementation/CONTRACTS.md#4-input-manifests)) lists snapshot sets in observed order. Each member carries its snapshot ID, file, byte count, payload hash, receipt time and corroboration evidence, and the manifest names key modes and policy versions. Use `inspections`, `violations` and `inventory` as the three source names. Replay resolves members by exact snapshot and content identity and preserves original verified receipt times. Development snapshots with unknown prior availability carry the `event_order_only` evidence mode with documented lag assumptions. Prospective features require the `observed_as_of` mode. Weekly raw capture (bytes and receipts only) starts at the end of implementation Step 2 on the always-on host, before the warehouse exists, and Step 4 replays the accumulated captures into history. Registering prediction origins waits for the separately frozen study protocol.

Use `CORROBORATED` and `STRUCTURAL_ONLY` as explicit completeness levels in the accepted observation receipt. A descriptive release can use `STRUCTURAL_ONLY` inputs and then shows the warning `STRUCTURAL_ONLY_INPUT`. Label coverage, confirmed removals and prospective eligibility need `CORROBORATED` captures. If a source lacks a stable identifier, this changes the admissible analysis and observation rules for that feed. It need not block a descriptive count of accepted source rows.

## 5. Storage and key contracts

Use UTC TIMESTAMPTZ values for system times and DATE values for event days. Set every DuckDB connection’s session timezone to UTC. Project outgoing timestamps as canonical ISO 8601 strings at the Python or JSON boundary and keep native types in SQL and Parquet. This avoids a dependency on DuckDB’s Python timezone conversion for TIMESTAMPTZ. Use Python `zoneinfo` for Wake County civil calendar calculations and include timezone data in the deployment image. Use strings for externally assigned identifiers, full hexadecimal SHA-256 digests for content fingerprints, and BIGINT for counters. For Parquet and transient views, enforce keys with explicit checks before publishing. In the control catalog, declare primary and unique constraints on small metadata tables and check logical references in the transactions that advance them.

### Identifiers and control catalog

| Entity | Grain, key and required fields |
| --- | --- |
| `control.run` | One invocation, PK `run_id` UUID. `command`, `profile`, `scheduled_at_utc` nullable, `started_at_utc`, `ended_at_utc` nullable until completion, `code_revision`, `config_digest`, `terminal_status`, nullable `failure_code` and receipt path. |
| `control.source_attempt` | One HTTP or fixture attempt, PK `(run_id, source, attempt_no)`. Timestamp range, configured and resolved endpoint, status, retry decision, expected content length or count where available, captured bytes, failure code and optional `snapshot_id`. |
| `control.snapshot` | One accepted observation, PK `snapshot_id` UUID. `pull_id`, `source`, `payload_sha256`, `stored_bytes`, `parsed_rows`, `received_at_utc`, `accepted_at_utc`, nullable publisher time and scope, contract version, encoding, headers and completeness evidence. `payload_sha256` may repeat. |
| `control.snapshot_set` and `control.snapshot_set_member` | One coherent input set, PK `snapshot_set_id` and one member per `(snapshot_set_id, source)`. Require exactly the three expected sources. Each member references a snapshot and has explicit required/accepted state. |
| `control.history_apply` | One application per `snapshot_set_id` under one history policy version. It assigns the next `history_position` and records the apply time, the version rows added by change kind and a result digest. Re-applying an applied set is a no-op. |
| `control.release` and approval receipts | One immutable bundle per `release_id` and audience. Store the input set, `content_set_digest`, `history_position_max` and history digest, the previous release reference, validation evidence, artifact paths, `ready_at_utc` and state ([contracts §8](implementation/CONTRACTS.md#8-releases-and-pointers)). The public pointer is authoritative for what is served. Catalog receipts track decisions and reconciliation. |
| `control.quality_check` | One `(run_id, stage, scope_key, rule_id)`, with `PASS`, `WARN`, `QUARANTINE` or `BLOCK`, numerator, denominator, expected limit, actual value and optional restricted evidence path. |

`snapshot_set_id` hashes the members’ sources, snapshot IDs and payload hashes. `content_set_digest` hashes the sources and payload hashes only, so it ignores snapshot IDs and times. `data_release_id` hashes the code revision, the `content_set_digest`, the history digest, `history_position_max`, the policy versions and the release schema ([contracts §7–8](implementation/CONTRACTS.md#7-identity-and-history)). Each identity hashes a dedicated canonical UTF-8 JSON envelope with sorted keys. Keep elapsed times, invocation IDs and local paths in run receipts. A pull whose content matches the current release and adds no version rows ends `NO_CHANGE`: it adds receipts and a history position, but no release, and the pointer stays. The public release ID binds the selected private release, disclosure policy, metric versions and output file index. Compute IDs from their envelopes before writing the enclosing manifest and its checksum. The pointer records the current promotion and generation. A later receipt on identical bytes provides freshness evidence without duplicating facts or creating a new raw file.

### Bronze, Silver and Gold tables

| Entity | Grain, key and typed payload |
| --- | --- |
| `bronze.source_row` | Logical row at `(snapshot_id, source_row_ordinal)`. The snapshot references the original CSV and header map. The ordinal counts parsed CSV records after the header. Persist the lookup for rejected and published records and keep the full original file as the authoritative raw row store. |
| `silver.row_disposition` | One row per Bronze reference per normalized snapshot with disposition `ACCEPTED`, `DUPLICATE`, `QUARANTINED` or `OUT_OF_SCOPE`, primary reason, optional secondary rule names, and accepted row ID or duplicate winner reference. Reuse parse results for matching payload, contract and scope. Bind final row dispositions to the snapshot and scope that used them. |
| `silver.inspection` | One accepted source record of the latest accepted snapshot, at `(snapshot_id, record_id)`. Earlier snapshots are not materialized; their changes live in `silver.visit_version`. Fields are `source_row_ordinal`, `source_object_id`, `facility_id`, `visit_key` (never null), `inspection_date`, `visit_type_raw`, `visit_type`, `score` nullable, `score_status`, row fingerprint and `identity_status`. |
| `silver.violation` | One accepted normalized violation row at `(snapshot_id, record_id)`. Fields include `source_row_ordinal`, `source_object_id`, `facility_id`, `violation_date`, `violation_code` nullable, `violation_category`, observation type and source-code vocabulary version, row fingerprint and identity status. |
| `silver.inventory` | One accepted inventory entry per `(snapshot_id, facility_id)`. Store raw ordinal, source ID, private display metadata, nullable category, nullable verified geographic key and per-field validity status. |
| `silver.visit_version` | One row per meaningful change of one inspection visit, keyed `(visit_key, version_seq)`, with `history_position`, `snapshot_id`, `received_at_utc`, `change_kind` (`ADDED`, `CORRECTED`, `ABSENT`, `RETURNED`, `KEY_REASSIGNED`), `state` (`PRESENT`, `ABSENT`, `AMBIGUOUS`), the visit’s facility, date, type and score, and `row_fingerprint`. [Contracts §7](implementation/CONTRACTS.md#version-history) gives the derivation and the `admissible_visit_versions` view. This table replaces the plan’s `silver.record_version` and the earlier `silver.observation_change`. |
| `gold.fact_inspection` and `gold.fact_violation` | One accepted source fact per `inspection_id` or `violation_id` **within the selected data release**. Each references `facility_id` and an event date, keeps source snapshot and ordinal lineage, and has its own type or code. `fact_inspection` carries the optional stable `visit_key`. |
| `gold.dim_facility` | One encountered `facility_id`, with normalized source ID, identity grade and nullable episode link. A dimension row exists for an event facility even when the inventory fails to match. No aggregate metadata as-of event is inferred from this row. |
| `gold.facility_inventory` | One verified inventory entry per `(facility_id, snapshot_id)`. Observed as-of times and category/geography vintages support deliberate as-of selection. A current-vintage descriptive slice names the inventory snapshot it uses. |
| `gold.dim_date`, `gold.dim_visit_type`, `gold.dim_violation_code` | One calendar day or code in its vocabulary version. The calendar spans requested bounds continuously. A type or code may be `UNKNOWN`; the original text and reason remain available privately. |
| `gold.coverage_month` | One `(source, event_month, snapshot_id)` with observed record and distinct-facility counts, acquisition freshness, status `OBSERVED`, `PARTIAL` or `GAP` ([contracts §9](implementation/CONTRACTS.md#9-private-tables-and-reports)), and evidence reference. Coverage states describe the available feed and any external corroboration. |

`facility_id` is a source-scoped canonical text identifier within the jurisdiction, plus a documented episode when identity truly changes. In early releases use the normalized `HSISID` with an explicit `identity_status`. Never merge names, addresses, ownership transitions or permits by string similarity. For conflicting episode mappings, retain source facts at their own supplied grain, expose uncertainty in coverage, and exclude the affected identity from prospective enrolment. A verified `visit_key` is a source-scoped durable event key suitable for tracking the same inspection across captures. If source object IDs are unverified, `visit_key` is the snapshot-local key `inspections:row:<snapshot_id>:<ordinal>`. It is never null, so no ranking or grouping can merge unrelated visits, and such keys produce no version history. An ambiguous event identity can still contribute to a source-row count when it passes that count’s explicit contract.

### Snapshot comparison and corrections

1. For each candidate source verify uniqueness, repeat matching across captures, and stability of the candidate key and its associated facility/event payload. Every source starts in `snapshot_local` mode. Promote `inspections` to `object_id` after four consecutive corroborated weekly captures spanning at least 21 days that meet the rules in [contracts §7](implementation/CONTRACTS.md#7-identity-and-history). Otherwise use the natural key `(facility_id, event_date, visit_type)` where at least 99.9% of rows have a unique key, and mark duplicated natural keys `AMBIGUOUS`. A key that moves to another facility gets a `KEY_REASSIGNED` row and stays `AMBIGUOUS`. A documented, independently reviewed revision can establish an approved map. A possible visit match by `(HSISID, date)` remains a coverage diagnostic.
2. For trusted keys, compare each applied snapshot with the latest version of every key and append `ADDED`, `CORRECTED`, `ABSENT`, `RETURNED` or `KEY_REASSIGNED` rows; unchanged rows produce nothing. A key missing from a `CORROBORATED` capture gets an `ABSENT` row, and a `STRUCTURAL_ONLY` capture records no absences. An `ABSENT` row is an observed absence, not a verified removal: only an adjudication evidence record (section 8) establishes an administrative removal, an erroneous record or an exit. Record correction order by history position, keeping both payload versions.
3. Without a stable key, reconcile source rows and compare canonical payload multisets, including multiplicities. A snapshot-local key derives from `source + snapshot_id + ordinal`; a repeated content hash supplies evidence of appearance only. Avoid turning a mismatch into a corrected event through guesswork.
4. Within a snapshot, mark identical rows under the same trusted key as duplicates after selecting a deterministic lowest-ordinal representative. Conflicting versions of the same key enter quarantine and cannot turn directly into a deletion. Identical values at different legitimate event IDs can describe distinct events. Derive hashes from documented canonical typed fields encoded with fixed order, null and decimal rules and a policy version. Archive-only fields can change the source payload hash without changing the typed analytical row. An approved schema rebase carries its own version boundary.
5. Use the active accepted set for the default published fact grain. Use retained historical observations for attrition and research, with a distinct query mode and the correction policy. The Gold release remains identifiable as one historical view. A matched new live release and the archived 2024–2025 cohort can be compared after documenting their population and cutoff differences.

## 6. Build, validation and atomic publication

### Normal refresh

```text
acquire writer lock
  -> validate profile, budgets and recovery state
  -> register accepted source observations with evidence
  -> resolve coherent three-source input set and verified history prefix
  -> normalize to typed staging, reconcile dispositions and apply history
  -> build Gold facts, dimensions, coverage and base metrics
  -> execute blocking checks and save quality receipt
  -> write, verify and install immutable private candidate
  -> swap the private pointer and record observed readiness
  -> build proposed public aggregate bundle and check disclosure
  -> if approved, atomically promote separately to public/current.json
```

The writer stores typed staging in a temporary DuckDB database. Use explicit field casts, a deterministic source ordinal, and `COPY` to compressed Parquet for retained analytical tables. Close all database connections that own candidate files before publication. Partition monthly source-partitioned history only after benchmarks warrant it. A complete Gold rebuild can materialize all accepted rows from the selected three captures and read prior observation metadata for cohort and coverage computation. Keep compact historical deltas and original source payloads so builds can be reconstructed without retaining a full Gold copy for every weekly poll.

Make `history_position` a monotonic private sequence for applied observations and evidence. Freeze the maximum position and ordered manifest in each ready release. New evidence about an old event receives a new sequence and never changes a previously published evidence prefix. Write exported tables in deterministic key order. Compare exact counts and semantic row fingerprints in clean replays, using declared numeric tolerances where estimator or engine differences matter. Manifest file hashes identify the exact bytes of a given release.

Use separate SQL statements for each fact and each dimension. Each district or date comparison aggregates an inspection and a violation fact independently to a compatible common grain, such as `(facility_id, period_id)`, then checks uniqueness on both sides before joining. Example checks are row equality through a many-to-one dimension join, anti-join count of zero for internal FK relationships, and equality of fact accepted counts with dispositions. Missing current inventory, noncontemporaneous metadata and unknown code are reported coverage limits.

| Check group | Conditions and effects |
| --- | --- |
| File and mode admission | Required sources and approved contract versions, hash match, valid header and record width, acceptance evidence, byte limits, and no accidental network access for fixture or replay. Failed inputs close the run with the appropriate receipt. |
| Row quality | Stable required facility and date, key uniqueness within covered scope, correct domains and missing reasons. Exact reconciliation per source is `parsed = accepted + duplicates + quarantined + out_of_scope`. A single row has one disposition and may have several reason codes. |
| Cross-table and metric quality | Unique published keys, verified child-to-dimension references, nonmultiplying joins, exact counts across expected source grains, and correct denominators. Treat an observed zero distinctly from blank, unavailable and suppressed values. |
| History and completeness | Counts or key reconciliation where available, checks for anomalous additions or absences and changed schemas, observable row versions and source freshness. A sudden unexplained drop requires review before confirming withdrawals. Warn or block according to the tested policy. |
| Research and public quality | Reject inadmissible as-of rows and immature labels when applicable. Verify the metric allowlist, public schema and disclosure composition before a public update. Keep research and disclosure receipts separate from row-level evidence. |

Require exact structural reconciliation and integrity for verified keys. Derive warning and stop thresholds for volume, maximum quarantine and field-level missingness from the validated Gate A profile. Use a reviewed contract revision for an independently corroborated structural change. Publish per-source counts and status summaries within release scope. Record which metrics have approved population evidence and restrict the remaining ones.

### Commit boundaries and recovery

The initial host uses local POSIX filesystem semantics. Hold the advisory writer lock across the operation, with one control database writer. Staged content has no public path. Write immutable files and manifest in a hidden candidate directory, flush the files and relevant directories, then rename that directory on the same filesystem to the final ID. Verify the manifest and files in their final location. An incomplete hidden directory is never a release. If `releases/<id>/` already exists, re-hash it first: reuse it when it verifies, otherwise move it to `releases/.failed/<id>-<run_id>/` and install the new copy. Remove the run’s staging after installation ([contracts §8](implementation/CONTRACTS.md#8-releases-and-pointers)). [Python atomic replacement semantics](https://docs.python.org/3.13/library/os.html#os.replace), [DuckDB transactions](https://duckdb.org/docs/stable/sql/statements/transactions).

| Commit point | Authoritative result and next action after interruption |
| --- | --- |
| Raw payload installation | An immutable payload file can exist without an accepted observation. A receipt transaction links the final file and validates identity. After interruption the retention procedure can check and remove unreferenced payloads. Only a verified receipt can establish observed availability. |
| Snapshot history transaction | A committed `history_apply` receipt binds version deltas and its snapshot. Retry of the same tuple performs no extra insert. On transaction failure restore the pre-run state and keep the recognized source attempts. If source history is accepted but a later Gold step fails, keep it as valid observation evidence. |
| Private release installed, current pointer still old | The next build that produces the same ID re-hashes the installed copy and reuses it or moves it to `releases/.failed/`. Check parent and scope under the writer lock before advancing the private pointer. Preserve the current release if verification fails. |
| Private pointer replaced | Observe the committed, readable private release and atomically write `ready_at_utc` after the pointer swap. A missing readiness receipt is repaired using the time of recovery observation. Research selects only eligible ready manifests by ID. Earlier releases and sealed study inputs remain immutable. Record withdrawals from operational selection with their own timestamps. |
| Public approval and exposure record written, pointer still old | Check exact candidate files and expected generation again under lock. Store the exact candidate’s public slice index and evidence before changing the served pointer. If the outcome of an interrupted promotion is uncertain, include the possibly visible slices in subsequent disclosure checks. |
| Public pointer replaced | The pointer is the serving commit. Write the new generation using a temporary file in the pointer’s directory, flush it, use `os.replace`, and flush the directory. A reader sees a complete old or new manifest and resolves only that immutable bundle. Reconcile missing run receipts from the pointer and linked publication decision. No separate mutable database field controls the version served. |

Readers load and validate the pointer once per request. Preserve in-flight and current/previous releases during retention. Treat bad hash, missing artifact, unexpected public schema or incompatible generation as a release failure. A user-facing status may show the last validated release and a stale or unavailable view. Rollback checks the prior version against the current publication policy and exposure ledger. Retention never removes the current or previous release of either channel, a release pinned by a registered protocol, or anything listed in the latest verified backup. Other releases and staging may expire under the retention policy. Probes verified visibility around a process exit. A full host or power interruption remains part of later deployment testing.

### Public pointer and manifests

The public pointer contains only safe routing fields. Private manifests supply snapshot IDs, policy and algorithm versions and restricted lineage. A public manifest exposes study scope and approved provenance links, per-file digests, suppression and metric versions, availability, and completeness summaries. It carries no raw path or row identifiers. Keep compile-time column allowlists for each artifact.

```json
{
  "schema_version": 1,
  "public_release_id": "<manifest-and-artifact-digest>",
  "published_at_utc": "2027-02-02T04:15:00Z",
  "generation": 8,
  "manifest": "releases/<public-release-id>/manifest.json",
  "manifest_sha256": "<full-sha256>"
}
```

## 7. Descriptive research and analytical contracts

Maintain versioned definitions in one registry. Bind each entry to a SQL artifact, release schema, output types, required source and coverage policy, denominator metadata, permitted filters and display/rounding rules. Keep metrics for the research report and dashboard on the same definitions where they express the same cohort. Use exact counts and decimal sums in aggregates. Weighted means use score sums and scored counts. Distinct facility counts require a precomputed population at the desired grain and cannot be summed across overlapping groups.

| Metric and key | Calculation and display rule |
| --- | --- |
| `inspection_monthly` keyed by `(month, approved_visit_type_slice)` | `recorded = COUNT(*)`, `scored = COUNT(score)`, `score_sum = SUM(score)`, `mean = score_sum / scored`. Return null when the denominator is zero. A missing source month gets a coverage state with visible gap. Show partial periods as partial alongside their observed counts. |
| `score_distribution` keyed by `(period, score_band)` | Number of valid scored visits in each registered interval. Intervals are left-closed and right-open, with the maximum scale value included in the final band. Use the same visit selection and scored denominator as the corresponding overview. |
| `violation_pattern` keyed by `(period, normalized_code)` | Count recorded violation rows and distinct approved facilities. Denominator for a known-code share is all selected known-code rows. Also show missing-code count and denominator of all selected violation rows. Freeze code crosswalk versions by period. |
| `inventory_type_summary` keyed by `(inventory_as_of, period, facility_type)` | Use a contemporaneous verified category where the use case requires historical composition. Label matching a current inventory with its inventory date and share of coverage. Keep unmatched facilities visible in denominators or in the relevant unknown group. |
| `geography_summary` keyed by `(boundary_version, period, geographic_group)` | Use validated geocoding only, countywide reference coverage, and scope-specific counts. For current inventory maps, use inventory metadata as of the shown capture. If historical matches lack evidence, omit that slice. |
| `source_reliability` keyed by `(source, published_status_time)` | Last accepted check, latest available event date, completeness status, total and scored definitions where applicable, and published warnings. Keep row exceptions and detailed receipts private. |

The statistical report should supply effect sizes, facility-block uncertainty, inspection- and facility-weighted results, adjustment variables, complete denominators and cohort versions. Freeze priors and decisions before confirmatory analysis under the [statistical programme](../PROJECT_PLAN.md#6-statistical-research-programme). Use Statsmodels for prespecified regression and SciPy for diagnostics, with Holm correction for the planned family of tests. For source population sensitivity, generate `latest`, `observed_history`, `high_coverage`, and `stable_panel` result tables from the same definitions, then explain population and estimate changes. Track attrition at the source, month and facility grain, with independent contemporaneous roster comparison where available. For conclusions affected by source revisions, retain as-observed and corrected results under separate release IDs. Report limits of the measured population and scope of any trend.

## 8. Point-in-time prediction data

### Cohort and clock boundaries

The prediction origin `origin_utc` is local midnight in `America/New_York` at the start of the origin date, stored with that local date. `research score` runs in the window `[origin_utc − 24 h, origin_utc − 15 min)`. It pins the latest private release with `ready_at_utc` before scoring starts, scores both registered models and seals before `origin_utc − scoring_lead_minutes`. Require `observed_as_of` provenance and an approved study scope. Confirm source completeness for the inspection history and any other feature inputs used by the protocol. Record the origin, actual scoring time and sealing time. Record an origin as missed if the worker lacks an eligible ready release or cannot seal in time. Replaying a past origin for retrospective analysis creates a separate artifact and evidence mode.

The returning cohort includes a verified facility identity with at least one scored routine inspection in the 24 calendar months prior to origin, excluding confirmed exits already known at the cutoff. Retain otherwise eligible facilities with unmatched inventory and report their coverage. Evaluate a separate cold-start cohort from the valid as-of inventory where no usable routine score is available. Distinguish recently opened facilities when independently supported, and record stale and ambiguous histories separately. Exclude unverified successor identities from the original facility episode. Enumerate the eligible set before generating scores so missed predictions, unresolved outcomes and coverage have denominators.

Set `horizon_start = origin_date` and `horizon_end = origin_date + 179 days`, both inclusive. Features use `event_date < origin_date`, so features and outcomes partition time and a visit on the origin date is an outcome. The default label grace is 28 calendar days, with any justified revision up to 56 days locked before the study. `evidence_cutoff_utc` is local midnight at the start of `horizon_end + grace_days + 1 day`, converted to UTC. Versions count only if received strictly before it, and evidence records only if recorded strictly before it. For the origin of 1 January 2027 the horizon ends on 29 June 2027 and the cutoff is 2027-07-28T04:00:00Z. Exact cutoff boundaries and DST changes belong in the date tests.

### Version selection and feature contract

Select the latest **available version of a visit at the cutoff before filtering its event date**, then require the selected state to be admissible and the event date strictly prior to the origin’s local day. Filtering on event date first can resurrect an older version after a correction moved the visit outside the feature window. A valid label-time correction never changes an already materialized feature row. For features, use only versions in the pinned release’s evidence prefix. If a historical row disappeared with unresolved status, track the coverage change and keep its value out of the primary feature. Where the event and score have verified continued validity as of the origin, prior observations can remain eligible even after administrative removal. Terminal publication or correction evidence received after the origin cannot change that decision.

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

Run the query in a UTC DuckDB session with the pinned release’s `history_position_max`. Rank each `visit_key` before filtering facility, state or date, so that neither a correction nor a key reassignment can bring back an older version. `admissible_visit_versions` ([contracts §7](implementation/CONTRACTS.md#version-history)) adds each version’s `ready_at_utc`. Every row has a non-null `visit_key`, so ranking cannot merge visits. Early development uses the `event_order_only` view instead: snapshot-local keys, one version per visit and an assumed availability lag, with that evidence mode on every derived row and report.

| Feature | Exact first-release definition |
| --- | --- |
| `last_routine_score` and `days_since_routine` | Latest verified scored routine visit before the origin. Use authenticated chronology for ties. When distinct same-day visits have different scores and the order is unresolved, mark last score unknown. Date-based recency can remain valid. |
| `mean_score_365d`, `min_score_365d`, `sd_score_365d` | Score summaries over event dates in `[origin_date − 365 days, origin_date)`. Standard deviation requires at least two scored observations. Export matching count and a missingness indicator. |
| `score_trend` | Slope in score points per 30 days using the last three or more verified distinct dated routine scores in the configured 365-day window. Require three distinct dates, aggregate ties by date for this statistic and cap the lookback at the last five dated values for the first model. |
| `routine_visits_365d`, `followup_visits_365d`, `scored_routine_365d` | Counts by verified visit type from versions that satisfy the same cutoff. Verify that the scored routine count is a subset of routine visits. |
| Calendar and coverage features | `origin_month`, `available_history_days`, observed prior acquisition gaps, and known-score flags. Use the registered calendar and source versions. Identifier values are carried for grouping and lineage. Exclude them from the feature matrix. |
| Optional approved features | Historically attributable facility category, coarse geography and lagged facility-period violation summaries. Validate date alignment, missingness and stability first. Begin modelling with score history, visit frequency, recency and calendar only. |

Use null for a missing measurement and zero for a verified count of zero over a window with suitable source coverage. A history gap may make a count unknown. Derive model missing-value indicators in the registered feature spec. Preserve untransformed values to audit imputation later. The feature validator checks every family’s latest event date, latest contributing availability and input release. A synthetic future feature must fail the allowlist or the availability check. A later correction of a pre-origin date must leave the sealed feature artifact hash stable.

[Contracts §10](implementation/CONTRACTS.md#10-research-files) lists the research files with their keys and columns: eligibility, features, feature provenance, predictions with their score receipt, labels, adjudication records and split manifests. Each origin file is keyed by `(origin_date, facility_id)` plus its version column and records the pinned input release and evidence mode. Excluded, scored and unresolved counts are reported for every origin.

### Outcome adjudication

Reconstruct the source history for the enrolled facility from complete inspection observations received by the frozen evidence cutoff. Use the same verified episode throughout the follow-up. The label job reads evidence files with explicit as-of times. Adjudication evidence records are immutable JSON files under `private/research/<protocol_id>/adjudication/` with the assertions `ADMIN_REMOVAL_VERIFIED`, `VOID_EVENT_VERIFIED`, `SCORE_WITHDRAWN` and `CONFIRMED_EXIT`. The maintainer records them, and the independent reviewer reviews every record that changes a label and every contested case. Reports or manual judgement created after that cutoff may only use the frozen evidence; information learned later belongs to a second label vintage. The resulting table records what source observations support the earliest event and why it was scored, unresolved or unobserved. The decision rules below implement the [approved adjudication policy](../PROJECT_PLAN.md#outcome-adjudication).

```text
1  coverage    material capture gap before the evidence cutoff              -> COVERAGE_GAP
2  candidates  latest visible version of each visit seen for the facility;
               routine type, event date in the horizon, no VOID_EVENT_VERIFIED
3  exit        CONFIRMED_EXIT before the earliest candidate                 -> CONFIRMED_EXIT
4  no visit    no candidates                                                -> NO_OBSERVED_VISIT
5  order       two or more candidates on the earliest date                  -> UNRESOLVED_ORDER
6  identity    earliest candidate AMBIGUOUS                                 -> UNRESOLVED_IDENTITY
7  withdrawal  earliest candidate ABSENT without ADMIN_REMOVAL_VERIFIED     -> UNRESOLVED_WITHDRAWAL
8  withdrawn   SCORE_WITHDRAWN and no later scored version                  -> UNRESOLVED_SCORE
9  missing     score_status other than SCORED                               -> UNRESOLVED_SCORE
10 outcome     OBSERVED, label = 1 when score < threshold_below, else 0
```

[Contracts §11](implementation/CONTRACTS.md#11-labels-and-adjudication-evidence) states these rules exactly. `OPEN_HORIZON` appears only in readiness reports for origins that have not matured, and `research label` exits 3 with `LABEL_NOT_MATURE` before the cutoff.

A gap is material when more than `material_gap_days` (default 14) pass without a corroborated inspections capture inside `[origin_utc, evidence_cutoff_utc)`, counting from the origin to the first capture and from the last capture to the cutoff. A clean later export can restore evidence of surviving rows and still leave uncertainty about intervening withdrawals. A missing or unresolved score on the earliest qualifying visit stops target selection. A later scored visit can take over only after a `VOID_EVENT_VERIFIED` record shows the earlier event was itself invalid. Score replacements from verified corrections alter the accepted value, and date or type changes force rechecking first-visit order. When an administrative removal is verified, the visit’s last present version stands. Unknown feed absence and withdrawn score evidence remain unresolved. Keep the original and adjudicated scores separately in evidence. Record a documented closure before any qualifying visit as an exit without a binary label.

For a January enrolment, a 92 in March followed by an unexplained May disappearance is unresolved at maturity. If the removal is verified as administrative and the same visit and score are independently supported, the 92 remains a positive outcome. A supported correction to 97 before maturity yields a negative outcome even if a later feed published a different score. Use score or visit status alone for these rules, and blind adjudicators to candidate and baseline probabilities. Retain audit links for contested decisions. [Measured fixture results](#14-feasibility-probes). `REFERENCE_CASES.json` holds 16 label cases: these three plus an origin-day visit, a follow-up before the routine visit, a type corrected to follow-up, evidence recorded after the cutoff, a withdrawn score with a replacement, a reassigned identity and others.

## 9. Models, statistics and research lifecycle

### Development, fitting and validation

1. From the explicit study eligibility and labels, build dated rolling split manifests. Each fold’s `fit_date` is its first evaluation origin. Training and calibration rows need `evidence_cutoff_utc` on or before `fit_date` at local midnight, which with the default protocol is a gap of at least 208 days between the last training origin and the first evaluation origin. Verify that training and test share no `target_visit_key`. Keep the final retrospective block aside from model and feature selection and treat previously studied periods as development evidence. A separate new-to-data assessment measures cold-start transfer.
2. Fit comparators on the same evaluable cohort. Begin with development prevalence, then single-feature logistic mappings from last routine score and trailing mean score to a probability. For a comparator with unavailable score history use the frozen training prevalence, with fallback counts reported. Select the strongest comparator by aggregate paired temporal Brier loss on development folds. Use a deterministic simplicity preference to break ties before seeing test data.
3. Fit a small regularized logistic candidate with imputation, missing indicators and scaling, then a shallow tree with median imputation and missing indicators. Initial development grids can use logistic `C` values 0.1, 1 and 10 and tree depths 2 and 4 with minimum leaf sizes of 50 and 100. Adjust grids only inside the development protocol as sample and prevalence warrant. Encode any approved categories inside the pipeline and fit transformations on fold training only. Add an ensemble only if baseline comparisons and the data justify it.
4. Evaluate identity calibration against sigmoid calibration fitted on disjoint later development data or validated temporal out-of-fold predictions. Fit the underlying estimator only on its allowed training inputs, then fit the calibration map on the reserved composition. Freeze whether the returned probability uses calibration. Isotonic is a later development choice with enough events. Holdout labels stay outside these choices. [Chronological validation](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.TimeSeriesSplit.html), [probability calibration](https://scikit-learn.org/stable/modules/calibration.html).
5. Report Brier loss and paired Brier skill against the frozen development baseline, average precision with prevalence, precision and recall at a development-fixed threshold, balanced accuracy, F1, confusion counts and calibration with bin support. For a separate simulated record-review K, start feasibility at 5% of scored eligible records per origin, rounded up, with a deterministic tie order independent of labels. Freeze the capacity before prospective prediction. Rank all scored eligible records, then report the number selected, confirmed yield among selected, observed precision and recall, and follow-up coverage. Non-scored and unresolved counts remain visible in the coverage table.

Use `mean((p − y)^2)` for Brier loss with equal weights per evaluable returning facility-origin row. Brier skill is `1 − model_loss / reference_loss`, calculated over paired records. A zero reference loss makes the skill unavailable. Use the same calculation for deterministic fixture expectations. Recompute skill in a fixed-seed paired facility-cluster bootstrap, keeping repeated target outcomes together in the same facility cluster. An initial reference implementation can use 2,000 bootstrap replicates and the 2.5th and 97.5th percentiles after validating the interval design in the feasibility study. Save effective counts, resampling seed and interval method. Report sensitivity with one earliest eligible forecast per visit and, where enough origins exist, non-overlapping 180-day windows. Compute calibration gap as `mean(p) − mean(y)` with a facility-cluster bootstrap interval. Estimate calibration slope on the logit scale, clipping probabilities to `[logit_clip, 1 − logit_clip]` (default `1e-6`) for the logit only. A constant or separated forecast with unidentifiable slope has an explicit unavailable value.

### Prospective acceptance and selection bias

Register one candidate, one strongest baseline and the protocol version before prospective scoring. Use the [plan’s numerical rules](../PROJECT_PLAN.md#confirmatory-acceptance-and-stopping-rules) in a versioned protocol file. These include a paired 95% lower Brier skill bound above 0.02, an interval spanning at most 0.06, 1,500 unique adjudicated visits from at least 500 facilities including 150 unique positives and 150 unique negatives, at least 60% overall follow-up and 50% at adequately sized origins, scoring coverage of 95% with the required origin counts, calibration gap and slope safeguards, and the prespecified robustness analysis. Use six registered monthly origins with six pre-scored reserve origins and a single unblinded readout. Extend only under the blinded sample-size and scoring criteria. The elapsed maximum is approximately 19 months from the first cutoff, including the final horizon and grace. A reversal is a Brier skill point estimate of zero or less in the unique-visit or non-overlapping-window sensitivity, and it blocks the affirmative claim. The non-overlapping check needs origins at least 180 days apart, so it exists only in a 12-origin readout. Set the follow-up coverage floors from the Gate B development estimate before registration: the archive suggests that 54% to 77% of facility-origins have any scored visit within 180 days, before exits and unresolved outcomes, so the default 60% floor can fail for structural reasons. An extension can only cure sample-size or scoring shortfalls, because adding origins cannot raise a coverage rate.

Publish a private study evidence table with columns for screened, eligible, scored, open, observed valid score, unresolved score or withdrawal, coverage gap, confirmed exit and mature no observed visit, stratified by origin and supported groups. Reconcile these counts to all enrolled respondents. Compare observed and unresolved groups on prior scores, visit frequency, category and history depth. Fit the planned descriptive observation model conditional on measured prior attributes and use facility-aware uncertainty. For verified visits with missing scores, add the prespecified missingness bounds and observation-weighted sensitivity where identified and documented. Keep cases without an observed visit in the coverage report. Model probabilities apply to the observed target definition. Report conditional scope, including sparse categories and weak follow-up, beside study metrics.

### Registry and controlled scoring

Track `model_version`, study/protocol ID, artifact hash and serializer, feature and label manifests, training cutoffs, data mode, split, code revision, dependency lock digest, seeds, configuration, comparators, metric tables, reliability curves and model card. The registry holds `experimental`, `validated`, `rejected` and `retired` transitions with reviewer, approval scope, date, reason and evidence. A separate logged permission for shadow scoring allows the frozen experimental candidate into the research job. It conveys no prospective validation. Load only verified, trusted local artifacts produced under the same environment, and verify artifact hash and compatibility before deserialization. [scikit-learn persistence considerations](https://scikit-learn.org/stable/model_persistence.html).

For a batch prediction, check both model and feature schema versions, prior approval, `origin_utc`, readiness, freshness, cohort coverage and all seal times. Score both models against the same pinned feature set and write one immutable batch receipt. Re-running matching inputs yields one logical record per origin, facility and model version. Retraining or recalibration produces a distinct experiment and leaves the registered pair sealed. Monitor feature drift and scoring coverage at each cutoff, then evaluate calibration and performance from matured labels. Published aggregate results require independent verification and release approval. `research score` is idempotent: when a sealed batch exists for the protocol, origin and model pair it returns that batch’s receipt with exit 0, and it discards an unsealed partial batch. The scheduler starts scoring at `origin_utc − 24 h` and retries every 10 minutes after exit 75 until the seal deadline. No refresh starts inside a scoring window.

## 10. Dashboard and public disclosure

### Public interface contract

The dashboard starts with the Overview and Data reliability pages. Add Violation intelligence, Geography and Predictive research over approved published tables when each corresponding analytical package is verified. Workload forecasting can be added if the optional module qualifies. Layout each analytical page with a release and freshness bar, applicable period and approved categorical filters, a chart and data table, definitions and a filtered aggregate download. Report missing, sparse, pending, stale and failed refresh states explicitly. Accessible tables offer the chart’s approved values with descriptive labels. Use the project’s aggregate title and attribution in the header and footer. [Accessibility criteria](https://www.w3.org/TR/WCAG22/).

| Public artifact | Contents |
| --- | --- |
| `manifest.json` | Release ID and status, acquisition period, data and metric versions, suppression policy version, audience, report links and hashes for listed artifacts. |
| `metrics.json` and `filters.json` | Metric definitions, allowable `slice_id` values per view, their cohorts and UI labels. Each queryable slice is part of the approved aggregate bundle. |
| `views/inspection_monthly.parquet`, `views/score_distribution.parquet`, `views/facility_type_annual.parquet` | The v1 slices, which cannot produce small cells: countywide month and year, visit type, and facility types with at least 10 facilities in every published year ([contracts §12](implementation/CONTRACTS.md#12-public-bundle)). |
| `views/violations.parquet`, `views/geography.parquet` | Later slices, added only after their categories and geography pass the disclosure rules and have adequate source evidence. |
| `views/research_summary.parquet` | Aggregated cohort evidence, metrics, intervals, prospective status and synthetic or summarized failure cases. |
| `views/source_reliability.parquet` and `status.json` | Aggregate data health and sanitized latest-run status. A failed attempt can update status without updating the release pointer. Show its time beside the release’s own data vintage. |
| `csv/<view>.csv` | The same rows as each Parquet view, served as the dashboard’s downloads. The folder is `csv/` because the repository ignores `downloads/`. |

Each public view uses explicit columns for `metric_id`, `slice_id`, dimensions such as `period_start` or approved region, `value`, optional permitted numerator and denominator, optional interval, `value_status`, and display vintage. States are `released`, `suppressed`, `no_records`, `unknown`, `partial`, or `pending`, with short safe explanations. Use fixed strings for metric IDs and dimensional combinations. UI filters select pre-approved cells. A date slider selects displayed periods from the release and cannot request an unapproved nested total. Cache decoded data by public release ID and view name. Read `current.json` once per rerender and use that bundle for every output, including downloads. If an input filter is unavailable in a new release, fall back to a valid scope and explain the change. [Streamlit cache keys](https://docs.streamlit.io/develop/api-reference/caching-and-state/st.cache_data). [Contracts §12](implementation/CONTRACTS.md#12-public-bundle) fixes the view columns, the v1 slice catalog and the pointer and status formats.

### Disclosure design and acceptance

Threat model. The source feeds already publish facility names, addresses, inspector names and per-visit scores, so holding descriptive values back across releases protects little that is not already public. The 10-facility floor still applies to every cell. The public product must not add establishment-level outputs (rankings, profiles, facility-level predictions or labels), and it must not reveal values derived from restricted research data: predictions, labels, adjudication states and eligibility. The rules below, D1–D4 in [contracts §13](implementation/CONTRACTS.md#13-disclosure-rules), follow from that.

Compute an internal disclosure index with contributing facility IDs and contribution counts or measures per candidate cell. Assign `facility_count` from distinct verified contributors after filtering. Apply the initial floor of **10 distinct contributing facilities** at the finest public cell, including sensitive numerator and denominator subsets. When source identities are uncertain, accept only a defensible lower bound on distinct establishments or suppress the cell. Treat many inspections of one facility as one contributor for the count rule. A valid suppression applies to the value, counts, confidence interval and export fields that could reconstruct it.

Start with fixed, non-overlapping published period groups and approved category hierarchies. If exactly one child of a released total is suppressed, also suppress its smallest released sibling, and suppress a total below the floor together with all its children. Share suppression decisions across all views with the same cohort. Merge a facility type that falls below the floor in any published year into `OTHER_TYPES`. Round or suppress derived measures consistently with related counts and means. Flag dominance and test whether a single facility’s contribution could be inferred even when a cell has enough facilities.

Before each release, compare research cells with their latest published values in the ledger (`private/ledger/public_exposure.csv`, with the private contribution index under `private/ledger/contributions/`). When a research cell’s change is attributable to fewer than 10 facilities, hold the previous value and its vintage. Descriptive cells are not held across releases: the feeds already publish the underlying visits, and holding them would freeze most historical corrections at their first vintage. Their corrections appear in the next release with that release’s vintage. Continue to check overlaps, complements, charts, the report and CSV together, and evaluate combinations of overlapping permitted filters against fixtures before extending the slice catalog. [Statistical disclosure control guidance](https://analysisfunction.civilservice.gov.uk/policy-store/statistical-disclosure-control-for-tables-produced-from-surveys/).

## 11. Deployment, operations and security

### Deployment topology and observability

Prepare two container roles from the locked repository. The **worker** runs the CLI at scheduled times as an unprivileged user and mounts the private workspace and publication volume writable. The **dashboard** runs Streamlit with only the public volume mounted read-only. Its health check verifies a usable active manifest or a deliberate pre-release empty state. The scheduler runs the weekly refresh and, for each registered origin, starts `research score` inside its scoring window and retries after exit 75. It forwards exit status and structured logs. Keep secrets out of images, artifact manifests, command lines and notebooks. If a source credential is ever needed, supply it from a secret store with the worker’s narrow scope. Only the acquisition process needs upstream network access. Run an offline container smoke test with fixture inputs and process-level network restrictions in CI.

Emit JSON events for `run_started`, `snapshot_accepted`, `source_rejected`, `quality_blocked`, `private_release_ready`, `public_release_activated`, `run_failed` and `run_completed`. Include run ID, approved scope, stage, source where applicable, event type, timestamp, warning count and reason code. Include per-source validated row and volume measurements. Track acquisition duration, result age, accepted rows, distinct facilities, missingness, coverage and quarantine rates. Add resource usage and public refresh latency. Model monitoring records data drift and prediction coverage before outcome maturity, then error and calibration once labels mature. Keep alerts and operational logs private and omit raw inspection values from log fields.

### Budget and operating policies

| Limit | Default implementation and action |
| --- | --- |
| Raw and retention | **32 GiB** raw primary storage and **24 months** of ordinary weekly raw observations. Preserve pinned evidence for active studies and verified outputs through the required retention period, at least 12 months after the applicable final report. Deduplicate by content and verify bytes before deleting an eligible unpinned copy. |
| Staging, derived, backup | Cap staging at **12 GiB**, derived and registry storage at **8 GiB**, and backup at **64 GiB**. Track actual allocated bytes and reserved capacity separately. Keep the approved public bundle and its predecessor, a compact disclosure ledger, verified copies of research pins, and a tested catalog backup. |
| CPU, memory and concurrent work | Worker reference environment is **4 vCPU and 8 GiB**, with a **4 GiB** hard job memory ceiling and one heavy job at once. Use a DuckDB memory budget below the process cap, starting at **2 GiB** and at most four DuckDB threads, with bounded temporary data inside the staging quota. Reserve headroom for the parser and Python process. Dashboard limit is **2 vCPU and 2 GiB**. |
| Deadlines and acquisition | Aim for a **15-minute** offline rebuild and report. Stop a refresh after **45 minutes**. Allow at most three attempts per source, with a ten-second connection timeout and an eight-minute limit per attempt. Cap input at **512 MiB** per source and **1 GiB** for the candidate set. Use a monotonic watchdog and explicit byte and page counters. |
| Research compute and cost | At most **60 minutes** per training run and **8 vCPU-hours per month**. Bound parallel search inside the worker quota. Cap hosted training at **USD 10/month**, dashboard at **USD 15/month**, storage and transfer at **USD 5/month**, and total paid recurring cost at **USD 30/month**. Use the documented local deployment when the proposed host exceeds budget. |
| User-visible response | Target warm p95 below two seconds for the representative aggregate-query workflow. Benchmark time to load a bundle, filter a period, and export a typical CSV separately on the reference host. |

Warn at 80% of storage or spending limits and when projected use exceeds available headroom. Block new work before crossing its safe cap. An interrupted transfer or run keeps the previous verified release. Display a warning after one missed refresh and stale state after two, subject to the validated source cadence. `public/status.json` carries `data_vintage_utc`, `last_attempt_at_utc`, `last_attempt_status`, `last_good_at_utc`, `last_good_public_release_id` and a sanitized warning, and is replaced atomically through a temporary file and `os.replace`. Charts show the data release’s own source date beside any refreshed status. After a resource failure, verify what committed, reconcile state, discard or expire eligible staging and retry only within the policy budget.

### Backup and rollback

Take catalog backups while the writer is quiescent and verify checkpoint consistency before copying. Back up selected raw content, immutable private and public manifests, private research and model evidence, and the public exposure ledger. Encrypt private backup storage with established platform controls. Store the backup copy in a distinct access boundary. A restore starts in an isolated workspace, verifies artifact digests and schema versions, opens the catalog, runs data reconciliation and checks that the approved pointer resolves. The initial recovery objective is restoration of the latest approved release within two hours on the reference environment. Record the achieved recovery point and time in a drill. `backup --to DIR` and `restore --from DIR` implement this ([contracts §15](implementation/CONTRACTS.md#15-backup-and-restore)). A restore passes only if every listed file is present, every digest matches, every pinned payload exists, the current private and public releases verify, and a replay reproduces the current release’s content digest and report hashes. Negative drills must fail with their reason codes: a corrupted file, a missing pinned payload and a non-empty target. A rolled-back public bundle still needs valid disclosure status and an auditable decision. Preserve the original sealed research artifacts during restore and rollback.

## 12. Approval and evidence contracts

The private build receipt says which input snapshots and rules produced a verified release. A public approval identifies the exact candidate, data and disclosure evidence, independent check receipts required for the claims, status of prospective research, allowed audience, decision owner and time, intended prior public generation and rollback reference. Persist a public attribution statement and a versioned release manifest with the code, lock, sources, artifacts and checks. If new evidence invalidates a finding, record the affected claim and replacement or withdrawal decision, then recheck any corrected bundle.

| Release scope | Required evidence and action |
| --- | --- |
| Private trusted data | All blocking source, history, reconciliation and integrity checks pass. Artifact and pointer recovery tests support operation. Reject an incomplete or corrupt candidate. |
| Public descriptive product | Private data verified, key analytical claims independently reconstructed, approved aggregate schemas, successful disclosure tests and no material security or accessibility blocker in the released scope. |
| Retrospective model study | Versioned cohort, feature, label and split evidence, reproducible baselines and leakage audit, with the evidence mode and limitations stated. Prospective status can be pending while verified descriptive or retrospective findings are released. |
| Prospective model claim | Frozen protocol and sealed forecasts, matured adjudicated outcomes, numerical criteria and independent reproduction all pass. Inconclusive or negative studies can publish their verified results and retain the baseline. |

Apply the [plan’s go/no-go policy](../PROJECT_PLAN.md#release-decision) when checks cross scope boundaries. Public publication needs its own approval evidence after a private data run. A model that passes the study receives a validated research status for its registered cohort, with aggregate-only presentation and research decision support as the operational bounds.

## 13. Implementation sequence and contract tests

### Build order

| Work package | Concrete deliverable | Exit condition |
| --- | --- | --- |
| A1 · Runnable foundation | Scaffold the typed package, CLI and dependency lock. Check in the exported demo fixture (`check_examples.py --export`), and implement the input manifest, workspace layout and run receipt contracts. Implement the fixture transport and deterministic paths. | A clean environment runs `wake-inspections run --profile fixture` and saves one source receipt per feed with reproducible identities, terminal status and zero upstream requests. |
| A2 · Trusted warehouse and release | Add the verified source adapter, structural checks, source-specific keys, typed Silver, version diffs, independent Gold facts, coverage ledger, and private candidate and pointer. Start weekly raw capture at the end of Step 2 on the always-on host. | Verified initial real snapshot set, logical reconciliation, safe replay and injected-failure recovery. Key instability is surfaced and remains scoped. Fixture and replay use the same build contracts. |
| A3 · First analytical slice | Implement `inspection_monthly`, quality and source-reliability exports, disclosure-authorized fixture bundle and a basic dashboard entry. | Verify the CSV result and its Gold denominator independently from raw fixtures. Dashboard and CSV download return the same approved slice. |
| B1 · Research data contracts | Implement origin clock, eligibility, selected as-of versions, feature registry, source-bias outputs and adjudication. Write the study fixtures before modelling. | Exact feature and label agreement on the cases below. Feature artifacts survive future-data mutation tests. Population, event count and maturity evidence support a readiness decision. |
| B2 · Reproducible study | Build split manifests, prevalence and score baselines, model calibration, uncertainty and observation-bias reports, registry states, and a frozen shadow protocol when feasible. | Locked rerun verifies data mode, model comparison, registry transitions and prospective approval conditions. A retrospective or baseline-only report is publishable when its scope qualifies. |
| C · Professional product | Extend approved dashboard pages, container roles, scheduler and runbooks, resource guardrails and recovery drill. Test CSV and chart consistency, accessibility and disclosure composition on the public bundle. | Tested clean install, refresh, status rendering, backup and rollback. Verify p95, resources and costs on the target host. |
| D · Independent release review | Reconstruct selected source sets and analytical claims from raw inputs with separate reference code. Reproduce the model evidence available at release and sign the scoped go/no-go decision. | Independent receipt, evidence manifest, technical report and reproducible demo. Prospective readout and review use their own calendar and release decision. |

### First runnable fixture

Use 30 synthetic facilities in one month, with one accepted routine visit and one inventory row per facility. Write the dates in the live feed’s form, `2024/02/01 00:00:00+00`, and the type as `1 - INSPECTION`. Assign 10 visits a score of 94, 10 a score of 98, and leave 10 scores blank. Supply a structurally valid violation fixture at its independent fact grain. The inspection metric must return **30 recorded**, **20 scored**, **10 unscored**, score sum **1920.00**, and mean **96.0000**. Each score group and the unscored group have at least 10 distinct facilities in this fixture. The disclosure cases in `REFERENCE_CASES.json` exercise suppression, complements and differencing. Use the same public aggregate schema and rendering logic with visible synthetic-data status.

Verify the monthly output directly from raw fixture rows before implementing the remaining charts. Exercise the normal CLI, workspace, reconciliation and public manifest entry points. Pair each new stage with its smallest useful fixture and carry forward the semantics of the earlier prototype's SQL answers with their original denominators and limitations.

### Fixtures and checks to implement

| Test | Minimal fixture and expected behaviour |
| --- | --- |
| `test_snapshot_integrity_and_completeness` | The 12 acquisition scenarios in `REFERENCE_CASES.json`: a clean set, a dropped final record, a cut final field, an unclosed final quote, count drift during the pull, missing and duplicate headers, a wrong row width, a hash mismatch, invalid UTF-8, an empty source and a structural-only capture. Each rejection carries its reason code, and a failed capture leaves the previous pointer and raw pins readable. |
| `test_replayed_snapshot_does_not_duplicate_state` | Reapply the same input manifest, then the same bytes under new snapshot IDs. Both runs end `NO_CHANGE` with unchanged fact and version counts, and the second observation has its own receipt. |
| `test_corrected_event_versions` | An original score of 97 is observed before the January cutoff, and a corrected score of 93 is observed after it. January features keep 97 and a later origin sees 93. A changed event date cannot resurrect a superseded version. |
| `test_unstable_source_ids_and_scope` | Move an object ID to another facility, and drop a row from a structural-only capture. The first gets `KEY_REASSIGNED` and stays `AMBIGUOUS`; the second records no absence. |
| `test_fact_grains_and_denominators` | Two inspections and two violations share a facility and date. Assert two rows in each independent fact and one facility-period row per aggregated stream. The expected aggregate has two visits and two violation records. Test a blank score, zero score, missing code and unmatched inventory. |
| `test_label_adjudication_matrix` | The 16 label cases, including the March 92 disappearance, verified administrative retention, a correction to 97, an invalid first visit, an unscored first visit, a same-day ambiguity, a confirmed exit, a coverage gap, a late arrival, an origin-day visit, a follow-up before the routine visit, a type corrected to follow-up and evidence recorded after the cutoff. Keep the binary label null for every status other than `OBSERVED`. |
| `test_origin_readiness_and_temporal_splits` | A version ready exactly when scoring starts, a visit on the origin date, late source evidence, and a shared visit in training and evaluation rows. Reject a training row whose evidence cutoff falls after the fold’s `fit_date`. |
| `test_probability_metrics_and_outcome_reuse` | One visit predicted at three origins, and one facility with two target visits. Check Brier skill under facility-month and unique-visit weighting, unique visit and facility counts, and the calibration gap. |
| `test_transaction_pointer_and_recovery` | The 12-run sequence in `REFERENCE_CASES.json`: failpoints after staging, after install (with the installed copy corrupted) and after the pointer swap, and a held lock. Recovery records `DISCARDED_STAGING`, `QUARANTINED_RELEASE` and `COMPLETED_READINESS`, and the concurrent run exits 75. |
| `test_public_aggregate_and_disclosure` | The disclosure cases: a research delta from one facility is held, a descriptive delta is released, a single suppressed child forces complementary suppression, and a total below the floor suppresses everything. Public files contain no facility or visit identifiers. |
| `test_budget_boundary_and_restore` | Simulate input exceeding cap, transient retry exhaustion and insufficient disk budget. Status records the bounded halt and the approved release stays readable. A restore passes its five checks, and the three negative drills fail with their reason codes. |

CI runs unit tests and a fixture-based integration build. Validate expected measures from raw fixtures using independent SQL or standard-library calculations in a separate test namespace. Add a container and browser integration check for end-to-end public states, CSV consistency and keyboard navigation. Run live provenance, resource and security checks with receipts before claiming the corresponding operating scope. Test numeric tolerance, date and time edge cases, and source coverage at the boundary that consumes them. `check_examples.py --accept` runs the command-level versions of these tests for Steps 1–4, 9 and 10 against the real CLI ([contracts §17](implementation/CONTRACTS.md#17-acceptance-commands)).

## 14. Feasibility probes

These probes ran in an isolated scratch workspace with synthetic inputs and a copy of the earlier prototype's files. They exercise individual mechanisms of the design.

| Probe | Executed result | Design implication and remaining verification |
| --- | --- | --- |
| Earlier prototype's DuckLake pipeline | Loaded the cached DuckDB 1.5.5 wheel and DuckLake extension on Python 3.14.10. The archived loader committed a 24-month fixture, rolled back an injected failure, treated identical replay as a no-op and rejected changed completed input. | Confirms that the archived prototype's loader still runs; the new package does not port it. The original source CSVs, catalog and live Gold comparison remain unavailable. |
| Synthetic CSV scale and Parquet | Generated **400,739** logical rows in three synthetic sources, **187,271,642** CSV bytes. On the local arm64 macOS host, DuckDB configured for at most four threads and a 2 GB memory budget took **1.347 s** for streaming hashes and the Python structural scan, **0.456 s** to materialize typed tables and **0.076 s** for the inspection aggregate and Parquet readback. Process peak RSS was **252.9 MiB**. The readback reconciled all 81,528 fixture inspections across 172 months. | Measured a native DuckDB scan and aggregate at the archived scale. The measurements cover synthetic local data and these stages. Live transfer, version history, full reporting and the Linux deployment need their own benchmarks. |
| CSV edge cases | Python and DuckDB agreed on ordinal and value for a BOM-bearing file with a quoted multiline field, an embedded quote and an identifier of `0001`. A cut on a complete row boundary remained parseable and failed an independent expected count. An unclosed quote failed strict parsing. | Test count or ID and transfer evidence independently of parsing. Preserve logical record ordinals and string identifiers. |
| First-slice metric | DuckDB returned 30 visits, 20 scored, 10 unscored, score sum 1,920 and mean 96 from the 30-facility design fixture values. Each score or missing-score group had 10 distinct facilities. | Provides a concrete aggregate and expected denominator for the first CLI and dashboard integration test. |
| As-of versions and outcomes | The DuckDB window chose score **97** at the January origin after a correction to **93** was appended, then chose 93 for later origins. A late January event stayed excluded at the February cutoff. The query excluded a visit corrected onto the cutoff day, a version available exactly at cutoff and a known absent version. The label fixture exercised seven cases (now 16 in `REFERENCE_CASES.json`), including unknown withdrawal, administrative retention, correction, invalid earlier visit and missing earlier score. | Rank versions by availability before event-date filtering and reconstruct labels from versions. Production ID stability, source semantics, administrative removal evidence and publication lags need live verification. |
| Release swap and writer lock | A child process exit before replacement left the old pointer readable. An exit after replacement left the new bundle readable. A concurrent reader observed valid pointers, and a second process could not take the held advisory lock. | Repeat on the deployment filesystem with the worker process and restoration checks. Host-level interruption and backup recovery remain operating tests. |
| Disclosure and metric weighting | In one fixture, both releases had **10** distinct facilities but only one contributor changed. The check blocked the change. In another, equal facility-month weighting produced Brier skill **+0.1270**, while one row per visit produced **−0.7931** on the same two facilities. | Require differencing checks in addition to the cell floor. Preserve the declared weighting and independently report unique-visit sensitivity. These are fixture calculations. |

An independent review on 21 December 2026 reproduced the archive figures, the reference checker’s byte-identical output on Python 3.11 to 3.13, the as-of query on DuckDB 1.5.5 and 2.0.1, and the pointer and lock behaviour. It could not rerun the DuckLake probe because the extension download was blocked. Its findings and their resolution are listed in [review resolution](implementation/REVIEW_RESOLUTION.md).

### Minimal probe reproduction contract

The scale probe builds three CSVs using sequential DuckDB ranges of 81,528 inspection, 315,059 violation and 4,152 inventory rows. IDs start at zero, facility IDs are six-digit strings, simulated event dates start September 20, 2012 and increment modulo 5,200 days, and synthetic comments have fixed lengths. Read each file with a byte hash and a logical CSV scan. Materialize typed projections with sequential `read_csv`, write the monthly aggregate with `COPY ... FORMAT PARQUET`, and reconcile counts from a fresh connection. The test used uniform synthetic payloads, so real fields, comments, drift and repeated history will affect costs and sizes.

For the temporal fixture, use an initial visit dated December 20, 2026, first available December 24 with score 97, and a January 10 correction to 93. Evaluate January 1, February 1 and March 1 local cutoffs. Add an inspection dated January 15 available February 2, and another visit revised to the cutoff day. For the release test, create two immutable bundles with known hashes and a current pointer. Terminate a child process immediately before and after its atomic replacement and verify bundle consistency from an independent reader. Turn these probe conditions into repeatable project tests as the associated modules are built.

Gate A requires an accepted live source set, verified key and publication contracts, and an independent full-volume rebuild. Gate C requires the locked Python 3.13 Linux container, browser rendering, workload benchmarks and failure and restore drills on the actual host. Gate D verifies the release evidence and any later prospective readout.
