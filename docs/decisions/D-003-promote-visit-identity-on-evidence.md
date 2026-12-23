# D-003: Start visit identity local to each capture and promote it only on evidence

| Field | Value |
| --- | --- |
| Status | Accepted; the promotion itself is pending (P-011) |
| Decided | Before 21 December 2026, in contracts §7 |
| Part | Identity and history |
| Revisit when | Step 5 has four weekly captures spanning 21 days (the health check notes `STEP5_READY`) |
| Related | [contracts §7](../implementation/CONTRACTS.md#7-identity-and-history), [P-011](../problems/P-011-violation-objectids-renumbered.md) |

## Context

History is only as good as the key that says two rows from different captures are the same visit. The county's feeds have no documented stable visit ID.

## Decision

Every source starts in `snapshot_local`, which builds no cross-capture history. A source is promoted to `object_id` after four or more weekly corroborated captures over 21 or more days show the IDs are stable, or to `natural_key` if at least 99.9% of keys are unique, and the choice is recorded in `private/source_contract.json`.

## Alternatives

### Trust `OBJECTID` from the first capture

Why not: The violations layer renumbers its `OBJECTID`s between extracts (P-011); a wrong key would merge different visits into one history.

### Use the natural key from the first capture

Why not: On 22 December the 83,080 inspection rows had 83,052 distinct natural keys, and one capture cannot show whether the key is stable over time.

## Consequences

No prospective forecast can be made before Step 5 (P-005), and registration refuses until the history exists; the first origin is 1 March 2027 (D-019).

## History

- Before 2026-12-21: written into contracts §7.
- 2026-12-22: the first capture measured unique `OBJECTID`s and 99.97% unique natural keys for inspections.
- 2026-12-23: `research register` refuses until the visit history exists (P-017).
