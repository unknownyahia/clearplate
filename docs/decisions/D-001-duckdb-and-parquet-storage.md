# D-001: Keep history in DuckDB and Parquet, without a lakehouse format

| Field | Value |
| --- | --- |
| Status | Accepted |
| Decided | Before 21 December 2026, in the system design; built on 22 December 2026 |
| Part | Storage |
| Revisit when | The data no longer fits comfortably on one machine, or a second writer or host is needed |
| Related | [System design](../SYSTEM_DESIGN.md), [contracts §2](../implementation/CONTRACTS.md#2-workspace-layout) |

## Context

One maintainer runs the platform on one host. The three feeds hold about 83,000 inspections, 318,000 violations and 4,200 restaurants, and a full pull is about 190 MB. History must never change once written, every release must be verifiable and reproducible, and there is one writer.

## Decision

A private DuckDB catalog holds control data and the observation history. Accepted payloads go to a content-addressed raw store, analytical outputs are Parquet files, every release is immutable and verified by hash, and the public bundle is a separate allowlisted folder.

## Alternatives

### DuckLake, the earlier prototype's format

Why not: Its loader downloaded the DuckLake extension at run time, a dependency a scheduled job should not have, and the history the study needs (which version of a visit could be seen at which time) has to be modelled explicitly in either case.

### Delta Lake or Apache Iceberg

Why not: They are built for distributed engines and object stores. At this size they add tooling without a capability the project needs.

### DVC or lakeFS for data versioning

Why not: They version files or branches of a store. ClearPlate needs row-level visit history and verifiable releases, which the content-addressed snapshots and hashed releases already give, without another service.

### PostgreSQL

Why not: A server to run, secure and back up, for one writer and an analytical workload that DuckDB runs in-process.

## Consequences

A single writer lock serialises every command, a backup is a copy of files, and the platform scales to one machine.

## History

- Before 2026-12-21: set in the system design.
- 2026-12-22: built.
