"""
views.py - content and layout of the inspection platform architecture figure.

Edit labels here. Every coordinate is in points (1 pt = 1/72 in). The expanded view is 860 pt
(303 mm) wide: A3 landscape at 100 %, or A4 landscape fitted to the page (about 85 %).

The figure is drawn like a page of the dashboard. Its colours are read from the dashboard's own ui.py, its type is
the dashboard's (Space Grotesk for titles, Inter for text, JetBrains Mono for paths and files), and so are its
shapes: a dark sidebar, white cards on a light page, pill-shaped chips and a dark card for what matters most.
"""
import importlib.util
from pathlib import Path

from diagram import DISPLAY, METRICS, MONO, Diagram, Icon, Line, Style

# ----------------------------------------------------------------------------- palette
# The dashboard's colours, read from its source so that the figure and the dashboard cannot drift apart.
_UI = Path(__file__).resolve().parents[3] / "src" / "wake_inspections" / "dashboard" / "ui.py"
_spec = importlib.util.spec_from_file_location("clearplate_ui", _UI)
UI = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(UI)

C = dict(
    ink=UI.INK, ink2=UI.INK_2, muted=UI.MUTED, line=UI.LINE, soft=UI.SOFT, page=UI.PAGE,
    teal=UI.TEAL, teal_dark=UI.TEAL_DARK, amber=UI.AMBER, amber_dark=UI.AMBER_DARK,
    # the dashboard's chip tones: background and text
    teal_tint=UI.TONES["ok"][0], teal7=UI.TONES["ok"][1], amber_tint=UI.TONES["warn"][0],
    amber_text=UI.TONES["warn"][1], grey_tint=UI.TONES["neutral"][0], grey_text=UI.TONES["neutral"][1],
    # the sidebar, as ui.CSS, sidebar_brand() and sidebar_footer() draw it
    side=UI.SIDEBAR, side_card="#17241F", side_active="#1C2C28", side_line="#23332F", side_text="#B4C3BF",
    side_muted="#8FA19C", side_caps="#7E918C", side_strong="#E2EAE7", side_body="#DDE6E3", ring="#5CCFBF",
    ok_dot="#3CC7A0", arrow_grey="#8A9693", stripe="#C9D2CF",
)
# What each kind of line means; the legend in the sidebar draws the same six
FLOW = dict(command=C["ink"], approval=C["amber_dark"], capture=C["amber"], data=C["teal"], public=C["teal_dark"],
            io=C["arrow_grey"])
APPROVAL_DASH = (2.4, 1.5)
# Icon tiles in the chip tones: (background, icon colour)
TILES = {"teal": (C["teal_tint"], C["teal7"]), "grey": (C["grey_tint"], C["grey_text"]),
         "amber": (C["amber_tint"], C["amber_text"]), "dark": (C["ink"], "#FFFFFF"),
         "side": (C["side_active"], C["ring"])}

# ----------------------------------------------------------------------------- what each part runs
# The code behind each drawn part (P-019). tests/test_docs.py fails when a part drawn with module() has no entry
# here, or an entry names code that does not exist, so a part that was never built cannot be drawn. A claim in a
# part's text is checked by reading the code its entry names.
BUILT_BY = {
    "scheduler": ("wake_inspections.cycle:cycle_command",),
    "governance": ("wake_inspections.approvals:check_approval", "wake_inspections.approvals:archive_approval"),
    "cli": ("wake_inspections.cli:build_parser",),
    "lock": ("wake_inspections.workspace:WriterLock", "wake_inspections.workspace:RunReceipt"),
    "m-acquisition": ("wake_inspections.live:capture",),
    "m-acceptance": ("wake_inspections.sources:check_member",),
    "m-history": ("wake_inspections.history:derive_versions",),
    "m-warehouse": ("wake_inspections.warehouse:compute_reports",),
    "m-release": ("wake_inspections.release:install", "wake_inspections.release:swap_private_pointer"),
    "m-backup": ("wake_inspections.backup:backup_command", "wake_inspections.backup:restore_command"),
    "m-verify": ("wake_inspections.cli:verify_command", "wake_inspections.release:verify_folder"),
    "m-status": ("wake_inspections.public:update_status",),
    "m-health": ("wake_inspections.health:health", "wake_inspections.cycle:notify"),
    "m-features": ("wake_inspections.research.features:compute_origin",),
    "m-scoring": ("wake_inspections.research.commands:score_command",),
    "m-labels": ("wake_inspections.research.commands:label_command", "wake_inspections.research.labels:adjudicate"),
    "m-evaluation": ("wake_inspections.research.evaluation:evaluate",),
    "m-public": ("wake_inspections.public:stage_candidate", "wake_inspections.public:publish_command"),
    "analysis": ("wake_inspections.analysis:analysis_command",),
    "persistence": ("wake_inspections.util:write_bytes_atomic",),
    "protocol": ("wake_inspections.research.commands:register",),
    "dashboard": ("wake_inspections.dashboard.data:load_bundle",),
    "crash": ("wake_inspections.release:recover",),
}


# ----------------------------------------------------------------------------- type scale
NAME = 7.5      # component names, in Space Grotesk as the dashboard's card titles
DESC = 6.5      # descriptions, arrow labels
MDESC = 6.2     # module descriptions
CHIP = 5.9      # chips, record lists, legend
CAPS = 5.7      # section labels (caps, tracked)


def name(t, size=NAME, color=C["ink"], weight=600):
    return Line(t, Style(size, weight, color, tracking=-0.01, lh=round(size * 1.2, 2), family=DISPLAY))


def desc(t, size=DESC, color=C["ink2"], weight=400):
    return Line(t, Style(size, weight, color, lh=round(size * 1.22, 2)))


def code(t, size=6.0, color=C["ink"], weight=500):
    return Line(t, Style(size, weight, color, lh=round(size * 1.25, 2), family=MONO))


def caps(t, color=C["muted"], size=CAPS):
    return Line(t, Style(size, 600, color, tracking=0.08, upper=True, lh=round(size * 1.22, 2)))


def flowtxt(t, color=C["ink2"], size=DESC, weight=500):
    return Line(t, Style(size, weight, color, lh=round(size * 1.22, 2)))


def tile(name_, tone, size=14.0, glyph=8.8, round_=False):
    """An icon on a rounded square in one of the dashboard's chip tones."""
    fill, color = TILES[tone]
    return Icon(name_, glyph, color, badge=fill, badge_size=size, badge_round=round_)


def wrap(text, width, size=MDESC, weight=400):
    """Greedy line breaks so each line fits `width` points in Inter at `size`."""
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if not cur or METRICS.width(trial, size, weight) <= width:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


