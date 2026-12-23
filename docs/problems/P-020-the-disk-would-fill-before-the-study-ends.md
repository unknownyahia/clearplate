# P-020: The Mac's disk would fill before the study ends

| Field | Value |
| --- | --- |
| Status | Open |
| Part | Operations |
| Found | 23 December 2026, checking the figure's "resource guards" against the code ([P-019](P-019-the-figure-drew-parts-that-were-never-built.md)) |
| Plan | Store the raw payloads compressed, keeping each payload's SHA-256 over its uncompressed bytes so that releases, receipts and replays stay valid, and convert the payloads already stored; or move the workspace to a disk with room. Choose and build one before registration |
| Due | 8 February 2027, before the study is registered |
| Decision | [D-020](../decisions/D-020-measure-disk-headroom-and-stop-runs-before-the-disk-is-full.md) |

## Identify

The design asks for a warning at 80% of storage, and for new work to stop before it crosses a safe limit ([system design §11](../SYSTEM_DESIGN.md)). The architecture figure showed "resource guards". None was built.

Measured on 23 December 2026, the disk that holds `~/ClearPlate/live` had 12.8 GB free and was 95% used. Each weekly capture adds 206 MB:

- 191 MB of raw payloads. All three layers change every week, so every capture stores all three, and the violations layer alone is 171 MB.
- A 15 MB private release.

At that rate, and with nothing else on the Mac using space:

- `run` would stop for lack of room around 26 December 2027;
- the disk would fill around 3 March 2028.

The study needs weekly captures until its last labels, by 24 September 2028 at the latest. That is about 18.9 GB more, plus room for the Mac itself.

## Diagnose

Why did nobody see this? Nothing measured the disk. The health check ([P-009](P-009-scheduled-failures-were-silent.md), [P-015](P-015-a-stopped-schedule-left-no-trace.md)) watched runs, not space, and the figure's "resource guards" made it look covered.

Why does the workspace grow so fast? Every capture stores the full CSV of each layer, uncompressed, even when few rows changed. Payloads are kept by their SHA-256, so any change makes a new file.

Root causes:

1. A resource that the study depends on was not measured.
2. The raw store keeps text that compresses well as plain CSV.

## Design

Two parts: a warning now, and a lasting fix.

**The warning.**

- Warn at 80% of the disk, as the design says: rejected for this Mac. Other files already fill 95% of it, so the warning would show at every cycle, and a warning that is always on gets ignored.
- Measure the headroom in weekly captures, warn 8 weeks before `run` would stop, and stop `run` at 2 GB free: chosen and built ([D-020](../decisions/D-020-measure-disk-headroom-and-stop-runs-before-the-disk-is-full.md)).

**The lasting fix**, to be chosen by 8 February 2027:

- Compress the raw store. Measured on the payloads of 22 December, gzip cuts 191 MB to 43 MB per capture (4.5 times smaller). A week would then add 58 MB, and the study would need 5.3 GB.
- Move the workspace to a bigger or external disk, or to the always-on host that is still open ([D-009](../decisions/D-009-schedule-on-the-mac-for-now.md)).
- Free space on the Mac. This is the owner's call, and it does not change the rate.
- Delete old payloads: rejected. They are the evidence that replays old releases.
- Delete old releases, as the design's retention rules allow: rejected for now. Releases are 7% of the growth.

## Push through

Built on 23 December 2026:

- Every health summary shows the free space, the size of a weekly capture and the weeks left.
- `DISK_LOW` is raised 8 weeks before `run` would stop.
- `run` refuses to start below 2 GB free, with exit 4 and `RESOURCE_LIMIT`.

Waiting for the lasting fix.

## Never again

To be written with the lasting fix. Until then, the health check measures the disk at every cycle.
