# P-011: Violation OBJECTIDs are renumbered between extracts

| Field | Value |
| --- | --- |
| Status | Open |
| Part | Identity (Step 5) |
| Found | 22 December 2026, comparing the earlier prototype's violations extract with the layer |
| Plan | Decide each source's key mode in Step 5 from the weekly captures: measure, for every pair of captures, whether an `OBJECTID` keeps naming the same record, and how unique the natural key stays |
| Due | 30 January 2027, before the study is registered |
| Decision | [D-003](../decisions/D-003-promote-visit-identity-on-evidence.md) |

## Identify

Of the 55,252 rows in the earlier extract of the violations feed, 55,224 share their `OBJECTID` with a row in today's layer that describes another facility.

## Diagnose

The publishing system assigns `OBJECTID` when it rebuilds a layer, so it is a row number, not an identity. Esri's documentation agrees: when a layer's rows are replaced by deleting the existing features and adding new ones, the count starts again from zero ([related work](../RELATED_WORK.md#the-countys-publishing-platform)). Whether the inspections layer renumbers too is not yet known: on 22 December its `OBJECTID` was unique and 99.97% of its rows (83,052 of 83,080) had a unique facility, date and visit type.

## Design

Open. The options are `object_id`, `natural_key` and staying in `snapshot_local`, under the rules of section 7 of the contracts.

## Push through

Waiting for the evidence: four weekly captures spanning 21 days, which the health check reports as `STEP5_READY`.

## Never again

To be written when the decision is made: a test that feeds renumbered IDs to the chosen key mode.
