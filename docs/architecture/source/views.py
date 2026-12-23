"""
views.py - content and layout of the inspection platform architecture figure.

Edit labels here. Every coordinate is in points (1 pt = 1/72 in). The expanded view is 860 pt
(303 mm) wide: A3 landscape at 100 %, or A4 landscape fitted to the page (about 85 %).
"""
from diagram import Diagram, Icon, Line, Style, METRICS

# ----------------------------------------------------------------------------- palette
C = dict(
    ink="#0F172A", ink2="#334155", ink3="#475569", ink4="#64748B", rule="#CBD5E1", rule2="#E2E8F0",
    slate0="#F8FAFC", slate1="#EEF2F6",
    navy="#0B1F3A", navy2="#1E3A5F", navy1="#E6ECF4", navy0="#F5F7FB", navy3="#AEBBD0",
    teal7="#0F766E", teal6="#0D9488", teal3="#86CFC4", teal2="#B4E2DB", teal1="#DDF2EE", teal0="#F3FAF8",
    emer7="#047857", emer6="#059669", emer3="#8DD3B0", emer2="#B5E3CB", emer1="#DCF2E6", emer0="#F2FAF5",
    blue7="#24518A", blue6="#3A6AA8", blue3="#9DBBE0", blue2="#C3D5EC", blue1="#E1EAF6", blue0="#F3F7FC",
    vio7="#5B3FB0", vio6="#6E55C8", vio3="#B9A9EA", vio2="#D6CDF2", vio1="#ECE7FB", vio0="#F7F5FE",
    amb7="#975A0E", amb6="#C27417", amb3="#E8B56E", amb2="#F2D4A4", amb1="#FBEBD3", amb0="#FFF8EE",
)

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
NAME = 7.4      # component names
DESC = 6.5      # descriptions, arrow labels
MDESC = 6.2     # module descriptions
CHIP = 6.2      # chips, record lists, legend
CAPS = 6.3      # section labels (bold caps, tracked)


def name(t, size=NAME, color=C["ink"], weight=600):
    return Line(t, Style(size, weight, color, lh=round(size * 1.2, 2)))


def desc(t, size=DESC, color=C["ink3"], weight=400):
    return Line(t, Style(size, weight, color, lh=round(size * 1.22, 2)))


def caps(t, color, size=CAPS):
    return Line(t, Style(size, 700, color, tracking=0.085, upper=True, lh=round(size * 1.22, 2)))


def flowtxt(t, color=C["ink2"], size=DESC, weight=500):
    return Line(t, Style(size, weight, color, lh=round(size * 1.22, 2)))


def ibadge(name_, color, fill, size=13.0, glyph=8.6, stroke=None, round_=False):
    return Icon(name_, glyph, color, badge=fill, badge_size=size, badge_stroke=stroke, badge_round=round_)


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

    def section(self, id, x, y, text, color, group=""):
        """Small coloured square + tracked caps label; (x, y) = top-left."""
        ln = caps(text, color)
        sq = 3.2
        self.d.band(f"{id}-key", x, y + (ln.style.line_h - sq) / 2, sq, sq, fill=color, rx=0.8, group=group)
        return self.d.label(id, x + sq + 2.6, y, [ln], group=group)

    def chip(self, id, x, y, text, color, fill, stroke, h=9.4, padx=3.4, weight=500, group="", size=CHIP):
        ln = Line(text, Style(size, weight, color, lh=round(size * 1.2, 2)))
        w = ln.width() + 2 * padx
        self.d.card(id, x, y, w, h, [ln], fill=fill, stroke=stroke, sw=0.5, rx=2.4, pad=0, padx=padx,
                    group=group)
        return w

    @staticmethod
    def chip_w(text, padx=3.4, weight=500, size=CHIP):
        return METRICS.width(text, size, weight) + 2 * padx

    def chip_rows(self, prefix, rows, cx, y, style, gap=3.0, row_gap=3.0, h=9.4, group=""):
        """Rows of chips, each row centred on cx. rows: list of lists of text."""
        col, fill, stroke = style
        n = 0
        for r, items in enumerate(rows):
            ws = [self.chip_w(t) for t in items]
            x = cx - (sum(ws) + gap * (len(items) - 1)) / 2
            for t, w in zip(items, ws):
                self.chip(f"{prefix}-{n}", x, y + r * (h + row_gap), t, col, fill, stroke, h=h, group=group)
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


