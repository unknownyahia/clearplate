# P-012: A restore has not been drilled on the Mac

| Field | Value |
| --- | --- |
| Status | Open |
| Part | Operations (Step 10) |
| Found | 22 December 2026, comparing Step 10's done-when list with what had run |
| Plan | On the Mac, run `backup` to a new folder and `restore` into an empty workspace, time it, run `verify` and `health` on the result, and record the time in the operations guide |
| Due | 30 January 2027, before the study is registered |

## Identify

Step 10 is done when a drill on the target host restores the latest release within two hours and records the time. The tests restore into temporary folders, but no drill has run on the Mac with the real workspace.

## Diagnose

A backup that fails on the real host would be found only when it is needed. Root cause: the drill needs the real host and was not part of the steps given to the user.

## Design

Open: the drill as planned, with its result added to the operations guide.

## Push through

Waiting for the drill. On 23 December 2026 backups began to include the Step 5 decisions and the cycle's record of its runs ([P-018](P-018-backups-left-out-the-step-5-decisions.md)), so the drill also compares `health` in the restored workspace with the original: the same key modes, weekly captures and cycle runs. A backup to the Mac's own disk takes room the study needs ([P-020](P-020-the-disk-would-fill-before-the-study-ends.md)), so the drill's backup goes to another disk.

## Never again

To be written: the drill's time recorded and repeated before each release decision.
