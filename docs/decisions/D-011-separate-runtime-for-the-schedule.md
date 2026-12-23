# D-011: A separate runtime for the scheduled job, rebuilt on every update

| Field | Value |
| --- | --- |
| Status | Accepted |
| Decided | 22 December 2026 |
| Part | Operations |
| Revisit when | The job moves to a container (D-009) |
| Related | [P-007](../problems/P-007-runtime-kept-old-code.md) |

## Context

launchd needs a fixed program to run, and background jobs on macOS cannot read the Downloads, Documents or Desktop folders.

## Decision

`uv sync --frozen --no-default-groups --no-editable --reinstall-package wake-inspections` installs a copy of the package in `~/ClearPlate/runtime`, which the job runs. Updating it is a deliberate step.

## Alternatives

### Run from the working copy's editable environment

Why not: The job would run code in the middle of being edited, before it was reviewed.

### Rebuild only when the version changes

Why not: The package version does not change on every edit (P-007).

## Consequences

After pulling new code, the runtime must be rebuilt for the job to use it.

## History

- 2026-12-22: runtime installed; `--reinstall-package` added before first use.
