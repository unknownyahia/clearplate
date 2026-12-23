# D-018: Audit leakage with the model info sheet and report the study against REFORMS

| Field | Value |
| --- | --- |
| Status | Accepted |
| Decided | 23 December 2026 |
| Part | Study (Gate B) |
| Revisit when | The Gate B write-up finds REFORMS items that cannot be answered for a registered forecast study, or a reviewer asks for another standard |
| Related | [Related work](../RELATED_WORK.md#methods-and-standards), [D-008](D-008-prospective-registered-study.md) |

## Context

Before the study is registered, Gate B needs a leakage audit and a readiness decision. The plan asks for complete reporting but names no standard to report against, and a write-up that sets its own checklist can leave out what it does not think of.

## Decision

The leakage audit fills in the model info sheet of Kapoor and Narayanan (2023) for the candidate and the comparators. The study report answers the REFORMS checklist (Kapoor et al. 2024), giving for each item where it is answered or why it does not apply. TRIPOD+AI (Collins et al. 2024) is read as a cross-check, and the model cards planned among the version 1 documents follow Mitchell et al. (2019).

## Alternatives

### Write a checklist of our own

Why not: It would miss what others learned from many studies that failed, and a reader could not compare the report with other work.

### TRIPOD+AI as the main standard

Why not: It is written for clinical prediction models about patients, and several of its items do not apply to facilities and inspection outcomes. Its items on calibration and reporting are still read as a cross-check.

### The registered protocol alone

Why not: The protocol fixes what will be done. A checklist shows what was reported and what was left out, which is what a reviewer needs to judge the claim.

## Consequences

Gate B produces two more documents: the filled-in model info sheet and the REFORMS answers. Both are written before registration and kept with the protocol.

## History

- 2026-12-23: chosen in the related-work review.