# ----------------------------------------------------------------------------- helpers
class Kit:
    """Recurring compositions (section titles, chips, numbered flow labels)."""

    def __init__(self, d: Diagram):
        self.d = d

    def section(self, id, x, y, text, key=None, color=C["muted"], group=""):
        """Tracked caps label, with a small colour key as in the dashboard's legends; (x, y) = top-left."""
        ln = caps(text, color)
        if key is None:
            return self.d.label(id, x, y, [ln], group=group)
        sq = 3.4
        self.d.band(f"{id}-key", x, y + (ln.style.line_h - sq) / 2, sq, sq, fill=key, rx=0.9, group=group)
        return self.d.label(id, x + sq + 2.8, y, [ln], group=group)

    @staticmethod
    def chip_line(text, tone, mono, size):
        color = TILES[tone][1]
        return code(text, size=size, color=color) if mono else Line(text, Style(size, 500, color, lh=round(size * 1.2, 2)))

    @staticmethod
    def chip_w(text, tone="grey", mono=False, padx=4.0, size=CHIP, glyph=0.0, gap=2.6):
        return Kit.chip_line(text, tone, mono, size).width() + 2 * padx + (glyph + gap if glyph else 0)

    def chip(self, id, x, y, text, tone="grey", mono=False, h=9.4, padx=4.0, size=CHIP, glyph=0.0, icon=None,
             group="", title=""):
        """A pill in one of the dashboard's chip tones, with an optional icon before the text."""
        w = self.chip_w(text, tone, mono, padx, size, glyph)
        fill, color = TILES[tone]
        self.d.card(id, x, y, w, h, [self.chip_line(text, tone, mono, size)],
                    icon=Icon(icon, glyph, color) if icon else None, layout="left", halign="left", fill=fill,
                    rx=h / 2, pad=0, padx=padx, gap=2.6, group=group, title=title)
        return w

    def chip_rows(self, prefix, rows, cx, y, tone="grey", mono=False, gap=3.0, row_gap=3.0, h=9.4, group=""):
        """Rows of chips, each row centred on cx. rows: list of lists of text."""
        n = 0
        for r, items in enumerate(rows):
            ws = [self.chip_w(t, tone, mono) for t in items]
            x = cx - (sum(ws) + gap * (len(items) - 1)) / 2
            for t, w in zip(items, ws):
                self.chip(f"{prefix}-{n}", x, y + r * (h + row_gap), t, tone, mono, h=h, group=group)
                x += w + gap
                n += 1
        return len(rows) * h + (len(rows) - 1) * row_gap

    def flow_label(self, id, num, color, x, y, lines, align="left", group="", r=4.2, halo=False):
        """Numbered badge + text block. (x, y) = top-left (align left), top-centre (center),
        or top-right (right) of the whole composition."""
        bd = 2 * r
        gap = 2.4
        tw = max(l.width() for l in lines) if lines else -gap
        total = bd + gap + tw
        left = {"left": x, "center": x - total / 2, "right": x - total}[align]
        first_h = lines[0].style.line_h if lines else bd
        self.d.badge(f"{id}-n", left + r, y + first_h / 2, num, color, r=r, group=group)
        if lines:
            self.d.label(id, left + bd + gap, y, lines, group=group, halo=halo)
        return left, total


def draw_brand(d: Diagram):
    """The top of the dashboard's sidebar: the ringed check, the name and the county."""
    g = "rail"
    cx, cy, r = 22.0, 25.0, 9.0
    d.band("brand-ring", cx - r, cy - r, 2 * r, 2 * r, fill=None, stroke=C["ring"], sw=1.0, rx=r, group=g)
    d.dot("brand-core", cx, cy, 5.9, C["teal"], group=g)
    d.glyph("brand-check", cx - 3.7, cy - 3.7, Icon("check", 7.4, "#FFFFFF"), group=g)
    d.label("brand-name", 36.5, 15.4,
            [Line("ClearPlate", Style(12.4, 600, "#FFFFFF", tracking=-0.01, lh=14.9, family=DISPLAY))], group=g)
    d.label("brand-place", 36.5, 30.6, [desc("Wake County, NC", size=6.4, color=C["side_muted"])], group=g)


def draw_header(d: Diagram, x0: float, x1: float):
    """The page header every dashboard page has: where, what, and chips on the right."""
    g = "header"
    d.label("breadcrumb", x0, 11.0,
            [Line("Wake County, North Carolina · Food inspections", Style(6.6, 500, C["muted"], lh=8.0))], group=g)
    d.label("title", x0, 20.0,
            [Line("Architecture", Style(22.0, 600, C["ink"], tracking=-0.02, lh=26.4, family=DISPLAY))], group=g)
    d.label("subtitle", x0, 47.5,
            [desc("Public Health Inspection Intelligence Platform: verified capture, versioned history, point-in-time "
                  "research and an aggregate-only public release", size=6.8)], group=g)
    k = Kit(d)
    chips = [("list-checks", "Each part names the code that runs it", "grey",
              "tests/test_docs.py fails when a part has no code behind it (P-019)"),
             ("shield-check", "Aggregate-only public release", "teal",
              "Only approved aggregate bundles leave the private workspace; nothing is published per facility.")]
    x = x1
    for i, (icon, text, tone, title) in reversed(list(enumerate(chips))):
        w = k.chip_w(text, tone, size=6.4, padx=6.0, glyph=7.6)
        x -= w
        k.chip(f"tag-{i}", x, 27.0, text, tone, h=14.0, padx=6.0, size=6.4, glyph=7.6, icon=icon, group=g,
               title=title)
        x -= 6.0


