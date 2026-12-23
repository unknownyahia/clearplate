# D-017: Keep every approval file in the receipt of the run that used it

| Field | Value |
| --- | --- |
| Status | Accepted |
| Decided | 23 December 2026 |
| Part | Governance |
| Revisit when | Approvals carry anything that should not be stored in the workspace |
| Related | [contracts §14](../implementation/CONTRACTS.md#14-approvals) |

## Context

A publish or rollback recorded only the approval's ID; study approvals also recorded its SHA-256. The file itself, with the approver, time and scope, stayed wherever the user kept it.

## Decision

`publish`, `rollback`, `research approve-model` and `research register` copy the approval file, byte for byte, to `receipts/<run_id>/approval.json` before checking it, refused attempts included.

## Alternatives

### Rely on the user's approvals folder

Why not: It can be moved or deleted, and nothing ties it to the run.

### Keep only the ID and the SHA-256

Why not: They prove which file was used only while the file still exists.

## Consequences

A backup carries the full record of who approved what, and when.

## History

- 2026-12-23: built and tested.
- 2026-12-23: tests added for rollback, approve-model and register, which the first tests did not cover ([P-016](../problems/P-016-a-guard-covered-one-of-four-places.md)).
