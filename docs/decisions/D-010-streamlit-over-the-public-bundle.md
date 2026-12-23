# D-010: A Streamlit dashboard that reads only the public bundle

| Field | Value |
| --- | --- |
| Status | Accepted |
| Decided | Before 21 December 2026 in the project plan; built on 22 December 2026 |
| Part | Dashboard |
| Revisit when | The dashboard is hosted for the public, or the accessibility check fails |
| Related | [README](../../README.md#dashboard) |

## Context

The dashboard must never see private data, and one maintainer builds it.

## Decision

Streamlit, reading only a verified public bundle under `public/`, with charts in Altair, which Streamlit already depends on.

## Alternatives

### A static site generated from the bundle

Why not: Filters and downloads would need a JavaScript application, which is more code to maintain.

### Plotly, as the plan first named

Why not: An extra dependency for the same charts.

## Consequences

The dashboard runs locally today. A public deployment needs a host and an accessibility check.

## History

- Before 2026-12-21: Streamlit named in the plan.
- 2026-12-22: built and restyled.