# ----------------------------------------------------------------------------- expanded view
def build_expanded(header: bool = True) -> Diagram:
    """Detailed view: an A4/A3 landscape page (with header) or slides (without)."""
    W = 860.0
    d = Diagram("inspection-expanded" if header else "inspection-expanded-slide", W, 100,
                "ClearPlate: expanded architecture",
                "A scheduled Python worker captures the three Wake County inspection feeds, accepts or rejects each "
                "payload, versions every visit, and installs immutable private releases. Private research pins a "
                "ready release, seals predictions before each origin and labels outcomes after the evidence cutoff; "
                "the historical analysis describes the release. Only approved aggregate bundles reach public/, which "
                "the Streamlit dashboard reads.")
    d.background = C["page"]
    k = Kit(d)

    # ------------------------------------------------------------------ grid
    RAIL = 112.0                               # the dark sidebar
    LX0, LX1 = 10.0, 104.0                     # its content: sources, external stores, legend
    BX0, BX1 = 118.0, 654.0                    # worker box
    IX0, IX1 = BX0 + 8.0, BX1 - 8.0
    TG = 10.0
    TW = (IX1 - IX0 - 4 * TG) / 5              # 96
    cols = [IX0 + i * (TW + TG) for i in range(5)]
    ccx = [c + TW / 2 for c in cols]
    RX0, RX1 = 668.0, 850.0                    # public side

    rail = d.band("rail", 0, 0, RAIL, 100, fill=C["side"], rx=0, group="rail",
                  title="Outside the worker: the county's feeds, the backup copy and the frozen study protocol")
    if header:
        draw_brand(d)
        draw_header(d, BX0, RX1)
        y0 = 66.0
    else:
        y0 = 10.0

    yT0, yT1 = y0 + 11, y0 + 47                # top band cards
    yB0 = y0 + 60                              # worker box top
    yCli0, yCli1 = yB0 + 17, yB0 + 31
    yLk0, yLk1 = yB0 + 34, yB0 + 56
    yR1lab = yB0 + 61
    yR1a, yR1b = yB0 + 71, yB0 + 135
    yR2lab = yB0 + 141
    yR2a, yR2b = yB0 + 151, yB0 + 215
    yR3lab = yB0 + 221
    yR3a, yR3b = yB0 + 231, yB0 + 295
    yA0, yA1 = yB0 + 309, yB0 + 322             # historical analysis strip
    yP0, yP1 = yB0 + 327, yB0 + 341
    yB1 = yB0 + 349
    yS0 = yB1 + 24                             # bottom band
    yS1 = yS0 + 92
    ym = [(yR1a + yR1b) / 2, (yR2a + yR2b) / 2, (yR3a + yR3b) / 2]

    # ------------------------------------------------------------------ top band: deployment, operations, governance
    g = "top"
    k.section("sec-deploy", IX0, y0, "Deployment", C["stripe"], group=g)
    k.section("sec-ops", 272, y0, "Operations", C["ink"], group=g)
    k.section("sec-gov", 532, y0, "Governance", C["amber_dark"], group=g)

    def actor_card(id, x0, x1, lines, icon, title):
        d.card(id, x0, yT0, x1 - x0, yT1 - yT0, lines, icon=icon, layout="left", halign="left",
               fill="#FFFFFF", stroke=C["line"], sw=0.6, rx=6, pad=3, padx=5.5, gap=5, group=g, title=title)

    actor_card("host", IX0, 262, [name("Single host"), desc("a Mac for now: Python 3.13,", size=6.2),
                                  desc("DuckDB, Streamlit dashboard", size=6.2)],
               tile("server", "grey"),
               "One host runs the worker and the dashboard; today a Mac, with an always-on host still open")
    actor_card("scheduler", 272, 392, [name("Scheduler"), desc("launchd: cycle at 10:17, 22:47", size=6.2),
                                       desc("capture, sealing, labels, health", size=6.2)],
               tile("calendar-clock", "grey"),
               "launchd runs wake-inspections cycle twice a day: a weekly capture, sealing inside each scoring "
               "window with retries after exit 75, labels once they mature, then a health check that shows a "
               "notification on any problem; each run adds a line to private/cycle_runs.jsonl")
    actor_card("maintainer", 402, 522, [name("Maintainer"), desc("protocols, evidence,", size=6.2),
                                        desc("labels and backups", size=6.2)],
               tile("square-terminal", "grey"),
               "Runs research, adjudication, health, backup and restore commands by hand")
    actor_card("governance", 532, IX1, [name("Approver & reviewer"), desc("approval files; independent", size=6.2),
                                       desc("review of evidence", size=6.2)],
               tile("stamp", "amber"),
               "The release approver signs approval files; the independent reviewer checks evidence and results")

    xs, xm, xg = 332.0, 462.0, 589.0
    d.arrow("a-scheduled", [(xs, yT1 + 0.6), (xs, yCli0 - 1.2)], FLOW["command"], sw=0.9, group=g,
            title="From the scheduler to the CLI: the cycle, twice a day")
    d.arrow("a-manual", [(xm, yT1 + 0.6), (xm, yCli0 - 1.2)], FLOW["command"], sw=0.9, group=g,
            title="From the maintainer to the CLI: manual commands")
    d.arrow("a-approval", [(xg, yT1 + 0.6), (xg, yCli0 - 1.2)], FLOW["approval"], sw=0.9, dash=APPROVAL_DASH,
            group=g, title="From the approver to the CLI: approval files for publish, rollback, model approval and "
            "registration")
    k.flow_label("l-scheduled", 1, FLOW["command"], xs + 5, yT1 + 2.4, [flowtxt("scheduled runs")], group=g)
    k.flow_label("l-manual", 2, FLOW["command"], xm + 5, yT1 + 2.4, [flowtxt("manual commands")], group=g)
    k.flow_label("l-approval", 3, FLOW["approval"], xg + 5, yT1 + 2.4, [flowtxt("approval files")], group=g)

    # ------------------------------------------------------------------ worker
    g = "worker"
    d.band("worker", BX0, yB0, BX1 - BX0, yB1 - yB0, fill="#FFFFFF", stroke=C["line"], sw=0.7, rx=10, group=g,
           title="wake-inspections worker: one Python package and CLI, one writer at a time")
    k.section("sec-worker", IX0, yB0 + 5.5, "wake-inspections worker", C["teal"], group=g)
    d.card("cli", IX0, yCli0, IX1 - IX0, yCli1 - yCli0,
           [flowtxt("wake-inspections › run · cycle · health · verify · publish · rollback · backup · restore · "
                    "analysis · research evaluate/approve-model/register/features/score/label · dashboard", size=5.9,
                    color=C["teal7"])],
           icon=Icon("terminal", 7.6, C["teal7"]), layout="left", halign="left", fill=C["teal_tint"],
           rx=(yCli1 - yCli0) / 2, pad=1.5, padx=7, gap=4.5, group=g, title="One CLI; every command takes --workspace PATH")
    d.card("lock", IX0, yLk0, IX1 - IX0, yLk1 - yLk0,
           [Line("Writer lock  ›  run receipt  ›  recovery", Style(6.8, 600, C["ink"], lh=8.2)),
            desc("fcntl LOCK_NB on private/locks/writer.lock (busy: exit 75); each run writes a STARTED receipt "
                 "and repairs crashed runs first", size=6.2)],
           icon=tile("lock-keyhole", "dark", size=13, glyph=8.2),
           layout="left", halign="left", fill=C["soft"], rx=6, pad=2, padx=5, gap=5.5, group=g,
           title="Single writer: one lock-holding run at a time")

    k.section("sec-row1", IX0, yR1lab, "Ingestion & history", C["teal"], group=g)
    k.section("sec-row2", IX0, yR2lab, "Operations & recovery", C["grey_text"], group=g)
    k.section("sec-row3", IX0, yR3lab, "Research · private", C["amber"], group=g)
    d.band("release-zone", cols[4] - 4.0, yR1lab - 3.0, TW + 8, yR3b + 4.0 - (yR1lab - 3.0),
           fill=C["page"], rx=7, group=g, title="Release: what leaves the worker")
    d.label("sec-release", ccx[4], yR1lab - 0.2, [caps("Release", size=5.5)], halign="center", group=g)

    def module(id, col, ya, yb, title_lines, text, icon, tone, dark=False, title=""):
        x = cols[col]
        d.band(id, x, ya, TW, yb - ya, fill=C["side"] if dark else "#FFFFFF", stroke=None if dark else C["line"],
               sw=0.6, rx=6, group=g, title=title)
        d.card(f"{id}-head", x + 5, ya + 5, TW - 10, 18,
               [name(t, color="#FFFFFF" if dark else C["ink"]) for t in title_lines],
               icon=tile(icon, "side" if dark else tone), layout="left", halign="left", fill=None, stroke=None,
               pad=0, gap=4.5, group=g)
        lines = wrap(text, TW - 10)
        d.label(f"{id}-desc", x + 5, ya + 27.5,
                [desc(t, size=MDESC, color=C["side_body"] if dark else C["ink2"]) for t in lines], group=g)
        if ya + 27.5 + len(lines) * round(MDESC * 1.22, 2) > yb - 3:
            d.warnings.append(f"{id}: text runs past the card")

    module("m-acquisition", 0, yR1a, yR1b, ["Source", "Acquisition"],
           "Pages the three layers by OBJECTID range and counts each layer before and after",
           "download", "teal", title="Live captures: three paged layer queries and their counts")
    module("m-acceptance", 1, yR1a, yR1b, ["Acceptance", "Checks"],
           "Thirteen ordered checks: payload hash, strict parse, headers, widths, counts, DuckDB load",
           "list-checks", "teal", title="Rejected payloads are kept with their reason code")
    module("m-history", 2, yR1a, yR1b, ["History &", "Identity"],
           "One history position per snapshot set; every change to a visit is a new version",
           "history", "teal", dark=True,
           title="Single source of truth for what was known when: silver.visit_version")
    module("m-warehouse", 3, yR1a, yR1b, ["Warehouse", "& Reports"],
           "Typed parsing, row dispositions, facts at their own grain and five reconciliation reports",
           "table-2", "teal")
    module("m-release", 4, yR1a, yR1b, ["Private", "Release"],
           "Hashed manifest, install or quarantine, atomic pointer swap, then ready.json",
           "package", "dark", title="Immutable private release under private/releases/<id>/")

    module("m-backup", 0, yR2a, yR2b, ["Backup &", "Restore"],
           "Copies catalog, payloads, releases, research, receipts and Step 5 decisions; restore must pass five checks",
           "archive-restore", "grey", title="backup --to DIR and restore --from DIR: every part of the "
           "workspace layout is copied or left out on purpose")
    module("m-verify", 1, yR2a, yR2b, ["Release", "Verification"],
           "verify re-hashes every listed file and repeats the structural checks",
           "badge-check", "grey")
    module("m-status", 2, yR2a, yR2b, ["Public", "Status"],
           "status.json: data vintage, last attempt and last good release; stale after 14 days",
           "clock", "grey", title="public/status.json, rewritten atomically by every run and publication")
    module("m-health", 3, yR2a, yR2b, ["Health", "& Alerts"],
           "Measures captures, cycle runs, origins, labels and disk space after each cycle; notifies on a problem",
           "activity", "grey", title="wake-inspections health: read-only measures and problems; it exits 1 "
           "on a problem, and the cycle then shows a Mac notification")

    module("m-features", 0, yR3a, yR3b, ["Eligibility &", "Features"],
           "As-of query on the pinned ready release: rank each visit's versions, then filter",
           "list-filter", "amber")
    module("m-scoring", 1, yR3a, yR3b, ["Sealed", "Scoring"],
           "Both registered models score each origin in its window: one sealed, idempotent batch",
           "stamp", "amber")
    module("m-labels", 2, yR3a, yR3b, ["Labels &", "Adjudication"],
           "Ten ordered rules at the evidence cutoff, with reviewed adjudication records as input",
           "clipboard-check", "amber")
    module("m-evaluation", 3, yR3a, yR3b, ["Evaluation"],
           "Brier skill against baselines, calibration and a facility-cluster bootstrap over rolling folds",
           "chart-line", "amber")

    # public bundle and publication: spans rows 2 and 3 of the release column
    x4 = cols[4]
    d.band("m-public", x4, yR2a, TW, yR3b - yR2a, fill="#FFFFFF", stroke=C["line"], sw=0.6, rx=6, group=g,
           title="Builds and publishes aggregate public bundles")
    d.card("m-public-head", x4 + 5, yR2a + 5, TW - 10, 18, [name("Public Bundle"), name("& Publication")],
           icon=tile("eye-off", "dark"), layout="left", halign="left", fill=None, stroke=None, pad=0, gap=4.5,
           group=g)
    py = yR2a + 27.5
    lines = wrap("Builds aggregate views, then applies four rules:", TW - 10)
    d.label("m-public-desc1", x4 + 5, py, [desc(t, size=MDESC) for t in lines], group=g)
    py += len(lines) * round(MDESC * 1.22, 2) + 3.5
    rules = [("D1", "≥ 10 facilities a cell"), ("D2", "complementary cells"), ("D3", "research deltas held"),
             ("D4", "same in every view")]
    for i, (rule, text) in enumerate(rules):
        d.card(f"m-public-rule-{i}", x4 + 5, py, 13, 8.6, [code(rule, size=5.3, color=C["grey_text"])],
               fill=C["grey_tint"], rx=2.2, pad=0, padx=0, group=g)
        d.label(f"m-public-rule-{i}-t", x4 + 21, py + 0.6, [desc(text, size=MDESC, color=C["ink"])], group=g)
        py += 11.2
    py += 1.5
    lines = wrap("publish needs an approval file; rollback re-checks the exposure ledger", TW - 10)
    d.label("m-public-desc2", x4 + 5, py, [desc(t, size=MDESC) for t in lines], group=g)
    if py + len(lines) * round(MDESC * 1.22, 2) > yR3b - 3:
        d.warnings.append("m-public: text runs past the card")

    # module flows
    for r, y in enumerate([ym[0], ym[2]]):
        for c in range(4):
            d.arrow(f"a-row{r}-{c}", [(cols[c] + TW + 0.6, y), (cols[c + 1] - 1.2, y)], FLOW["data"], sw=0.85,
                    group=g)
    d.arrow("a-slices", [(ccx[4], yR1b + 0.6), (ccx[4], yR2a - 1.2)], FLOW["public"], sw=0.85, group=g,
            title="From the private release to the public bundle: descriptive slices")
    k.flow_label("l-slices", 5, FLOW["public"], ccx[4] + 4.5, yR1b + 3.2, [flowtxt("tables")], group=g)

    d.card("persistence", IX0, yP0, IX1 - IX0, yP1 - yP0,
           [Line("Workspace I/O  ·  DuckDB catalog transactions, Parquet and CSV files, and temp file, fsync and "
                 "os.replace for every pointer", Style(6.5, 600, C["grey_text"], lh=7.8))],
           icon=Icon("database", 7.6, C["grey_text"]), layout="left", halign="left", fill=C["grey_tint"],
           rx=(yP1 - yP0) / 2, pad=1.5, padx=7, gap=4.5, group=g)
    d.card("analysis", cols[1], yA0, IX1 - cols[1], yA1 - yA0,
           [Line("Historical analysis  ›  annual scores, trend models, stable panel, violation survivorship, "
                 "raw-row check  →  private/analysis/", Style(6.3, 600, C["amber_text"], lh=7.6))],
           icon=Icon("chart-line", 7.6, C["amber_text"]), layout="left", halign="left", fill=C["amber_tint"],
           rx=(yA1 - yA0) / 2, pad=1.5, padx=7, gap=4.5, group=g,
           title="analysis --protocol: the Step 6 historical analysis of one private release")
    d.arrow("a-pinned", [(ccx[0], yP0 - 0.6), (ccx[0], yR3b + 1.2)], FLOW["data"], sw=0.85, group=g,
            title="From the catalog to Eligibility and Features: the pinned ready release")
    k.flow_label("l-pinned", 6, FLOW["data"], ccx[0] + 5, yR3b + 3.3, [flowtxt("pinned ready release")], group=g)

    # ------------------------------------------------------------------ the sidebar: sources and external stores
    g = "sources"

    def rail_card(id, ya, yb, title_lines, lines, icon, title, layout="top"):
        d.card(id, LX0, ya, LX1 - LX0, yb - ya, [name(t, color="#FFFFFF") for t in title_lines] + lines,
               icon=tile(icon, "side", size=15, glyph=9.4), layout=layout, halign="center", fill=C["side_card"],
               stroke=C["side_line"], sw=0.6, rx=6, pad=4, gap=4, group=g, title=title)

    k.section("sec-sources", LX0, y0, "Sources", color=C["side_caps"], group=g)
    d.band("sources", LX0, yT0, LX1 - LX0, yR1b - yT0, fill=C["side_card"], stroke=C["side_line"], sw=0.6, rx=6,
           group=g, title="Wake County open data, published on ArcGIS Hub under CC BY 4.0")
    d.card("sources-head", LX0 + 5, yT0 + 5, LX1 - LX0 - 10, 18,
           [name("Wake County", color="#FFFFFF"), name("Open Data", color="#FFFFFF")],
           icon=tile("globe", "side"), layout="left", halign="left", fill=None, stroke=None, pad=0, gap=4.5, group=g)
    d.label("sources-desc", LX0 + 5, yT0 + 27, [desc("ArcGIS layers · CC BY 4.0", size=6.0, color=C["side_muted"]),
                                               desc("paged by OBJECTID range", size=6.0, color=C["side_muted"])],
            group=g)
    fy = yT0 + 46
    for i, (fname, fdesc) in enumerate([("Inspections", "layer 1 · visits, scores"),
                                        ("Violations", "layer 2 · codes, notes"),
                                        ("Inventory", "layer 0 · restaurants"),
                                        ("Layer counts", "returnCountOnly")]):
        d.card(f"feed-{i}", LX0 + 5, fy, LX1 - LX0 - 10, 23,
               [Line(fname, Style(6.6, 600, "#FFFFFF", lh=8.0)), desc(fdesc, size=5.9, color=C["side_text"])],
               fill=C["side_active"], rx=4, halign="left", pad=3, padx=5, gap=0, group=g)
        fy += 27
    if fy > yR1b - 3:
        d.warnings.append("sources: feeds run past the card")
    d.label("sources-note", LX0 + 5, fy + 1, [desc("counted before and", size=6.0, color=C["side_muted"]),
                                             desc("after each weekly pull", size=6.0, color=C["side_muted"])], group=g)
    d.arrow("a-capture", [(LX1 + 0.6, ym[0]), (cols[0] - 1.2, ym[0])], FLOW["capture"], sw=0.9, group=g,
            title="From the Wake County feeds to Source Acquisition: weekly layer pulls and layer counts")
    k.flow_label("l-capture", 4, FLOW["capture"], (LX1 + BX0) / 2, ym[0] - 12.0, [], align="center", group=g)

    k.section("sec-backup", LX0, yR2lab, "Backup target", color=C["side_caps"], group=g)
    rail_card("offhost", yR2a, yR2b, ["Encrypted backup"],
              [desc("separate access boundary;", size=6.0, color=C["side_muted"]),
               code("backup_manifest.json", size=5.4, color=C["side_text"])],
              "hard-drive", "An encrypted backup copy kept in a distinct access boundary")
    d.arrow("a-backup", [(LX1 + 1.2, ym[1]), (cols[0] - 1.2, ym[1])], FLOW["capture"], sw=0.85, head_start=True,
            group=g, title="Between Backup and Restore and the backup copy: backup and restore")
    k.flow_label("l-backup", 10, FLOW["capture"], (LX1 + BX0) / 2, ym[1] - 12.0, [], align="center", group=g)

    k.section("sec-protocol", LX0, yR3lab, "Study protocol", color=C["side_caps"], group=g)
    rail_card("protocol", yR3a, yR3b, ["Frozen protocol"],
              [desc("TOML plus approval;", size=6.0, color=C["side_muted"]),
               desc("two approved models;", size=6.0, color=C["side_muted"]),
               desc("8 weekly captures first", size=6.0, color=C["side_muted"])],
              "scroll-text", "research register freezes the protocol and its two approved models, only after 8 weekly "
              "captures and with visit history, before the first origin's scoring window opens")
    d.arrow("a-protocol", [(LX1 + 0.6, ym[2]), (cols[0] - 1.2, ym[2])], FLOW["data"], sw=0.85, group=g,
            title="From the frozen protocol to Eligibility and Features")

    # the legend, where the dashboard's sidebar lists its pages: each line drawn on a light swatch
    g = "legend"
    ly = yR3b + 18.0
    k.section("legend-title", LX0, ly, "Legend", color=C["side_caps"], group=g)
    ly += 12.0
    entries = [("Command or schedule", FLOW["command"], None, False),
               ("Approval file", FLOW["approval"], APPROVAL_DASH, False),
               ("Capture or backup", FLOW["capture"], None, False),
               ("Module data flow", FLOW["data"], None, False),
               ("Publish or public read", FLOW["public"], None, False),
               ("Workspace read / write", FLOW["io"], None, True)]
    for i, (text, color, dash, both) in enumerate(entries):
        d.band(f"lg-{i}-swatch", LX0, ly, 20, 8, fill=C["page"], rx=2.5, group=g)
        d.arrow(f"lg-{i}", [(LX0 + 3.2, ly + 4), (LX0 + 16.8, ly + 4)], color, sw=0.85, dash=dash, head_start=both,
                group=g)
        d.label(f"lg-{i}-t", LX0 + 24, ly + 0.3, [desc(text, size=5.9, color=C["side_text"])], group=g)
        ly += 11.0
    d.band("lg-badge-swatch", LX0, ly, 20, 8, fill=C["page"], rx=2.5, group=g)
    d.badge("lg-badge", LX0 + 10, ly + 4, "1", C["ink"], r=3.2, group=g)
    d.label("lg-badge-t", LX0 + 24, ly + 0.3, [desc("Numbered key flow", size=5.9, color=C["side_text"])], group=g)
    ly += 15.0

    # the sidebar's footer: a status line and what never leaves the workspace
    g = "rail-footer"
    d.band("rail-rule", LX0, ly, LX1 - LX0, 0.6, fill=C["side_line"], rx=0, group=g)
    ly += 7.0
    d.dot("rail-dot", LX0 + 2.6, ly + 3.7, 2.4, C["ok_dot"], group=g)
    d.label("rail-status", LX0 + 8, ly, [Line("Open data · CC BY 4.0", Style(6.2, 500, C["side_strong"], lh=7.6))],
            group=g)
    ly += 11.0
    lines = wrap("Private research data never reaches public/: the dashboard and every download read only approved "
                 "aggregate bundles.", LX1 - LX0, size=5.8)
    lines += [""] + wrap("Release IDs are the first 32 hex characters of a SHA-256 over canonical JSON.", LX1 - LX0,
                         size=5.8)
    d.label("rail-note", LX0, ly, [desc(t, size=5.8, color=C["side_muted"]) for t in lines], group=g)
    rail_bottom = ly + len(lines) * round(5.8 * 1.22, 2)

    # ------------------------------------------------------------------ public side (right)
    g = "public"
    k.section("sec-users", RX0, y0, "Public users", C["teal_dark"], group=g)
    xv = (RX0 + RX1) / 2
    vname = name("Public visitor / analyst", size=7.2)
    vw = 16 + 5 + vname.width() + 4
    d.card("visitor", xv - vw / 2, yT0 + 4, vw, yT1 - yT0 - 8, [vname],
           icon=tile("users", "grey", size=16, glyph=9.4, round_=True), layout="left",
           halign="left", fill=None, stroke=None, pad=1, padx=2, gap=5, group=g,
           title="A public visitor or analyst")

    # the browser shows the dashboard itself: its sidebar with the five pages, and the page beside it
    k.section("sec-presentation", RX0, yB0 + 5.5, "Presentation", C["teal_dark"], group=g)
    FY0, FY1 = yCli0, yR1b
    bar = 11.2
    d.band("browser-frame-bg", RX0, FY0, RX1 - RX0, FY1 - FY0, fill=C["page"], rx=6, group=g)
    d.band("browser-bar", RX0, FY0, RX1 - RX0, bar, fill="#FFFFFF", rx=6, group=g)
    d.band("browser-bar-flat", RX0, FY0 + 6.0, RX1 - RX0, bar - 6.0, fill="#FFFFFF", rx=0, group=g)
    d.band("browser-bar-rule", RX0, FY0 + bar - 0.5, RX1 - RX0, 0.5, fill=C["line"], rx=0, group=g)
    for i in range(3):
        d.dot(f"browser-dot-{i}", RX0 + 6.5 + i * 4.6, FY0 + 5.6, 1.35, C["stripe"], group=g)
    d.label("browser-label", RX0 + 22, FY0 + 1.9, [desc("Web browser", size=6.0, color=C["muted"])], group=g)
    SB = 70.0                                   # the small sidebar's width
    ay0 = FY0 + bar
    d.band("mini-side", RX0, ay0, SB, FY1 - ay0, fill=C["side"], rx=6, group=g)
    d.band("mini-side-top", RX0, ay0, SB, 7.0, fill=C["side"], rx=0, group=g)
    d.band("mini-side-right", RX0 + SB - 7.0, ay0, 7.0, FY1 - ay0, fill=C["side"], rx=0, group=g)
    d.band("mini-ring", RX0 + 5.5, ay0 + 5.5, 8.0, 8.0, fill=None, stroke=C["ring"], sw=0.6, rx=4.0, group=g)
    d.dot("mini-core", RX0 + 9.5, ay0 + 9.5, 2.6, C["teal"], group=g)
    d.label("mini-name", RX0 + 16.5, ay0 + 5.6,
            [Line("ClearPlate", Style(6.4, 600, "#FFFFFF", tracking=-0.01, lh=7.7, family=DISPLAY))], group=g)
    ny = ay0 + 19.0
    for i, page in enumerate(["Overview", "Violation intelligence", "Geography", "Predictive research",
                              "Data reliability"]):
        if i == 0:
            d.band("mini-nav-active", RX0 + 3.5, ny - 1.6, SB - 7.0, 10.4, fill=C["side_active"], rx=2.6, group=g)
        d.label(f"mini-nav-{i}", RX0 + 8.0, ny,
                [Line(page, Style(5.2, 500, "#FFFFFF" if i == 0 else C["side_text"], lh=7.2))], group=g,
                title="A page of the dashboard")
        ny += 12.6
    mx0, mx1 = RX0 + SB + 6.0, RX1 - 6.0
    k.chip("fresh-chip", mx0, ay0 + 5.5, "Fresh: vintage, last good release", "teal", h=9.0, padx=3.2, size=5.0,
           glyph=5.4, icon="clock", group=g, title="Freshness chip, driven by public/status.json")
    d.label("dashboard", mx0, ay0 + 18.5, [name("Streamlit dashboard", size=7.2)], group=g,
            title="Streamlit pages over the public bundle")
    notes = wrap("Every view cites one public release and has a CSV download. No facility rankings, profiles or "
                 "predictions.", mx1 - mx0, size=5.6)
    d.label("dashboard-note", mx0, ay0 + 30.0, [desc(t, size=5.6, color=C["ink2"]) for t in notes], group=g)
    cy0 = ay0 + 30.0 + len(notes) * round(5.6 * 1.22, 2) + 5.0
    if cy0 + 18 > FY1 - 4:
        d.warnings.append("browser: the page runs past the frame")
    d.band("mini-card", mx0, cy0, mx1 - mx0, FY1 - 5.0 - cy0, fill="#FFFFFF", stroke=C["line"], sw=0.5, rx=3.5,
           group=g)
    heights = [0.55, 0.8, 0.62, 0.9, 0.7, 0.58, 0.95, 0.75, 0.66, 0.84, 0.6, 0.4]
    bw, bx = (mx1 - mx0 - 10) / len(heights), mx0 + 5
    base = FY1 - 9.0
    tall = base - cy0 - 6.0
    for i, hgt in enumerate(heights):
        d.band(f"mini-bar-{i}", bx + i * bw + 0.5, base - tall * hgt, bw - 1.2, tall * hgt,
               fill=C["teal"] if i < len(heights) - 1 else UI.TEAL_LIGHT, rx=0.6, group=g)
    d.band("browser-frame", RX0, FY0, RX1 - RX0, FY1 - FY0, fill=None, stroke=C["line"], sw=0.7, rx=6, group=g,
           title="Web browser")
    d.arrow("a-visitor", [(xv, yT1 + 0.6), (xv, FY0 - 1.2)], FLOW["public"], sw=0.8, group=g,
            title="The visitor uses the dashboard in a browser")

    k.section("sec-public-out", RX0, yR2lab, "Public output", C["teal_dark"], group=g)
    PY0, PY1 = yR2a, yR3b
    d.band("public-out", RX0, PY0, RX1 - RX0, PY1 - PY0, fill="#FFFFFF", stroke=C["line"], sw=0.7, rx=8,
           group=g, title="public/: the only data that is served")
    d.card("public-bundle", RX0 + 7, PY0 + 6, RX1 - RX0 - 14, 24,
           [name("Approved bundle", size=7.2), code("public/releases/<public_release_id>/", size=5.4, color=C["muted"])],
           icon=tile("folder-open", "teal"), layout="left", halign="left", fill=None, stroke=None, pad=0, gap=5,
           group=g)
    h = k.chip_rows("bundle", [["views/*.parquet", "csv/*.csv"], ["metrics.json", "filters.json", "manifest.json"]],
                    xv, PY0 + 34, "grey", mono=True, group=g)
    sep = PY0 + 34 + h + 7
    d.band("public-sep-1", RX0 + 7, sep, RX1 - RX0 - 14, 0.5, fill=C["line"], rx=0, group=g)
    d.card("public-pointer", RX0 + 7, sep + 5, RX1 - RX0 - 14, 24,
           [code("current.json · status.json", size=6.2, color=C["ink"]),
            desc("swapped atomically; vintage, last", size=6.0), desc("attempt and last good release", size=6.0)],
           icon=tile("clock", "teal"), layout="left", halign="left", fill=None, stroke=None, pad=0, gap=5, group=g)
    sep2 = sep + 36
    d.band("public-sep-2", RX0 + 7, sep2, RX1 - RX0 - 14, 0.5, fill=C["line"], rx=0, group=g)
    d.card("public-rule", RX0 + 7, sep2 + 5, RX1 - RX0 - 14, 24,
           [name("Aggregate cells only", size=7.2), desc("≥ 10 facilities per cell; no facility", size=6.0),
            desc("or visit identifiers anywhere", size=6.0)],
           icon=tile("shield-check", "teal"), layout="left", halign="left", fill=None, stroke=None, pad=0, gap=5,
           group=g)
    if sep2 + 29 > PY1 - 2:
        d.warnings.append("public-out: content runs past the card")
    d.arrow("a-publish", [(IX1 + 0.6, (PY0 + PY1) / 2), (RX0 - 1.2, (PY0 + PY1) / 2)], FLOW["public"], sw=0.9,
            group=g, title="From Public Bundle and Publication to public/: publish")
    k.flow_label("l-publish", 8, FLOW["public"], (BX1 + RX0) / 2, (PY0 + PY1) / 2 - 12.0, [], align="center",
                 group=g)
    d.arrow("a-read", [(xv, PY0 - 0.6), (xv, FY1 + 1.2)], FLOW["public"], sw=0.9, group=g,
            title="From public/ to the dashboard: read-only mount")
    k.flow_label("l-read", 9, FLOW["public"], xv + 5, FY1 + 3.6, [flowtxt("read-only mount")], group=g)

    # ------------------------------------------------------------------ private workspace (bottom left)
    g = "private"
    xa = 290.0
    d.arrow("a-io", [(xa, yP1 + 1.2), (xa, yS0 - 1.2)], FLOW["io"], sw=0.9, head_start=True, group=g,
            title="Between the worker and private/: SQL and file read and write")
    k.flow_label("l-io", 7, FLOW["io"], xa + 6, yB1 + 7.5, [flowtxt("SQL and file read / write")], group=g)
    SX0, SX1 = BX0, 582.0
    d.band("store", SX0, yS0, SX1 - SX0, yS1 - yS0, fill="#FFFFFF", stroke=C["line"], sw=0.7, rx=8, group=g,
           title="private/: never served")
    d.card("store-head", SX0 + 9, yS0 + 9, 84, 20, [code("private/", size=9.0)],
           icon=tile("folder-lock", "dark", size=19, glyph=11.5), layout="left", halign="left",
           fill=None, stroke=None, pad=0, gap=6, group=g)
    d.label("store-sub", SX0 + 9, yS0 + 35,
            [desc("never served; written", size=6.4, color=C["muted"]),
             desc("by one run at a time", size=6.4, color=C["muted"])], group=g)
    d.band("store-div", SX0 + 104, yS0 + 10, 0.6, yS1 - yS0 - 20, fill=C["line"], rx=0, group=g)
    items = [("catalog.duckdb", "control, silver and history tables"), ("raw/sha256/", "payload bytes by hash"),
             ("receipts/<run_id>/", "run, sources, rejected, approval"), ("staging/<run_id>/", "one run's work files"),
             ("locks/writer.lock", "the single-writer lock"), ("current.json", "the private release pointer"),
             ("source_contract.json", "Step 5 decisions"), ("cycle_runs.jsonl", "one line per cycle run"),
             ("releases/<id>/", "tables, history, reports, ready"), ("releases/.failed/", "quarantined installs"),
             ("candidates/<id>/", "public bundles awaiting approval"),
             ("research/<protocol>/", "features, predictions, labels"), ("models/<version>/", "registered models"),
             ("analysis/<protocol>/", "historical analysis by release"), ("ledger/", "every public value released")]
    rows, col_w = 8, 178
    for i, (path, what) in enumerate(items):
        cx = SX0 + 114 + (i // rows) * col_w
        cy = yS0 + 7 + (i % rows) * 10.0
        right = SX1 - 4 if i // rows else cx + col_w - 8
        pw = METRICS.width(path, 6.0, 500, family=MONO)
        if cx + 6.5 + pw + 3.5 + METRICS.width(what, 6.1, 400) > right:
            d.warnings.append(f"private/: {path} runs past its column")
        d.band(f"store-bullet-{i}", cx, cy + 2.4, 3.2, 3.2, fill=C["stripe"], rx=0.8, group=g)
        d.label(f"store-item-{i}", cx + 6.5, cy, [code(path, size=6.0)], group=g)
        d.label(f"store-what-{i}", cx + 6.5 + pw + 3.5, cy, [Line(what, Style(6.1, 400, C["muted"], lh=7.6))],
                group=g)

    # ------------------------------------------------------------------ crash-safe release (bottom middle)
    g = "crash"
    CX0, CX1 = 592.0, RX1
    d.band("crash", CX0, yS0, CX1 - CX0, yS1 - yS0, fill="#FFFFFF", stroke=C["line"], sw=0.7, rx=8, group=g,
           title="How a release is installed, and what the next run repairs after a crash")
    d.label("crash-title", CX0 + 9, yS0 + 7.0, [name("Crash-safe release", size=8.0)], group=g)
    d.label("crash-sub", CX0 + 9, yS0 + 17.5, [desc("Install, point, then ready", size=6.0, color=C["muted"])],
            group=g)
    sg = 10.0
    sw_ = (CX1 - CX0 - 18 - 3 * sg) / 4
    steps = [("Stage", "staging/"), ("Install", "releases/<id>/"), ("Point", "current.json"), ("Ready", "ready.json")]
    repairs = [("discards", "the staging"), ("reuses it, or", "quarantines it"), ("writes the", "missing ready.json"),
               ("nothing to", "repair")]
    sy0, sy1 = yS0 + 29.0, yS0 + 52.0
    for i, ((sname, sfile), (r1, r2)) in enumerate(zip(steps, repairs)):
        sx = CX0 + 9 + i * (sw_ + sg)
        last = i == len(steps) - 1
        d.card(f"crash-step-{i}", sx, sy0, sw_, sy1 - sy0,
               [Line(f"{i + 1} · {sname}", Style(5.5, 500, C["side_muted"] if last else C["muted"], lh=6.8)),
                code(sfile, size=5.3, color="#FFFFFF" if last else C["ink"])],
               fill=C["side"] if last else "#FFFFFF", stroke=None if last else C["line"], sw=0.6, rx=4.5,
               halign="left", pad=2.5, padx=3.8, gap=0, group=g)
        d.label(f"crash-repair-{i}", sx + sw_ / 2, sy1 + 12.0,
                [desc(r1, size=5.7), desc(r2, size=5.7)], halign="center", group=g)
        if i < 3:
            d.arrow(f"crash-a-{i}", [(sx + sw_ + 2.0, (sy0 + sy1) / 2), (sx + sw_ + sg - 2.4, (sy0 + sy1) / 2)],
                    C["arrow_grey"], sw=0.8, group=g)
    d.label("crash-caption", CX0 + 9, sy1 + 3.5,
            [desc("If the run stops after this step, the next run:", size=5.8, color=C["muted"], weight=500)],
            group=g)
    d.label("crash-note", CX0 + 9, yS1 - 10.0,
            [desc("Each repair is recorded in the next run's receipt.", size=5.8, color=C["teal7"], weight=500)],
            group=g)

    # ------------------------------------------------------------------ prediction clock (bottom strip)
    # drawn like the research page's "How one forecast month works": coloured blocks, not to scale
    g = "clock"
    yC0, yC1 = yS1 + 10.0, yS1 + 10.0 + 88.0
    KX0, KX1 = BX0, RX1
    d.band("clock", KX0, yC0, KX1 - KX0, yC1 - yC0, fill="#FFFFFF", stroke=C["line"], sw=0.7, rx=8, group=g,
           title="When features, scores, outcomes and labels are fixed for one prediction origin")
    d.label("clock-title", KX0 + 10, yC0 + 7.0, [name("Prediction clock", size=8.0)], group=g)
    d.label("clock-sub", KX0 + 10, yC0 + 17.5,
            [desc("One origin, from features to labels, for the first planned origin, 1 March 2027; segments are not "
                  "to scale", size=6.0, color=C["muted"])], group=g)
    blocks = [  # (width, fill, stroke, title colour, detail colour, title, detail lines)
        (148.0, C["teal_tint"], None, C["teal7"], C["teal7"], "Features and eligibility",
         ["only events dated before the origin"]),
        (118.0, C["side"], None, "#FFFFFF", C["side_body"], "Sealed",
         ["both models score in", "[origin − 24 h, origin − 15 min)"]),
        (214.0, C["amber_tint"], None, C["amber_text"], C["amber_text"], "Outcome window · 180 days",
         ["does the first routine visit, from the origin date", "to 179 days later, score below 96?"]),
        (108.0, "hatch", None, C["ink"], C["ink"], "Grace · 28 days", ["late records still count"]),
        (108.0, "#FFFFFF", C["line"], C["ink"], C["ink2"], "Labels, then evaluation", ["after the evidence cutoff"]),
    ]
    gap = 4.0
    if abs(sum(b[0] for b in blocks) + gap * (len(blocks) - 1) - (KX1 - KX0 - 20)) > 0.01:
        d.warnings.append("clock: the blocks do not fill the card")
    by0, by1 = yC0 + 29.0, yC0 + 59.5
    bx = KX0 + 10
    edges = []
    for i, (bw_, fill, stroke, tcol, dcol, btitle, detail) in enumerate(blocks):
        d.card(f"clock-block-{i}", bx, by0, bw_, by1 - by0,
               [Line(btitle, Style(6.4, 600, tcol, lh=7.8))] + [desc(t, size=5.8, color=dcol) for t in detail],
               fill=fill, stroke=stroke, sw=0.6, rx=4.5, halign="left", valign="top", pad=4.0, padx=5.0, gap=0,
               group=g)
        bx += bw_ + gap
        edges.append(bx - gap / 2)
    ty = by1 + 7.0
    for i, (label, when) in enumerate([("origin", "1 Mar 2027, 00:00 local"), ("horizon end", "27 Aug 2027"),
                                       ("evidence cutoff", "25 Sep 2027, 04:00 UTC")]):
        x = edges[i + 1]
        d.band(f"clock-tick-{i}", x - 0.4, by1 + 1.5, 0.8, 4.0, fill=C["ink"], rx=0.2, group=g)
        d.label(f"clock-when-{i}", x, ty,
                [Line(f"{label} · {when}", Style(5.9, 500, C["ink"], lh=7.2))], halign="center", group=g)
    note = wrap("Only versions received and evidence recorded before the cutoff count toward a label.",
                edges[1] - 60 - (KX0 + 10), size=5.9)
    d.label("clock-note", KX0 + 10, ty, [desc(t, size=5.9, color=C["amber_text"]) for t in note], group=g)
    if ty + len(note) * round(5.9 * 1.22, 2) > yC1 - 3:
        d.warnings.append("clock: the note runs past the card")

    H = yC1 + 10.0
    if rail_bottom > H - 8:
        d.warnings.append("the sidebar runs past the page")
    d.H = H
    rail.h = H
    return d
