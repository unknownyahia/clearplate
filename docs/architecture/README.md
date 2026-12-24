# ClearPlate: Architecture Figures

Expanded system architecture of ClearPlate, the Public Health Inspection Intelligence Platform for Wake County food inspections described in [`PROJECT_PLAN.md`](../../PROJECT_PLAN.md), [`docs/SYSTEM_DESIGN.md`](../SYSTEM_DESIGN.md) and [`docs/implementation/CONTRACTS.md`](../implementation/CONTRACTS.md). Every label follows the contracts; section numbers below (§) refer to that file.

![Expanded architecture](png/inspection-platform_architecture_expanded_600dpi.png)

The figure is drawn like a page of the dashboard: a dark sidebar, white cards on the dashboard's light page, its chips and dark cards, and its typefaces (Space Grotesk for titles, Inter for text, JetBrains Mono for paths and files). Its colours are read from the dashboard's own `src/wake_inspections/dashboard/ui.py` each time it is rendered, so the figure and the dashboard cannot drift apart.

## Which file to use

| Use | File |
|---|---|
| Report appendix, poster, handout | `..._expanded` (with the title header) |
| Slides | `..._expanded_slide` (no header; put the title on the slide) |
| Word, PowerPoint, Google Docs | `png/*_600dpi.png`, or `svg/*_outlined.svg` for a vector copy |
| LaTeX | `pdf/*.pdf` with `\includegraphics[width=\linewidth]{...}` on a landscape page |
| Editing | `svg/*.svg` (live text) or `source/` (regenerates everything) |

Sizes at 100 %: expanded 303 x 247 mm, slide version 303 x 227 mm. Print on A3 landscape at 100 %. On A4 landscape, fit to page (about 85 % for the expanded view, 92 % for the slide version); the smallest labels, inside the small browser, then fall to about 4.3 pt, so use A3 when print legibility matters. The figure is too dense for a portrait page at text width.

- `svg/*.svg`: editable, live text in Inter, Space Grotesk and JetBrains Mono (subset fonts embedded for browsers). For Inkscape or Illustrator, install the three typefaces first.
- `svg/*_outlined.svg`: text converted to outlines, so it looks identical in any viewer, but the text is no longer editable.
- `pdf/*.pdf`: vector, embedded TrueType fonts, page cropped exactly to the figure.
- `png/*_600dpi.png`: 600 dpi at the figure's print size.

## How to read the figure

One Python package, `wake-inspections`, runs on a single host, for now a Mac where launchd starts the scheduled cycle. Its worker is the only writer: every run takes the writer lock, writes a run receipt and repairs crashed runs before doing anything else. The worker captures the three county feeds, versions every visit, installs immutable private releases, runs the private research study and the historical analysis. Only approved aggregate bundles leave it, through `public/`, which the Streamlit dashboard reads.

The dark sidebar on the left holds what lives outside the worker: Wake County's open data with its three feeds, the encrypted backup copy and the frozen study protocol. The legend sits below them, where the dashboard lists its pages.

The worker has three lanes and a release column:

- **Ingestion & history.** Source Acquisition, the thirteen ordered acceptance checks (§5), History & Identity (one history position per snapshot set, a new version for every change to a visit, §7), then Warehouse & Reports (§9).
- **Operations & recovery.** Backup & Restore (§15), Release Verification (`verify`), Public Status (`status.json`, §12) and Health & Alerts (`health`, §19). After each cycle the health check measures captures, cycle runs, sealed origins, labels and the disk's headroom, and the Mac shows a notification on a problem.
- **Research · private.** Eligibility & Features, Sealed Scoring, Labels & Adjudication and Evaluation (§10–11). Below them, the Historical analysis strip (`analysis`, §18) describes one release: annual scores, trend models, a stable panel, violation survivorship and a check against the raw rows, written to `private/analysis/`. Nothing in this lane is served.
- **Release.** Private Release installs each release (§8); Public Bundle & Publication builds the aggregate views and applies disclosure rules D1–D4 (§12–13).

Numbered flows:

