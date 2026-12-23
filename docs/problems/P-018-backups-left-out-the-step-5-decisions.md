# P-018: Backups left out the Step 5 decisions

| Field | Value |
| --- | --- |
| Status | Closed, 23 December 2026 |
| Part | Operations (backup and restore) |
| Found | 23 December 2026, checking the architecture figure's Backup & Restore text against `backup.py` |
| Guard | `tests/test_backup.py::test_every_part_of_the_layout_is_backed_up_or_left_out_on_purpose`, `tests/test_backup.py::test_backup_and_restore_round_trip`, `docs/implementation/check_guards.py` |

## Identify

`backup` copied the catalog, both pointers, the current, previous and pinned releases with their payloads, the research, model, ledger, receipt and candidate folders, and the current and previous public bundles. Three parts of the workspace layout ([contracts §2](../implementation/CONTRACTS.md#2-workspace-layout)) were never copied:

- `private/source_contract.json`, which will hold the Step 5 decisions;
- `private/cycle_runs.jsonl`, the cycle's record of its runs;
- `private/analysis/`, the historical analysis.

A restore would still pass its five checks, because they check only the files that the backup lists. After Step 5, the next capture in a restored workspace would go back to the default key modes without a word and stop building visit history, in the middle of the study. Nothing was lost: no backup has been taken on the Mac yet ([P-012](P-012-restore-not-drilled-on-the-mac.md)).

## Diagnose

The backup chooses what to copy from a list of folders written in `backup.py`. The source contract and the historical analysis (22 December) and the cycle log (23 December) were added to the layout after that list was written, and nothing compared the two. The cycle log came in the same change that recorded [P-010](P-010-figure-missed-a-command.md)'s lesson, and the lesson was not applied to it. Root cause: the same as P-010's. One fact, here what the workspace holds, is kept in two places with no check between them.

## Design

- Copy the whole `private/` folder: rejected. Every old release and its payloads would go into every backup, about 206 MB more for each week of captures, along with the staging folders and the lock.
- Add the three parts and rely on care when the layout changes: rejected, because care is what missed them.
- Add the three parts, name the parts left out on purpose with the reason (`LEFT_OUT` in `backup.py`: the lock and the staging folders), and test the backup against the layout in the contracts: chosen.

## Push through

`backup` now copies the three parts, and [contracts §15](../implementation/CONTRACTS.md#15-backup-and-restore) lists them. A test reads the layout from contracts §2, gives every part a file, takes a backup, and fails if a part is neither copied nor named in `LEFT_OUT`. The round-trip test restores a workspace whose source contract promotes the inspections key, and checks that the restored workspace keeps both the key and the cycle log. Both tests fail with the fix removed.

## Never again

The layout test fails when the layout gains a part that the backup neither copies nor leaves out with a reason, and `check_guards.py` removes the fix and expects that test to fail. Lesson, learned a second time ([P-019](P-019-the-figure-drew-parts-that-were-never-built.md)): a list that must cover another list is tested against it.
