# D-021: Publish a clean snapshot and keep the full history private

| Field | Value |
| --- | --- |
| Status | Accepted |
| Decided | 23 December 2026 |
| Part | Repository |
| Revisit when | Someone needs a commit from before the public history, or a personal detail is found in a public commit |
| Related | [D-012](D-012-earlier-prototype-as-history.md), [principles: full history](../PRINCIPLES.md#3-full-history) |

## Context

The owner made ClearPlate public on 23 December 2026. Its first day of development started from the files of an earlier prototype, which are not part of the public project, and its commits carried a personal email address.

## Decision

The public repository starts from one commit that holds the project as it stood on 23 December 2026, without the earlier prototype's files and with GitHub's no-reply address as its author. The earlier history is kept, unchanged, in a private archive. Commits and merges in the public repository use the no-reply address.

## Alternatives

### Make the existing repository public

Why not: Its history holds the earlier prototype's files, and every commit shows the personal email address.

### Rewrite the existing history and keep every commit

Why not: The prototype's files run through the first day's commits, and the documents of that time refer to them. Cleaning every version leaves more room for a missed trace than one reviewed snapshot, and the old pull request pages would still show the earlier commits.

## Consequences

Commit hashes from before the public history are not in it; the changelog names their dates instead. Full history is still kept, in two parts: the archive before this point and the public repository after it. Development continues in the public repository, and the archive is not changed again.

## History

- 2026-12-23: chosen.
