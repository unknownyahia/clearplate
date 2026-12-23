# D-014: Keep problems and decisions as files in the repository, checked by tests

| Field | Value |
| --- | --- |
| Status | Accepted |
| Decided | 23 December 2026 |
| Part | Process |
| Revisit when | More people join and need a triage queue |
| Related | [Principles](../PRINCIPLES.md), `tests/test_process.py` |

## Context

The project's principles ask that every problem go through a loop that ends in a guard, and that every decision keep its reasons and the options not taken, with the full history.

## Decision

One Markdown file per problem in `docs/problems/` and per decision in `docs/decisions/`, never deleted. A test fails if a closed problem names a guard that does not exist, or a decision lacks alternatives, reasons or a revisit trigger.

## Alternatives

### GitHub Issues

Why not: Not versioned with the code, not available offline, and the test suite cannot check that a closed issue left a guard.

### A wiki

Why not: The same drawbacks as issues.

## Consequences

Closing a problem requires a test, a check or a written rule, and every pull request can link its problem and decision.

## History

- 2026-12-23: logs started, with the problems and decisions of the project so far.
- 2026-12-23: `docs/implementation/check_guards.py` added, which puts each recorded mistake back and expects its guard to catch it ([P-016](../problems/P-016-a-guard-covered-one-of-four-places.md)).
