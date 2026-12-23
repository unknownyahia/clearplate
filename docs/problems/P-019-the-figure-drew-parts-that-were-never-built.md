# P-019: The architecture figure drew parts that were never built

| Field | Value |
| --- | --- |
| Status | Closed, 23 December 2026 |
| Part | Documentation |
| Found | 23 December 2026, checking every part of the architecture figure against the code before updating it |
| Guard | `tests/test_docs.py::test_every_drawn_part_names_the_code_that_runs_it`, `tests/test_docs.py::test_every_health_code_and_test_hook_is_documented`, `docs/implementation/check_guards.py` |

## Identify

The figure showed a Retention module ("other copies expire") and "resource guards" in Status & Alerts. Neither exists in the code. Nothing expires a release, and nothing measured the disk until [P-020](P-020-the-disk-would-fill-before-the-study-ends.md). The figure also lacked the cycle's record of its runs and the approval file that each receipt keeps, and its protocol card did not say what registration waits for. A reader would have believed that old releases expire and that the disk was watched.

## Diagnose

The figure was drawn from the design before the code was written, and its parts are typed by hand. Only its command bar was compared with the code ([P-010](P-010-figure-missed-a-command.md)). Root cause: the same as P-010's and [P-018](P-018-backups-left-out-the-step-5-decisions.md)'s. One fact is kept in two places with no check between them. P-010 wrote the lesson down ("when the same fact lives in two places, a test must compare them") but applied it to one list. A lesson that exists only as a sentence gets applied only where someone remembers it.

## Design

- Draw the figure from the code: rejected again, for P-010's reason. The figure must stay a drawing that a person can review.
- Show the unbuilt parts as planned: rejected. The figure's own rule is to draw a part only once it is built.
- Make each drawn part name the code that runs it, and test that this code exists: chosen. Then look for the same kind of mistake elsewhere, meaning lists kept in two places with nothing comparing them.

## Push through

Retention and the resource-guard claim are gone. The operations lane now shows Public Status and Health & Alerts, which both exist. The figure adds the cycle log, the kept approval file and what registration waits for. `BUILT_BY` in `docs/architecture/source/views.py` maps every part to its functions, and a test reads that map without running the figure code. The sweep found three more lists with no check between them:

- the backup against the workspace layout ([P-018](P-018-backups-left-out-the-step-5-decisions.md));
- the health codes against [contracts §19](../implementation/CONTRACTS.md#19-health), where all were present;
- the test hooks against [contracts §16](../implementation/CONTRACTS.md#16-test-hooks), where `WAKE_FAKE_LIVE` was missing.

Each now has a test.

## Never again

The tests fail in four cases:

- a drawn part has no code;
- a part names code that does not exist;
- a health code is missing from the contracts;
- a test hook is missing from the contracts.

`check_guards.py` puts the first mistake back and expects its test to fail. A claim inside a part's text is still checked by reading the code that `BUILT_BY` names. Lesson: when a mistake turns out to be a kind of mistake, sweep for every instance of the kind at once, not only the one that was found.
