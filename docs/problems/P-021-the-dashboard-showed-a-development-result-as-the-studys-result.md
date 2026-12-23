# P-021: The dashboard showed a development result as the study's result

| Field | Value |
| --- | --- |
| Status | Closed, 23 December 2026 |
| Part | Dashboard |
| Found | 23 December 2026, while taking screenshots of the dashboard for the README |
| Guard | `tests/test_dashboard.py::test_a_development_result_is_not_shown_as_the_studys_answer`, `docs/implementation/check_guards.py` |

## Identify

The Predictive research page showed "Results available" in its header. Its Results card gave a Brier skill of +0.024 and said "above zero means the candidate beat the baseline". That number is the development evaluation on past data (`wake-next-routine-dev`), which chose the models. The registered study has no result yet, and the page's own progress row said its first result comes later. Only the protocol's name, in a small chip, told the two apart.

Two smaller mismatches went with it:

- The README said that results appear only after outcomes mature, which disagreed with the page.
- The page's example read "the forecast for 1 Jan 2027". No forecast will be made for that month, because the study starts on 1 March 2027.

## Diagnose

The page decided that results were available from whether any study in the bundle had a Brier skill. It did not read the study's stage, which the bundle publishes as `prospective_status` (`retrospective_development`). The card was written when the only result it could show was the study's own, before the development result was published on 22 December. Root cause: a label was chosen from whether a number exists, not from what the number is.

## Design

- Hide the development result: rejected. It is part of the published bundle and tells readers how the models were chosen.
- Keep the result and label it from the bundle's `prospective_status`: chosen.

What the page now does:

- The header says "No prospective result yet" until a prospective result exists.
- The card is titled "Development result" and says it is not the study's answer.
- The progress row's last step completes only with a prospective result.
- The example says how a forecast for the coming month would work.

## Push through

Changed in `src/wake_inspections/dashboard/app.py`. The README now describes the page as it is, and the screenshots were taken after the change.

## Never again

A test renders the research page with a development result and fails if the page calls it the study's result. `check_guards.py` puts the old header back and expects that test to fail. Lesson: a label says what a number is, and it reads that from the data that describes the number.
