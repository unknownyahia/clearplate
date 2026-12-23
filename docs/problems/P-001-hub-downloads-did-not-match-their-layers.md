# P-001: The county's CSV downloads did not match their layers

| Field | Value |
| --- | --- |
| Status | Closed, 22 December 2026 |
| Part | Capture |
| Found | 22 December 2026, by the count check of the first live capture |
| Guard | `tests/test_live.py::test_live_capture_is_corroborated_and_replayable`, `tests/test_live.py::test_count_moving_during_the_pull_is_retried_then_rejected` |
| Decision | [D-002](../decisions/D-002-page-the-county-layers.md) |

## Identify

The first live capture compared each Hub CSV download with the feature count of the layer behind it. None matched: 81,528 inspection rows against 83,080, 315,059 violation rows against 318,195 and 4,192 restaurants against 4,191. A capture that cannot be corroborated cannot be accepted.

## Diagnose

The inspection download is a stale extract. Its last event date is 14 September 2026, every one of its rows is in the layer under the same `OBJECTID`, and the layer holds 1,552 more rows, with events through 18 December 2026. In the restaurant download, 3,006 `OBJECTID`s name a different facility than the same `OBJECTID` in the layer. Root cause: the design assumed that the Hub download is the layer. It is a copy that the portal regenerates on its own schedule.

## Design

Three options. Keep the downloads and accept the gap: rejected, because a mismatch would then pass silently every week. Page the layer by record offset: rejected, because offset pages can skip or repeat rows if the layer changes during the pull. Page the layer by `OBJECTID` ranges taken from one `returnIdsOnly` list and count before and after the pull: chosen, because the ID list fixes the set at the start, the pages can run side by side, and the two counts show whether the layer moved.

## Push through

`capture_mode = "layer_query"` became the default in `src/wake_inspections/live.py`, with the Hub path kept for comparison, and section 5 of the contracts records the evidence. The same day's capture accepted all three sources with matching counts and no quarantined rows, and a replay rebuilt the same release ID.

## Never again

The tests feed a fake layer whose count moves during the pull and check that the capture is retried and then rejected. Lesson: measure a source against an independent count before trusting it.
