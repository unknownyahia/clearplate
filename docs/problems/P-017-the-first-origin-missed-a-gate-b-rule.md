# P-017: The first origin missed a Gate B rule

| Field | Value |
| --- | --- |
| Status | Closed, 23 December 2026 |
| Part | Study |
| Found | 23 December 2026, listing what is left before the study can be registered |
| Guard | `tests/test_research.py::test_registration_waits_for_its_evidence_floors`, `docs/implementation/check_guards.py` |
| Decision | [D-019](../decisions/D-019-let-the-code-decide-when-to-register.md) |

## Identify

The study was to start with the origin of 1 February 2027 ([P-005](P-005-first-forecast-date-was-impossible.md)). The playbook asks for eight consecutive weekly captures by Gate B, which comes before registration ([Step 2](../IMPLEMENTATION_PLAYBOOK.md), review finding F14). Worked out with the cycle's own schedule, only six weekly captures exist before the 1 February scoring window opens on 31 January; the eighth comes on 8 February.

## Diagnose

P-005 moved the first origin to meet one precondition, Step 5's four captures over 21 days, and did not check the others: the Gate B capture floor, and two approved models before a registration that cannot be changed. Its guard covered only the case it met: features refuse to run without visit history. Root cause, the same as in P-005 and P-008: a date that depends on rules was chosen by a person, and nothing in the code checked all of the rules before the date was committed. The same mistake happened a second time, so this guard has to cover the whole class, not the one case.

## Design

- Keep 1 February and lower the floor to six weekly captures, with a written reason: rejected, because it bends a commitment from the review to fit a date chosen without it.
- Move the date again and rely on more care next time: rejected, because care is what failed twice.
- Move the first origin to 1 March 2027, and make `research register` refuse unless every precondition holds: chosen ([D-019](../decisions/D-019-let-the-code-decide-when-to-register.md)).

## Push through

`research register` now checks, before it freezes anything, that the first origin is the next one and its window has not opened (`FIRST_ORIGIN_NOT_NEXT`, `SCORING_WINDOW_OPEN`), that a workspace with live captures has eight consecutive weekly ones (`TOO_FEW_WEEKLY_CAPTURES`), that the visit history exists (`NO_VISIT_HISTORY`), and that both models are named and approved (`NO_REGISTERED_MODELS`, `MODEL_NOT_APPROVED`). The registration records the evidence it was made on, and the health check notes `REGISTRATION_READY` once the captures and the key allow it. On the cycle's schedule the eighth weekly capture comes on the evening of 8 February, so registration fits between then and 28 February at 08:00 Qatar time, when the 1 March window opens.

## Never again

A test captures a live workspace on the cycle's real schedule and expects each refusal in turn, and `check_guards.py` removes each check and expects that test to fail. Lesson: when a date depends on rules, the code that owns the rules decides whether the date is possible.
