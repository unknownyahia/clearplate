# D-015: Run the lint and the full test suite on every push and pull request

| Field | Value |
| --- | --- |
| Status | Accepted |
| Decided | 23 December 2026 |
| Part | Process |
| Revisit when | A container exists (D-009) or a second contributor joins |
| Related | [Project plan, Gate A](../../PROJECT_PLAN.md#13-implementation-roadmap-and-completion-gates) |

## Context

Changes now arrive through GitHub pull requests. The plan's Gate A asks for CI, and §10 lists Ruff, type checks, dependency and secret checks, Pytest, an offline build and a container smoke test.

## Decision

A GitHub Actions workflow installs the locked dependencies with uv and runs `ruff check`, `ruff format --check` and the whole Pytest suite, acceptance included, on pushes to `main` and on pull requests.

## Alternatives

### Run the tests by hand

Why not: A change merged on GitHub could break the scheduled job without anyone noticing.

### Everything §10 lists, now

Why not: There is no container to smoke-test yet, and type checking needs a configuration the code does not have; adding them now would be setup without a current need.

## Consequences

Every pull request shows whether the suite passes before it is merged.

## History

- 2026-12-23: workflow added.
