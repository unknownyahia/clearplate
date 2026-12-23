# P-003: Form item numbers changed meaning when the state renumbered its form

| Field | Value |
| --- | --- |
| Status | Closed, 22 December 2026 |
| Part | Public bundle and dashboard |
| Found | 22 December 2026, while checking the labels of the most cited violation items |
| Guard | `tests/test_public.py::test_violation_items_follow_the_form_in_use`, `tests/test_dashboard.py::test_items_keep_their_form_and_section` |
| Decision | [D-007](../decisions/D-007-key-items-by-form.md) |

## Identify

The violation items view labelled every item with one form's text. Item 47, among others, carried a description that did not match its rows from before October 2021.

## Diagnose

The state renumbered its inspection form on 1 October 2021. Rows before that day use a 54-item form and later rows a 56-item form, which inserted item 2 (certified food protection manager) and item 5 (procedures for vomiting and diarrheal events), so many later numbers shifted. Root cause: item numbers were assumed to be stable over time.

## Design

Relabel old rows through a crosswalk from old to new numbers: rejected, because a crosswalk would have to be built and verified item by item, and some items changed meaning. Key every item by the form in use on the event date (`form54` or `form56`) and label it from that form: chosen, because it is exact and loses nothing.

## Push through

Item keys became `item.year.<form>.<item>`, `metrics.json` lists both forms, and the dashboard shows each item with its own form's text. In 2025, 1,038 violation rows fell on the two inserted items.

## Never again

Tests check that the same item number gets different labels under the two forms. Lesson: a code from a source is only stable within the version of the form that defines it.