1. **Scheduled runs.** launchd runs `wake-inspections cycle` at 10:17 and 22:47 local time. The cycle starts the weekly `run --profile live`, seals each origin's forecasts with `research score` inside its scoring window, retrying every 10 minutes after exit 75, and labels sealed origins once their evidence cutoff has passed (§3). It then runs the health check (§19), shows a notification on the Mac when a step failed or the check found a problem, and adds a line about the run to `private/cycle_runs.jsonl`.
2. **Manual commands.** The maintainer runs `verify`, `health`, `backup`, `restore` and the `research` commands, and records adjudication evidence.
3. **Approval files.** `publish`, `rollback`, `research approve-model` and `research register` each need an approval file (§14). The independent reviewer reviews every evidence record that changes a label and every contested case.
4. **Capture.** Source Acquisition pages the inspections (layer 1), violations (layer 2) and inventory (layer 0) feature layers by `OBJECTID` range and counts each layer with `returnCountOnly` immediately before and after the pull. The Hub CSV exports failed that count check on 22 December 2026 (§5).
5. **Tables.** The public bundle is built from the tables of the current private release.
6. **Pinned ready release.** `research score` pins the latest release whose `ready_at_utc` is earlier than the start of scoring; the as-of feature query runs on it.
7. **SQL and file read/write.** Modules work through the DuckDB catalog and the files under `private/`. Every pointer is replaced with a temporary file, `fsync` and `os.replace`.
8. **Publish.** An approved candidate becomes `public/releases/<public_release_id>/`, and `public/current.json` and `public/status.json` are swapped atomically.
9. **Read-only mount.** The dashboard mounts `public/` read-only and selects its bundle only through `public/current.json`.
10. **Backup and restore.** `backup --to DIR` copies every part of the workspace layout except the lock and the staging folders, and writes `backup_manifest.json`; `restore --from DIR --workspace PATH` rebuilds a workspace and runs five ordered checks.

On the right, the browser shows the dashboard itself, with its sidebar and five pages, and `public/` holds the only data that is served. Below the worker:

- **`private/`** lists the workspace layout (§2), including the public candidates awaiting approval, the historical analysis, the Step 5 source contract and the cycle's record of its runs. None of it is served.
- **Crash-safe release** shows the install order (stage, install, point, ready), drawn like the trail on the Data reliability page, and what the next run repairs if a run stops after each step (§8). Each repair is recorded in that run's receipt under `recovered_runs` (§6).
- **Prediction clock**, drawn like the forecast month on the Predictive research page, shows the first planned origin (1 March 2027, after Step 5 has promoted the visit key and eight weekly captures exist): features use only events dated before the origin, both models score and seal in `[origin − 24 h, origin − 15 min)`, the outcome is whether the first routine visit in the 180-day horizon (to 27 August 2027) scores below 96 (`threshold_below`), and labels wait for the evidence cutoff on 25 September 2027, after the 28-day grace period (§10–11).

The figure leaves out the optional extensions (workload forecasting and experiment design). Draw them only once they are built.

## Editing and regenerating

- Small text edits: edit the live-text SVG.
- Colours: change them in the dashboard's `ui.py`, and the next render follows; `views.py` maps them to the figure's parts at its top.
- Draw only what is built. Each part drawn with `module()`, and each card for a built component, names the code that runs it in `BUILT_BY` at the top of `source/views.py`; `tests/test_docs.py` fails when a part has no entry or names code that does not exist ([P-019](../problems/P-019-the-figure-drew-parts-that-were-never-built.md)).
- Layout or content changes: edit `source/views.py` (all labels and coordinates are there), then run `python3 render.py all` from `source/`. `python3 render.py preview` writes quick PNG previews to `source/_preview/` and prints a warning when text runs past a card.
- `source/layout/*.layout.json` lists every element (position, size, colours, text) in points, for reuse in other tools.
- `python3 render.py canvas DIR` writes the same figure as a Claude Design canvas artboard (`Main.dc.html` plus `canvas.json`).
- If the protocol or the contracts change (for example `threshold_below`, the scheduler slot or the feed layers after Step 5), update the matching label in `views.py` and re-render.

Requirements: Python 3.10+, `pip install fonttools brotli playwright pikepdf pillow`, then `python3 -m playwright install chromium`, plus poppler (`pdftocairo`, `brew install poppler` on macOS) for the outlined SVGs. Fonts: download Inter 4.x (github.com/rsms/inter) and set `INTER_DIR` to its `extras/otf` folder. Space Grotesk and JetBrains Mono come with the source, in `source/webfonts/` (Fontsource's Latin subsets); a label in either typeface may use only the characters those subsets have, and rendering stops with the label named if one does not.

Credits: Inter, Space Grotesk and JetBrains Mono typefaces (SIL Open Font License 1.1; the licences of the last two are in `source/webfonts/`). Icons from Lucide (ISC licence, see `source/icons/LICENSE-lucide.txt`). The rendering toolkit (`diagram.py`, `render.py`, `fonts.py`) is adapted from the author's DT-DPP architecture figures.

AI assistance (Claude) was used to lay out and render this figure set. Its labels were checked against `docs/implementation/CONTRACTS.md` and `PROJECT_PLAN.md`.
