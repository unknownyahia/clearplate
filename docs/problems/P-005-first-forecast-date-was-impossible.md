# P-005: The first forecast could not have been made on 31 December

| Field | Value |
| --- | --- |
| Status | Closed, 22 December 2026 |
| Part | Study |
| Found | 22 December 2026, by a rehearsal of the first sealing on real data |
| Guard | `tests/test_cycle.py::test_prospective_features_need_visit_history` |
| Decision | [D-008](../decisions/D-008-prospective-registered-study.md) |

## Identify

I had told the user that the first forecast would be sealed on 31 December 2026. A rehearsal of that sealing on the real capture produced forecasts for 0 facilities.

## Diagnose

A live workspace starts with inspections in `snapshot_local` key mode, which records no visit history. The prospective feature view reads history as it was observed, so no facility had an admissible visit. Root cause: the plan gave a date without checking it against the preconditions in section 7 of the contracts, which allow a key mode to be promoted only after four weekly captures spanning 21 days.

## Design

Promote the key at once without evidence: rejected, because section 7 exists to stop an unstable key from corrupting history. Seal anyway and report zero forecasts: rejected, because it wastes an origin and hides the cause. Refuse clearly and move the first origin to 1 February 2027, after Step 5: chosen.

## Push through

`research features` and `research score` now exit 3 with `NO_VISIT_HISTORY` on a workspace without history, the README orders the steps so that the key is promoted before registration, and the decision record and the architecture figure named 1 February 2027 as the first origin. That date missed another precondition, and the first origin moved again, to 1 March 2027 ([P-017](P-017-the-first-origin-missed-a-gate-b-rule.md)).

## Never again

A test runs a live capture and checks that prospective features are refused with `NO_VISIT_HISTORY`. Lesson: before giving a date, check every precondition the contracts list for it.
