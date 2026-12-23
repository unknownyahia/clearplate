# P-014: A related-work row summarised a paper loosely

| Field | Value |
| --- | --- |
| Status | Closed, 23 December 2026 |
| Part | Research (related work) |
| Found | 23 December 2026, checking the plan's related-work table against the papers |
| Guard | `docs/RELATED_WORK.md#how-this-review-is-kept` |

## Identify

The plan's row for Kannan, Shapiro and Bilgic (2019) said the paper found problems with "temporal stability". The paper's findings are more specific: its metrics assume that a violation found on one day would have been found on any day of the period, and the rise in hit rates after 2015 also appeared in complaint inspections, so it cannot be credited to the model. The FINDER row left out that inspectors did not know which visits the model had prompted, the study's main design strength. The other rows matched the papers.

## Diagnose

A compressed phrase stood in for two distinct findings, and an omission hid a strength. Root cause: nothing required a row to say what had been read, so a summary checked against an abstract or memory looked the same as one checked against the paper.

## Design

Remove the table from the plan and keep only a separate review: rejected, because the table is part of the plan's own record. Correct the rows, and require every row of the review to say how its source was read (full text, abstract or extracts) and to claim no more than that supports: chosen.

## Push through

Both rows of the plan were corrected, and [RELATED_WORK.md](../RELATED_WORK.md) marks how each source was read. Reading the pages in full during this review also stopped two claims of mine before they were committed: a forum reply I had taken for an Esri employee's was not marked as one, and a sentence on paging order was not on the Esri page I meant to cite. Both were removed.

## Never again

The review's rules in `docs/RELATED_WORK.md`, under "How this review is kept", require the reading level on every row. Lesson: a summary of research states what was read, and nothing stronger.
