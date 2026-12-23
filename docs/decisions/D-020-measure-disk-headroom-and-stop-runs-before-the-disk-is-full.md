# D-020: Measure disk headroom in weekly captures and stop a run before the disk is full

| Field | Value |
| --- | --- |
| Status | Accepted |
| Decided | 23 December 2026 |
| Part | Operations |
| Revisit when | The raw store is compressed or the workspace moves ([P-020](../problems/P-020-the-disk-would-fill-before-the-study-ends.md)), a capture's size changes by more than half, or `DISK_LOW` comes too late or too often to act on |
| Related | [P-020](../problems/P-020-the-disk-would-fill-before-the-study-ends.md), [P-019](../problems/P-019-the-figure-drew-parts-that-were-never-built.md), [contracts §3](../implementation/CONTRACTS.md#3-commands) and [§19](../implementation/CONTRACTS.md#19-health) |

## Context

The design asks for storage warnings, and for new work to stop before it crosses a safe limit (system design §11, playbook Step 9). Neither was built. On 23 December 2026 the Mac's disk was 95% used with 12.8 GB free, and each weekly capture adds 206 MB ([P-020](../problems/P-020-the-disk-would-fill-before-the-study-ends.md)).

## Decision

`health` measures two things:

- the free space on the workspace's disk;
- what a weekly capture adds: the payloads that each of the latest four completed live captures stored first, plus the release it installed.

It raises `DISK_LOW` when fewer than 8 weekly captures fit above a 2 GB floor, or when the disk is already below the floor. Below the floor, `run` refuses to start, with exit 4 and `RESOURCE_LIMIT`. No other command is stopped.

## Alternatives

### Warn at 80% of the disk, as the design says

Why not: on a shared Mac, ClearPlate uses a small part of the disk. This one is 95% used, so the warning would show at every cycle and soon be ignored. Headroom counted in weekly captures says how long this workload has left.

### Stop every command below the floor

Why not: sealing writes under a megabyte, and its scoring window comes once a month. Stopping it would turn a disk warning into a lost forecast. `backup` writes to its own target.

### Build the design's release retention

Why not: releases are 15 MB of the 206 MB that a week adds. Deleting them would save little and could remove a release that a protocol pins.

### Measure the whole workspace's growth between cycle runs

Why not: it needs weeks of history before it says anything, and it counts one-off jobs, such as an evaluation, as growth. The size of each capture's own files is known at once.

## Consequences

The cycle log shows the free space and the weeks left at every run. On the Mac's figures of 23 December, `DISK_LOW` would start around 31 October 2027 and runs would stop around 26 December 2027, before the study ends. The lasting fix is P-020's plan, due 8 February 2027. Tests set the free space to 1 TB with `WAKE_FREE_BYTES`, so they do not depend on the disk they run on.

## History

- 2026-12-23: chosen with P-020.