def draw_header(d: Diagram, title: str, subtitle: str, W: float):
    g = "header"
    tsize = 12.5
    bx, by, bs, arm = 10.0, 9.0, 24.0, 6.0
    for i, (px, py, sx, sy) in enumerate([(bx, by, 1, 1), (bx + bs, by, -1, 1),
                                          (bx, by + bs, 1, -1), (bx + bs, by + bs, -1, -1)]):
        d.arrow(f"logo-corner-{i}", [(px, py + sy * arm), (px, py), (px + sx * arm, py)],
                C["navy2"], sw=1.1, head_end=False, group=g)
    gs = bs - 9
    d.glyph("logo-glyph", bx + (bs - gs) / 2, by + (bs - gs) / 2, Icon("utensils", gs, C["navy"]), group=g)
    tx = bx + bs + 8
    d.label("title", tx, by - 0.5, [Line(title, Style(tsize, 700, C["navy"], lh=round(tsize * 1.2, 2)))], group=g)
    d.label("subtitle", tx, by + tsize * 1.2 + 1.5, [desc(subtitle, size=7.1, color=C["ink3"])], group=g)
    ln = Line("Aggregate-only public release", Style(6.0, 700, C["amb7"], tracking=0.08, upper=True, lh=7.2))
    tw = ln.width() + 13
    d.card("tag-aggregate", W - 10 - tw, by + bs / 2 - 6.25, tw, 12.5, [ln], fill=C["amb0"], stroke=C["amb3"],
           sw=0.6, rx=6.25, pad=0, padx=6.5, group=g,
           title="Only approved aggregate bundles leave the private workspace; nothing is published per facility.")
    rule_y = by + bs + 7.5
    d.band("header-rule", 10, rule_y, W - 20, 0.6, fill=C["rule2"], rx=0, group=g)
    return rule_y + 8.5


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
    k = Kit(d)
    y0 = draw_header(d, "ClearPlate: Expanded Architecture",
                     "Public Health Inspection Intelligence Platform for Wake County food inspections: verified "
                     "capture, versioned history, point-in-time research and an aggregate-only public release",
                     W) if header else 10.0

    # ------------------------------------------------------------------ grid
    LX0, LX1 = 10.0, 104.0                     # sources and external stores
    BX0, BX1 = 118.0, 654.0                    # worker box
    IX0, IX1 = BX0 + 8.0, BX1 - 8.0
    TG = 10.0
    TW = (IX1 - IX0 - 4 * TG) / 5              # 96
    cols = [IX0 + i * (TW + TG) for i in range(5)]
    ccx = [c + TW / 2 for c in cols]
    RX0, RX1 = 668.0, 850.0                    # public side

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
    k.section("sec-deploy", IX0, y0, "Deployment", C["ink3"], group=g)
    k.section("sec-ops", 272, y0, "Operations", C["navy2"], group=g)
    k.section("sec-gov", 532, y0, "Governance", C["vio7"], group=g)

    def actor_card(id, x0, x1, lines, icon, fill, stroke, title):
        d.card(id, x0, yT0, x1 - x0, yT1 - yT0, lines, icon=icon, layout="left", halign="left",
               fill=fill, stroke=stroke, sw=0.6, rx=4, pad=3, padx=5.5, gap=5, group=g, title=title)

    actor_card("host", IX0, 262, [name("Single host"), desc("a Mac for now: Python 3.13,", size=6.2),
                                  desc("DuckDB, Streamlit dashboard", size=6.2)],
               ibadge("server", C["ink2"], C["slate1"], size=14, glyph=9.2), C["slate0"], C["rule"],
               "One host runs the worker and the dashboard; today a Mac, with an always-on host still open")
    actor_card("scheduler", 272, 392, [name("Scheduler"), desc("launchd: cycle at 10:17, 22:47", size=6.2),
                                       desc("capture, sealing, labels, health", size=6.2)],
               ibadge("calendar-clock", C["navy2"], C["navy1"], size=14, glyph=9.2), C["navy0"], C["navy3"],
               "launchd runs wake-inspections cycle twice a day: a weekly capture, sealing inside each scoring "
               "window with retries after exit 75, labels once they mature, then a health check that shows a "
               "notification on any problem; each run adds a line to private/cycle_runs.jsonl")
    actor_card("maintainer", 402, 522, [name("Maintainer"), desc("protocols, evidence,", size=6.2),
                                        desc("labels and backups", size=6.2)],
               ibadge("square-terminal", C["navy2"], C["navy1"], size=14, glyph=9.2), C["navy0"], C["navy3"],
               "Runs research, adjudication, health, backup and restore commands by hand")
    actor_card("governance", 532, IX1, [name("Approver & reviewer"), desc("approval files; independent", size=6.2),
                                       desc("review of evidence", size=6.2)],
               ibadge("stamp", C["vio7"], C["vio1"], size=14, glyph=9.2), C["vio0"], C["vio3"],
               "The release approver signs approval files; the independent reviewer checks evidence and results")

    xs, xm, xg = 332.0, 462.0, 589.0
    d.arrow("a-scheduled", [(xs, yT1 + 0.6), (xs, yCli0 - 1.2)], C["navy2"], sw=0.9, group=g,
            title="From the scheduler to the CLI: the cycle, twice a day")
    d.arrow("a-manual", [(xm, yT1 + 0.6), (xm, yCli0 - 1.2)], C["navy2"], sw=0.9, group=g,
            title="From the maintainer to the CLI: manual commands")
    d.arrow("a-approval", [(xg, yT1 + 0.6), (xg, yCli0 - 1.2)], C["vio6"], sw=0.9, group=g,
            title="From the approver to the CLI: approval files for publish, rollback, model approval and registration")
    k.flow_label("l-scheduled", 1, C["navy2"], xs + 5, yT1 + 2.4, [flowtxt("scheduled runs")], group=g)
    k.flow_label("l-manual", 2, C["navy2"], xm + 5, yT1 + 2.4, [flowtxt("manual commands")], group=g)
    k.flow_label("l-approval", 3, C["vio6"], xg + 5, yT1 + 2.4, [flowtxt("approval files")], group=g)

    # ------------------------------------------------------------------ worker
    g = "worker"
    d.band("worker", BX0, yB0, BX1 - BX0, yB1 - yB0, fill="#FFFFFF", stroke=C["teal6"], sw=1.0, rx=7, group=g,
           title="wake-inspections worker: one Python package and CLI, one writer at a time")
    k.section("sec-worker", IX0, yB0 + 5.5, "wake-inspections worker", C["teal7"], group=g)
    d.card("cli", IX0, yCli0, IX1 - IX0, yCli1 - yCli0,
           [name("wake-inspections › run · cycle · health · verify · publish · rollback · backup · restore · analysis · "
                 "research evaluate/approve-model/register/features/score/label · dashboard", size=5.9,
                 color=C["teal7"])],
           icon=ibadge("terminal", C["teal7"], C["teal1"], size=10, glyph=7),
           layout="left", halign="left", fill=C["teal0"], stroke=C["teal3"], sw=0.6, rx=3.2, pad=1.5, padx=6,
           gap=5, group=g, title="One CLI; every command takes --workspace PATH")
    d.card("lock", IX0, yLk0, IX1 - IX0, yLk1 - yLk0,
           [name("Writer lock  ›  run receipt  ›  recovery", size=6.8, color=C["vio7"]),
            desc("fcntl LOCK_NB on private/locks/writer.lock (busy: exit 75); each run writes a STARTED receipt "
                 "and repairs crashed runs first", size=6.2, color=C["vio7"])],
           icon=ibadge("lock-keyhole", C["vio7"], C["vio1"], size=13, glyph=8.8),
           layout="left", halign="left", fill=C["vio0"], stroke=C["vio3"], sw=0.6, rx=3.5, pad=2, padx=4.5,
           gap=5, group=g, title="Single writer: one lock-holding run at a time")

    k.section("sec-row1", IX0, yR1lab, "Ingestion & history", C["teal7"], group=g)
    k.section("sec-row2", IX0, yR2lab, "Operations & recovery", C["navy2"], group=g)
    k.section("sec-row3", IX0, yR3lab, "Research · private", C["emer7"], group=g)
    d.band("release-zone", cols[4] - 3.5, yR1lab - 2.5, TW + 7, yR3b + 3.5 - (yR1lab - 2.5),
           fill=None, stroke=C["blue3"], sw=0.6, rx=4.5, dash=(2.2, 1.6), group=g,
           title="Release: what leaves the worker")
    d.label("sec-release", ccx[4], yR1lab - 0.2, [caps("Release", C["blue7"], size=5.9)], halign="center", group=g)

    def module(id, col, ya, yb, title_lines, text, icon, tint, stroke, fill="#FFFFFF", sw=0.6, icon_fill=None,
               icon_color=None, title=""):
        ic, i_fill = tint
        x = cols[col]
        d.band(id, x, ya, TW, yb - ya, fill=fill, stroke=stroke, sw=sw, rx=4, group=g, title=title)
        d.card(f"{id}-head", x + 5, ya + 5, TW - 10, 18, [name(t) for t in title_lines],
               icon=ibadge(icon, icon_color or ic, icon_fill or i_fill, size=14, glyph=9.4), layout="left",
               halign="left", fill=None, stroke=None, pad=0, gap=4.5, group=g)
        lines = wrap(text, TW - 10)
        d.label(f"{id}-desc", x + 5, ya + 27.5, [desc(t, size=MDESC) for t in lines], group=g)
        if ya + 27.5 + len(lines) * round(MDESC * 1.22, 2) > yb - 3:
            d.warnings.append(f"{id}: text runs past the card")

    T = (C["teal7"], C["teal1"])
    N = (C["navy2"], C["navy1"])
    E = (C["emer7"], C["emer1"])
    B = (C["blue7"], C["blue1"])
    module("m-acquisition", 0, yR1a, yR1b, ["Source", "Acquisition"],
           "Pages the three layers by OBJECTID range and counts each layer before and after",
           "download", T, C["teal2"], title="Live captures: three paged layer queries and their counts")
    module("m-acceptance", 1, yR1a, yR1b, ["Acceptance", "Checks"],
           "Thirteen ordered checks: payload hash, strict parse, headers, widths, counts, DuckDB load",
           "list-checks", T, C["teal2"], title="Rejected payloads are kept with their reason code")
    module("m-history", 2, yR1a, yR1b, ["History &", "Identity"],
           "One history position per snapshot set; every change to a visit is a new version",
           "history", T, C["teal7"], fill=C["teal0"], sw=1.0, icon_fill=C["teal7"], icon_color="#FFFFFF",
           title="Single source of truth for what was known when: silver.visit_version")
    module("m-warehouse", 3, yR1a, yR1b, ["Warehouse", "& Reports"],
           "Typed parsing, row dispositions, facts at their own grain and five reconciliation reports",
           "table-2", T, C["teal2"])
    module("m-release", 4, yR1a, yR1b, ["Private", "Release"],
           "Hashed manifest, install or quarantine, atomic pointer swap, then ready.json",
           "package", B, C["blue3"], title="Immutable private release under private/releases/<id>/")

    module("m-backup", 0, yR2a, yR2b, ["Backup &", "Restore"],
           "Copies catalog, payloads, releases, research, receipts and Step 5 decisions; restore must pass five checks",
           "archive-restore", N, C["navy3"], title="backup --to DIR and restore --from DIR: every part of the "
           "workspace layout is copied or left out on purpose")
    module("m-verify", 1, yR2a, yR2b, ["Release", "Verification"],
           "verify re-hashes every listed file and repeats the structural checks",
           "badge-check", N, C["navy3"])
    module("m-status", 2, yR2a, yR2b, ["Public", "Status"],
           "status.json: data vintage, last attempt and last good release; stale after 14 days",
           "clock", N, C["navy3"], title="public/status.json, rewritten atomically by every run and publication")
    module("m-health", 3, yR2a, yR2b, ["Health", "& Alerts"],
           "Measures captures, cycle runs, origins, labels and disk space after each cycle; notifies on a problem",
           "activity", N, C["navy3"], title="wake-inspections health: read-only measures and problems; it exits 1 "
           "on a problem, and the cycle then shows a Mac notification")

    module("m-features", 0, yR3a, yR3b, ["Eligibility &", "Features"],
           "As-of query on the pinned ready release: rank each visit's versions, then filter",
           "list-filter", E, C["emer2"])
    module("m-scoring", 1, yR3a, yR3b, ["Sealed", "Scoring"],
           "Both registered models score each origin in its window: one sealed, idempotent batch",
           "stamp", E, C["emer2"])
    module("m-labels", 2, yR3a, yR3b, ["Labels &", "Adjudication"],
           "Ten ordered rules at the evidence cutoff, with reviewed adjudication records as input",
           "clipboard-check", E, C["emer2"])
    module("m-evaluation", 3, yR3a, yR3b, ["Evaluation"],
           "Brier skill against baselines, calibration and a facility-cluster bootstrap over rolling folds",
           "chart-line", E, C["emer2"])

    # public bundle and publication: spans rows 2 and 3 of the release column
    x4 = cols[4]
    d.band("m-public", x4, yR2a, TW, yR3b - yR2a, fill=C["blue0"], stroke=C["blue3"], sw=0.6, rx=4, group=g,
           title="Builds and publishes aggregate public bundles")
    d.card("m-public-head", x4 + 5, yR2a + 5, TW - 10, 18, [name("Public Bundle"), name("& Publication")],
           icon=ibadge("eye-off", C["blue7"], C["blue1"], size=14, glyph=9.4), layout="left", halign="left",
           fill=None, stroke=None, pad=0, gap=4.5, group=g)
    py = yR2a + 27.5
    lines = wrap("Builds aggregate views, then applies four rules:", TW - 10)
    d.label("m-public-desc1", x4 + 5, py, [desc(t, size=MDESC) for t in lines], group=g)
    py += len(lines) * round(MDESC * 1.22, 2) + 3.5
    rules = [("D1", "≥ 10 facilities a cell"), ("D2", "complementary cells"), ("D3", "research deltas held"),
             ("D4", "same in every view")]
    for i, (code, text) in enumerate(rules):
        d.card(f"m-public-rule-{i}", x4 + 5, py, 13, 8.6, [Line(code, Style(5.4, 700, C["blue7"], lh=6.5))],
               fill=C["blue1"], stroke=C["blue2"], sw=0.5, rx=2, pad=0, padx=0, group=g)
        d.label(f"m-public-rule-{i}-t", x4 + 21, py + 0.6, [desc(text, size=MDESC, color=C["ink2"])], group=g)
        py += 11.2
    py += 1.5
    lines = wrap("publish needs an approval file; rollback re-checks the exposure ledger", TW - 10)
    d.label("m-public-desc2", x4 + 5, py, [desc(t, size=MDESC) for t in lines], group=g)
    if py + len(lines) * round(MDESC * 1.22, 2) > yR3b - 3:
        d.warnings.append("m-public: text runs past the card")

    # module flows
    for r, (y, color) in enumerate([(ym[0], C["teal6"]), (ym[2], C["teal6"])]):
        for c in range(4):
            d.arrow(f"a-row{r}-{c}", [(cols[c] + TW + 0.6, y), (cols[c + 1] - 1.2, y)], color, sw=0.85, group=g)
    d.arrow("a-slices", [(ccx[4], yR1b + 0.6), (ccx[4], yR2a - 1.2)], C["blue6"], sw=0.85, group=g,
            title="From the private release to the public bundle: descriptive slices")
    k.flow_label("l-slices", 5, C["blue6"], ccx[4] + 4.5, yR1b + 3.2, [flowtxt("tables")], group=g)

    d.card("persistence", IX0, yP0, IX1 - IX0, yP1 - yP0,
           [name("Workspace I/O  ·  DuckDB catalog transactions, Parquet and CSV files, and temp file, fsync and "
                 "os.replace for every pointer", size=6.7, color=C["blue7"])],
           icon=ibadge("database", C["blue7"], C["blue1"], size=10, glyph=7),
           layout="left", halign="left", fill=C["blue0"], stroke=C["blue2"], sw=0.6, rx=3.2, pad=1.5, padx=6,
           gap=5, group=g)
    d.card("analysis", cols[1], yA0, IX1 - cols[1], yA1 - yA0,
           [name("Historical analysis  ›  annual scores, trend models, stable panel, violation survivorship, "
                 "raw-row check  →  private/analysis/", size=6.4, color=C["emer7"])],
           icon=ibadge("chart-line", C["emer7"], C["emer1"], size=10, glyph=7),
           layout="left", halign="left", fill=C["emer0"], stroke=C["emer3"], sw=0.6, rx=3.2, pad=1.5, padx=6,
           gap=5, group=g, title="analysis --protocol: the Step 6 historical analysis of one private release")
    d.arrow("a-pinned", [(ccx[0], yP0 - 0.6), (ccx[0], yR3b + 1.2)], C["teal6"], sw=0.85, group=g,
            title="From the catalog to Eligibility and Features: the pinned ready release")
    k.flow_label("l-pinned", 6, C["teal6"], ccx[0] + 5, yR3b + 3.3, [flowtxt("pinned ready release")], group=g)

    # ------------------------------------------------------------------ sources and external stores (left)
    g = "sources"
    k.section("sec-sources", LX0, y0, "Sources", C["amb7"], group=g)
    d.band("sources", LX0, yT0, LX1 - LX0, yR1b - yT0, fill=C["amb0"], stroke=C["amb3"], sw=0.7, rx=4.5, group=g,
           title="Wake County open data, published on ArcGIS Hub under CC BY 4.0")
    d.card("sources-head", LX0 + 5, yT0 + 5, LX1 - LX0 - 10, 18, [name("Wake County"), name("Open Data")],
           icon=ibadge("globe", C["amb7"], C["amb1"], size=14, glyph=9.4), layout="left", halign="left",
           fill=None, stroke=None, pad=0, gap=4.5, group=g)
    d.label("sources-desc", LX0 + 5, yT0 + 27, [desc("ArcGIS layers · CC BY 4.0", size=6.0),
                                               desc("paged by OBJECTID range", size=6.0)], group=g)
    fy = yT0 + 46
    for i, (fname, fdesc) in enumerate([("Inspections", "layer 1 · visits, scores"),
                                        ("Violations", "layer 2 · codes, notes"),
                                        ("Inventory", "layer 0 · restaurants"),
                                        ("Layer counts", "returnCountOnly")]):
        d.card(f"feed-{i}", LX0 + 5, fy, LX1 - LX0 - 10, 23, [name(fname, size=6.8), desc(fdesc, size=6.0)],
               fill="#FFFFFF", stroke=C["amb2"], sw=0.5, rx=3, halign="left", pad=3, padx=5, gap=0, group=g)
        fy += 27
    if fy > yR1b - 3:
        d.warnings.append("sources: feeds run past the card")
    d.label("sources-note", LX0 + 5, fy + 1, [desc("counted before and", size=6.0, color=C["amb7"]),
                                             desc("after each weekly pull", size=6.0, color=C["amb7"])], group=g)
    d.arrow("a-capture", [(LX1 + 0.6, ym[0]), (cols[0] - 1.2, ym[0])], C["amb6"], sw=0.9, group=g,
            title="From the Wake County feeds to Source Acquisition: weekly layer pulls and layer counts")
    k.flow_label("l-capture", 4, C["amb6"], (LX1 + BX0) / 2, ym[0] - 12.0, [], align="center", group=g)

    k.section("sec-backup", LX0, yR2lab, "Backup target", C["amb7"], group=g)
    d.card("offhost", LX0, yR2a, LX1 - LX0, yR2b - yR2a,
           [name("Encrypted backup"), desc("separate access boundary;", size=6.0),
            desc("backup_manifest.json", size=6.0)],
           icon=ibadge("hard-drive", C["amb7"], C["amb1"], size=15, glyph=9.6), layout="top", halign="center",
           fill=C["amb0"], stroke=C["amb3"], sw=0.7, rx=4.5, pad=4, gap=4, group=g,
           title="An encrypted backup copy kept in a distinct access boundary")
    d.arrow("a-backup", [(LX1 + 1.2, ym[1]), (cols[0] - 1.2, ym[1])], C["amb6"], sw=0.85, head_start=True,
            group=g, title="Between Backup and Restore and the backup copy: backup and restore")
    k.flow_label("l-backup", 10, C["amb6"], (LX1 + BX0) / 2, ym[1] - 12.0, [], align="center", group=g)

    k.section("sec-protocol", LX0, yR3lab, "Study protocol", C["emer7"], group=g)
    d.card("protocol", LX0, yR3a, LX1 - LX0, yR3b - yR3a,
           [name("Frozen protocol"), desc("TOML plus approval;", size=6.0), desc("two approved models;", size=6.0),
            desc("8 weekly captures first", size=6.0)],
           icon=ibadge("scroll-text", C["emer7"], C["emer1"], size=15, glyph=9.6), layout="top", halign="center",
           fill=C["emer0"], stroke=C["emer3"], sw=0.7, rx=4.5, pad=4, gap=4, group=g,
           title="research register freezes the protocol and its two approved models, only after 8 weekly "
           "captures and with visit history, before the first origin's scoring window opens")
    d.arrow("a-protocol", [(LX1 + 0.6, ym[2]), (cols[0] - 1.2, ym[2])], C["teal6"], sw=0.85, group=g,
            title="From the frozen protocol to Eligibility and Features")

    # ------------------------------------------------------------------ public side (right)
    g = "public"
    k.section("sec-users", RX0, y0, "Public users", C["blue7"], group=g)
    xv = (RX0 + RX1) / 2
    vname = name("Public visitor / analyst", size=7.0)
    vw = 16 + 5 + vname.width() + 4
    d.card("visitor", xv - vw / 2, yT0 + 4, vw, yT1 - yT0 - 8, [vname],
           icon=ibadge("users", C["blue7"], C["blue1"], size=16, glyph=9.6, round_=True), layout="left",
           halign="left", fill=None, stroke=None, pad=1, padx=2, gap=5, group=g,
           title="A public visitor or analyst")
    k.section("sec-presentation", RX0, yB0 + 5.5, "Presentation", C["blue7"], group=g)
    FY0, FY1 = yCli0, yR1b
    d.band("browser-frame-bg", RX0, FY0, RX1 - RX0, FY1 - FY0, fill="#FFFFFF", rx=5, group=g)
    d.band("browser-bar", RX0, FY0, RX1 - RX0, 11.2, fill=C["blue0"], rx=5, group=g)
    d.band("browser-bar-flat", RX0, FY0 + 6.5, RX1 - RX0, 4.7, fill=C["blue0"], rx=0, group=g)
    d.band("browser-bar-rule", RX0, FY0 + 10.9, RX1 - RX0, 0.5, fill=C["blue2"], rx=0, group=g)
    d.band("browser-frame", RX0, FY0, RX1 - RX0, FY1 - FY0, fill=None, stroke=C["blue3"], sw=0.7, rx=5, group=g,
           title="Web browser")
    for i in range(3):
        d.dot(f"browser-dot-{i}", RX0 + 6.5 + i * 4.6, FY0 + 5.6, 1.35, C["blue3"], group=g)
    d.label("browser-label", RX0 + 22, FY0 + 1.9, [desc("Web browser", size=6.0, color=C["ink4"])], group=g)
    by = FY0 + 19.0
    d.band("fresh-banner", RX0 + 9, by, RX1 - RX0 - 18, 10.0, fill=C["emer0"], stroke=C["emer3"], sw=0.5, rx=2.5,
           group=g, title="Freshness banner, driven by public/status.json")
    d.dot("fresh-dot", RX0 + 16.5, by + 5.0, 1.7, C["emer6"], group=g)
    d.label("fresh-text", RX0 + 21.5, by + 1.6,
            [desc("Freshness banner: vintage and last good release", size=5.9, color=C["emer7"], weight=500)],
            group=g)
    hdr = name("Streamlit Dashboard")
    hw = 11 + 3.5 + hdr.width()
    d.card("dashboard", xv - hw / 2 - 2, by + 15.0, hw + 4, 13, [hdr],
           icon=ibadge("layout-dashboard", C["blue7"], C["blue1"], size=11, glyph=7.6),
           layout="left", fill=None, stroke=None, pad=1, padx=2, gap=3.5, group=g,
           title="Streamlit pages over the public bundle")
    chip = (C["blue7"], C["blue0"], C["blue2"])
    h = k.chip_rows("page", [["Overview", "Violation intelligence", "Geography"],
                             ["Predictive research", "Data reliability"]],
                    xv, by + 33.0, chip, group=g)
    d.label("dashboard-note", xv, by + 33.0 + h + 7.0,
            [desc("every view cites one public release", size=6.1, color=C["ink4"]),
             desc("and has a CSV download;", size=6.1, color=C["ink4"]),
             desc("no facility rankings, profiles or predictions", size=6.1, color=C["ink4"])],
            halign="center", group=g)
    d.arrow("a-visitor", [(xv, yT1 + 0.6), (xv, FY0 - 1.2)], C["blue6"], sw=0.8, group=g,
            title="The visitor uses the dashboard in a browser")

    k.section("sec-public-out", RX0, yR2lab, "Public output", C["blue7"], group=g)
    PY0, PY1 = yR2a, yR3b
    d.band("public-out", RX0, PY0, RX1 - RX0, PY1 - PY0, fill="#FFFFFF", stroke=C["blue3"], sw=0.7, rx=5,
           group=g, title="public/: the only data that is served")
    d.card("public-bundle", RX0 + 7, PY0 + 6, RX1 - RX0 - 14, 24,
           [name("Approved bundle"), desc("public/releases/<public_release_id>/", size=6.0)],
           icon=ibadge("folder-open", C["blue7"], C["blue1"], size=14, glyph=9.4), layout="left", halign="left",
           fill=None, stroke=None, pad=0, gap=5, group=g)
    h = k.chip_rows("bundle", [["views/*.parquet", "csv/*.csv"], ["metrics.json", "filters.json", "manifest.json"]],
                    xv, PY0 + 34, chip, group=g)
    sep = PY0 + 34 + h + 7
    d.band("public-sep-1", RX0 + 7, sep, RX1 - RX0 - 14, 0.5, fill=C["rule2"], rx=0, group=g)
    d.card("public-pointer", RX0 + 7, sep + 5, RX1 - RX0 - 14, 24,
           [name("current.json · status.json", size=7.0), desc("swapped atomically; vintage, last", size=6.0),
            desc("attempt and last good release", size=6.0)],
           icon=ibadge("clock", C["blue7"], C["blue1"], size=14, glyph=9.4), layout="left", halign="left",
           fill=None, stroke=None, pad=0, gap=5, group=g)
    sep2 = sep + 36
    d.band("public-sep-2", RX0 + 7, sep2, RX1 - RX0 - 14, 0.5, fill=C["rule2"], rx=0, group=g)
    d.card("public-rule", RX0 + 7, sep2 + 5, RX1 - RX0 - 14, 24,
           [name("Aggregate cells only", size=7.0), desc("≥ 10 facilities per cell; no facility", size=6.0),
            desc("or visit identifiers anywhere", size=6.0)],
           icon=ibadge("shield-check", C["blue7"], C["blue1"], size=14, glyph=9.4), layout="left", halign="left",
           fill=None, stroke=None, pad=0, gap=5, group=g)
    if sep2 + 29 > PY1 - 2:
        d.warnings.append("public-out: content runs past the card")
    d.arrow("a-publish", [(IX1 + 0.6, (PY0 + PY1) / 2), (RX0 - 1.2, (PY0 + PY1) / 2)], C["blue6"], sw=0.9,
            group=g, title="From Public Bundle and Publication to public/: publish")
    k.flow_label("l-publish", 8, C["blue6"], (BX1 + RX0) / 2, (PY0 + PY1) / 2 - 12.0, [], align="center", group=g)
    d.arrow("a-read", [(xv, PY0 - 0.6), (xv, FY1 + 1.2)], C["blue6"], sw=0.9, group=g,
            title="From public/ to the dashboard: read-only mount")
    k.flow_label("l-read", 9, C["blue6"], xv + 5, FY1 + 3.6, [flowtxt("read-only mount")], group=g)

    # ------------------------------------------------------------------ private workspace (bottom left)
    g = "private"
    xa = 290.0
    d.arrow("a-io", [(xa, yP1 + 1.2), (xa, yS0 - 1.2)], C["blue6"], sw=0.9, head_start=True, group=g,
            title="Between the worker and private/: SQL and file read and write")
    k.flow_label("l-io", 7, C["blue6"], xa + 6, yB1 + 7.5, [flowtxt("SQL and file read / write")], group=g)
    SX0, SX1 = LX0, 474.0
    d.band("store", SX0, yS0, SX1 - SX0, yS1 - yS0, fill=C["blue0"], stroke=C["blue3"], sw=0.8, rx=5, group=g,
           title="private/: never served")
    d.card("store-head", SX0 + 9, yS0 + 9, 84, 20, [name("private/", size=8.6)],
           icon=ibadge("folder-lock", C["blue7"], C["blue1"], size=19, glyph=12), layout="left", halign="left",
           fill=None, stroke=None, pad=0, gap=6, group=g)
    d.label("store-sub", SX0 + 9, yS0 + 35,
            [desc("never served; written", size=6.4, color=C["ink3"]),
             desc("by one run at a time", size=6.4, color=C["ink3"])], group=g)
    d.band("store-div", SX0 + 104, yS0 + 10, 0.6, yS1 - yS0 - 20, fill=C["blue2"], rx=0, group=g)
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
        if cx + 6.5 + METRICS.width(path, 6.4, 600) + 3.5 + METRICS.width(what, 6.2, 400) > right:
            d.warnings.append(f"private/: {path} runs past its column")
        d.band(f"store-bullet-{i}", cx, cy + 2.4, 3.2, 3.2, fill=C["blue3"], rx=0.6, group=g)
        d.label(f"store-item-{i}", cx + 6.5, cy, [Line(path, Style(6.4, 600, C["ink"], lh=7.8))], group=g)
        d.label(f"store-what-{i}", cx + 6.5 + METRICS.width(path, 6.4, 600) + 3.5, cy,
                [Line(what, Style(6.2, 400, C["ink3"], lh=7.8))], group=g)

    # ------------------------------------------------------------------ crash-safe release (bottom middle)
    g = "crash"
    CX0, CX1 = 484.0, 712.0
    d.band("crash", CX0, yS0, CX1 - CX0, yS1 - yS0, fill=C["navy0"], stroke=C["navy3"], sw=0.8, rx=5, group=g,
           title="How a release is installed, and what the next run repairs after a crash")
    d.label("crash-title", CX0 + 8, yS0 + 6.5,
            [caps("Crash-safe release · install, point, then ready", C["navy2"], size=5.9)], group=g)
    sw_, sg = 46.0, (CX1 - CX0 - 16 - 4 * 46.0) / 3
    steps = [("Stage", "staging/"), ("Install", "releases/<id>/"), ("Point", "current.json"), ("Ready", "ready.json")]
    repairs = [("discards", "the staging"), ("reuses it, or", "quarantines it"), ("writes the", "missing ready.json"),
               ("nothing to", "repair")]
    sy0, sy1 = yS0 + 20.0, yS0 + 42.0
    for i, ((sname, sfile), (r1, r2)) in enumerate(zip(steps, repairs)):
        sx = CX0 + 8 + i * (sw_ + sg)
        d.card(f"crash-step-{i}", sx, sy0, sw_, sy1 - sy0,
               [name(sname, size=6.8, color=C["navy2"]), desc(sfile, size=5.7, color=C["ink3"])],
               fill="#FFFFFF", stroke=C["navy3"], sw=0.6, rx=3, pad=2, gap=0, group=g)
        d.label(f"crash-repair-{i}", sx + sw_ / 2, sy1 + 14.5,
                [desc(r1, size=5.8, color=C["ink2"]), desc(r2, size=5.8, color=C["ink2"])],
                halign="center", group=g)
        if i < 3:
            d.arrow(f"crash-a-{i}", [(sx + sw_ + 0.6, (sy0 + sy1) / 2), (sx + sw_ + sg - 1.2, (sy0 + sy1) / 2)],
                    C["navy2"], sw=0.8, group=g)
    d.label("crash-caption", CX0 + 8, sy1 + 4.5,
            [desc("If the run stops after this step, the next run:", size=5.9, color=C["ink4"], weight=500)],
            group=g)
    d.label("crash-note", CX0 + 8, yS1 - 13.0,
            [desc("Each repair is recorded in the next run's receipt.", size=5.9, color=C["navy2"])], group=g)

    # ------------------------------------------------------------------ legend (bottom right)
    g = "legend"
    LG0, LG1 = 722.0, RX1
    d.band("legend", LG0, yS0, LG1 - LG0, yS1 - yS0, fill="#FFFFFF", stroke=C["rule"], sw=0.6, rx=5, group=g,
           title="Legend")
    d.label("legend-title", LG0 + 8, yS0 + 6.5, [caps("Legend", C["ink3"], size=5.9)], group=g)
    entries = [("Command or schedule", C["navy2"], False),
               ("Approval file", C["vio6"], False),
               ("Source capture or backup", C["amb6"], False),
               ("Data flow between modules", C["teal6"], False),
               ("Publish and public reads", C["blue6"], False),
               ("Workspace read / write", C["blue6"], True)]
    ly = yS0 + 18.0
    for i, (text, color, both) in enumerate(entries):
        d.arrow(f"lg-{i}", [(LG0 + 8, ly + 3.6), (LG0 + 28, ly + 3.6)], color, sw=0.85, head_start=both, group=g)
        d.label(f"lg-{i}-t", LG0 + 33, ly, [desc(text, size=6.1, color=C["ink2"])], group=g)
        ly += 9.5
    d.badge("lg-badge", LG0 + 18, ly + 3.6, "1", C["ink2"], r=3.9, group=g)
    d.label("lg-badge-t", LG0 + 33, ly, [desc("Numbered key flows", size=6.1, color=C["ink2"])], group=g)

    # ------------------------------------------------------------------ prediction clock (full-width strip)
    g = "clock"
    yC0, yC1 = yS1 + 10.0, yS1 + 10.0 + 66.0
    KX0, KX1 = 10.0, RX1
    d.band("clock", KX0, yC0, KX1 - KX0, yC1 - yC0, fill=C["amb0"], stroke=C["amb3"], sw=0.8, rx=5, group=g,
           title="When features, scores, outcomes and labels are fixed for one prediction origin")
    d.label("clock-title", KX0 + 9, yC0 + 6.5,
            [caps("Prediction clock · one origin, from features to labels (first planned origin 1 March 2027)", C["amb7"],
                  size=5.9)], group=g)
    ry = yC0 + 38.0
    xs0, xo, xh, xc, xe = KX0 + 16.0, KX0 + 250.0, KX0 + 628.0, KX0 + 730.0, KX1 - 14.0
    d.band("clock-features", xs0, ry - 1.0, xo - xs0, 2.0, fill=C["blue3"], rx=1, group=g)
    d.band("clock-horizon", xo, ry - 1.6, xh - xo, 3.2, fill=C["emer6"], rx=1.2, group=g)
    d.band("clock-grace", xh, ry - 1.6, xc - xh, 3.2, fill=C["amb6"], rx=1.2, group=g)
    d.arrow("clock-after", [(xc, ry), (xe, ry)], C["ink4"], sw=0.8, group=g)
    d.band("clock-window", xo - 30.0, ry - 3.4, 27.0, 6.8, fill=C["vio1"], stroke=C["vio6"], sw=0.6, rx=1.6,
           group=g, title="Scoring window: from 24 hours before the origin to 15 minutes before it")
    d.band("clock-tick-end", xh - 0.5, ry - 4.0, 1.0, 8.0, fill=C["emer7"], rx=0.3, group=g)
    for i, x in enumerate([xo, xc]):
        d.dot(f"clock-mark-{i}", x, ry, 2.8, C["navy2"], group=g)
    above = ry - 21.5
    d.label("clock-l-features", xs0, above,
            [desc("features and eligibility use only", size=6.1, color=C["blue7"], weight=500),
             desc("events dated before the origin", size=6.1, color=C["blue7"], weight=500)], group=g)
    d.label("clock-l-window", xo - 2.0, above,
            [desc("both models score and seal", size=6.1, color=C["vio7"], weight=600),
             desc("in [origin − 24 h, origin − 15 min)", size=6.1, color=C["vio7"])], halign="right", group=g)
    d.label("clock-l-horizon", (xo + xh) / 2, ry - 14.0,
            [desc("180-day outcome horizon: does the first routine visit, from the origin date to 179 days later, "
                  "score below 96?",
                  size=6.1, color=C["emer7"], weight=600)], halign="center", group=g)
    d.label("clock-l-grace", (xh + xc) / 2, ry - 14.0,
            [desc("28-day grace for late records", size=6.1, color=C["amb7"], weight=600)], halign="center",
            group=g)
    d.label("clock-l-after", xe, ry - 14.0,
            [desc("labels, then evaluation", size=6.1, color=C["ink2"], weight=600)], halign="right", group=g)
    below = ry + 6.0
    d.label("clock-l-origin", xo, below,
            [desc("origin", size=6.1, color=C["ink"], weight=600),
             desc("1 Mar 2027, 00:00 local", size=6.1, color=C["ink3"])], halign="center", group=g)
    d.label("clock-l-end", xh, below,
            [desc("horizon end", size=6.1, color=C["ink"], weight=600),
             desc("27 Aug 2027", size=6.1, color=C["ink3"])], halign="center", group=g)
    d.label("clock-l-cutoff", xc, below,
            [desc("evidence cutoff", size=6.1, color=C["ink"], weight=600),
             desc("25 Sep 2027, 04:00 UTC", size=6.1, color=C["ink3"])], halign="center", group=g)
    d.label("clock-note", xs0, below + 1.0,
            [desc("Only versions received and evidence recorded", size=6.0, color=C["amb7"]),
             desc("before the cutoff count toward a label.", size=6.0, color=C["amb7"])], group=g)

    # ------------------------------------------------------------------ footer
    d.label("footnote", 10, yC1 + 6.0,
            [desc("Private research data never reaches public/: the dashboard and every download read only approved "
                  "aggregate bundles. Release IDs are the first 32 hex characters of a SHA-256 over canonical JSON.", size=6.3,
                  color=C["ink4"])], group="footer")
    d.H = yC1 + 6.0 + 7.7 + 8.0
    return d
