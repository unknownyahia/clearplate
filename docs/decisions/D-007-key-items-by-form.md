# D-007: Key violation items by the form in use on the event date

| Field | Value |
| --- | --- |
| Status | Accepted |
| Decided | 22 December 2026 |
| Part | Public bundle and dashboard |
| Revisit when | The state changes its inspection form again |
| Related | [P-003](../problems/P-003-item-numbers-changed-meaning.md) |

## Context

The state renumbered its inspection form on 1 October 2021 (P-003).

## Decision

Every item is keyed as `<form>.<item>` (`form54` before 1 October 2021, `form56` after) and labelled from its own form.

## Alternatives

### A crosswalk from old to new numbers

Why not: It would have to be built and verified item by item, and some items changed meaning.

### Use the newest labels for every year

Why not: Wrong for every row before the switch.

## Consequences

Charts compare an item across the switch only where both forms define it the same way.

## History

- 2026-12-22: built with the dashboard design.
