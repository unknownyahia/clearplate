# D-012: Keep the earlier prototype's exports as reference data

| Field | Value |
| --- | --- |
| Status | Accepted |
| Decided | 22 December 2026 |
| Part | Repository |
| Revisit when | The 2024–2025 regression check is no longer needed |
| Related | [Reference exports](../../reference/prototype-2024-2025/README.md), [project plan, section 2](../../PROJECT_PLAN.md#2-earlier-prototype-and-migration), [D-021](D-021-publish-a-clean-snapshot-and-keep-the-full-history-private.md) |

## Context

ClearPlate grew out of an earlier prototype on the same county feeds, and the repository first held the prototype's files as reference for the design.

## Decision

The prototype's files were removed from the project. The two frozen 2024–2025 exports that the platform checks itself against stay, unchanged, in `reference/`.

## Alternatives

### Keep the prototype's files

Why not: They mixed reference material with the product.

### Delete everything, the exports included

Why not: The 2024–2025 regression check would be lost.

## Consequences

The historical analysis and the dashboard's Data reliability page compare the platform with the two exports. Since [D-021](D-021-publish-a-clean-snapshot-and-keep-the-full-history-private.md), the prototype's other files are kept only in a private archive.

## History

- 2026-12-22: chosen.
- 2026-12-23: the public repository starts without the prototype's files ([D-021](D-021-publish-a-clean-snapshot-and-keep-the-full-history-private.md)).
