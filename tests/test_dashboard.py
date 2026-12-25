"""The dashboard reads one verified public bundle and shows explicit states."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from wake_inspections.dashboard.data import (
    Bundle,
    BundleError,
    distribution,
    load_bundle,
    monthly_series,
    reliability,
    status_message,
    violation_items,
)
from wake_inspections.public import FORMS

APP = Path(__file__).resolve().parents[1] / "src" / "wake_inspections" / "dashboard" / "app.py"


def test_bundle_values_and_states(demo_workspace: Path):
    bundle = load_bundle(demo_workspace / "public")
    series = monthly_series(bundle, "ALL")
    assert series == [
        {
            "month": "2024-02",
            "mean_score": 96.0,
            "mean_score_status": "partial",
            "recorded_visits": 30.0,
            "recorded_visits_status": "partial",
            "scored_visits": 20.0,
            "scored_visits_status": "partial",
        }
    ]
    assert monthly_series(bundle, "FOLLOW_UP")[0]["recorded_visits_status"] == "no_records"
    assert {row["source"] for row in reliability(bundle)} == {"inspections", "violations", "inventory"}
    assert distribution(bundle)
    level, _ = status_message(bundle.status)
    assert level in ("success", "warning")


def test_missing_or_tampered_bundles_are_refused(demo_copy: Path, tmp_path: Path):
    with pytest.raises(BundleError):
        load_bundle(tmp_path / "nothing")
    pointer = json.loads((demo_copy / "public" / "current.json").read_text())
    view = (demo_copy / "public" / pointer["manifest"]).parent / "csv" / "inspection_monthly.csv"
    view.write_text(view.read_text().replace("96.0000", "99.0000"))
    with pytest.raises(BundleError, match="verification"):
        load_bundle(demo_copy / "public")


PAGES = {
    "overview": "Overview",
    "violations": "Violation intelligence",
    "geography": "Geography",
    "research": "Predictive research",
    "reliability": "Data reliability",
}


def render(public: Path, page: str):
    testing = pytest.importorskip("streamlit.testing.v1")
    os.environ["CLEARPLATE_PUBLIC_DIR"] = str(public)
    try:
        app = testing.AppTest.from_file(str(APP), default_timeout=60)
        app.run()
        if page != "overview":
            app.sidebar.radio[0].set_value(page).run()
        return app
    finally:
        os.environ.pop("CLEARPLATE_PUBLIC_DIR", None)


@pytest.mark.parametrize("page", list(PAGES))
def test_every_page_renders_without_errors(demo_workspace: Path, page: str):
    app = render(demo_workspace / "public", page)
    assert not app.exception, [e.value for e in app.exception]
    assert app.query_params["page"] == [page] or app.query_params["page"] == page
    html = " ".join(element.proto.body for element in app.get("html"))
    assert f">{PAGES[page]}<" in html
    assert "Synthetic demo data" in html  # the demo bundle is synthetic and says so on every page


def test_reviewed_views_follow_the_disclosure_review(demo_workspace: Path):
    """Catalog v2 was approved on condition that violations per visit always names who it counts."""
    pages = {page: render(demo_workspace / "public", page) for page in ("violations", "geography")}
    for app in pages.values():
        assert not app.exception
        assert "Proposed view" not in " ".join(element.proto.body for element in app.get("html"))
    violations = " ".join(element.proto.body for element in pages["violations"].get("html"))
    assert violations.count("Violations per visit") == violations.count("still on the county") == 2


def test_pages_explain_a_missing_bundle(tmp_path: Path):
    app = render(tmp_path / "nothing", "violations")
    assert not app.exception
    assert "No verified public release" in " ".join(element.proto.body for element in app.get("html"))


def test_items_keep_their_form_and_section():
    rows = [
        {"slice_id": "item.year.form54.28", "period_start": "2021-01-01", "value": "40", "value_status": "released"},
        {"slice_id": "item.year.form56.28", "period_start": "2021-01-01", "value": "55", "value_status": "released"},
        {"slice_id": "item.year.form56.02", "period_start": "2021-01-01", "value": "", "value_status": "suppressed"},
    ]
    slices = {
        "item.year.form54.28": "28 Pasteurized eggs used where required",
        "item.year.form56.28": "28 Toxic substances properly identified; stored; and used",
        "item.year.form56.02": "02 Certified Food Protection Manager",
    }
    bundle = Bundle(
        Path("."),
        {},
        {},
        None,
        {"violation_items_annual": {"slices": slices}},
        {"forms": FORMS},
        {"violation_items_annual": rows},
    )
    first, second, third = violation_items(bundle, "2021")
    assert (first["form"], first["item"], first["section"], first["rows"]) == ("form56", 28, "risk_factor", 55)
    assert first["description"] == "Toxic substances properly identified, stored, and used"
    assert (second["form"], second["section"]) == ("form54", "good_retail")
    assert third["status"] == "suppressed" and third["added"] and third["section"] == "risk_factor"
    assert violation_items(bundle, "2022") == []


def test_a_development_result_is_not_shown_as_the_studys_answer(demo_workspace: Path, monkeypatch):
    """The development evaluation chose the models on past data; only a prospective result answers the study
    (docs/problems/P-021-the-dashboard-showed-a-development-result-as-the-studys-result.md)."""
    from wake_inspections.dashboard import data

    def cell(value: str, low: str = "", high: str = "") -> dict:
        return {"value": value, "status": "released", "low": low, "high": high}

    summary = {
        "brier_skill": cell("0.024177", "0.020133", "0.028094"),
        "brier_candidate": cell("0.143"),
        "brier_baseline": cell("0.147"),
        "prospective_status": cell("retrospective_development"),
    }
    monkeypatch.setattr(data, "studies", lambda bundle: {"wake-next-routine-dev": {"summary": summary, "origins": {}}})
    app = render(demo_workspace / "public", "research")
    assert not app.exception, [e.value for e in app.exception]
    html = " ".join(element.proto.body for element in app.get("html"))
    assert "Development result" in html and "not the study" in html and "on past data" in html
    assert "No prospective result yet" in html and "Results available" not in html


def test_charts_order_their_axis_by_value(demo_workspace: Path):
    """A chart that gets new rows keeps the ones it already had first, so an axis left in data order read 2022 to 2026
    before 2013 once the monthly chart was widened to all years. Every bar chart, and every label on one, orders its
    axis by value (docs/problems/P-022-widening-the-period-put-the-years-out-of-order.md)."""
    sorts = []
    for page in ("overview", "violations"):
        app = render(demo_workspace / "public", page)
        assert not app.exception, [e.value for e in app.exception]
        for chart in app.get("vega_lite_chart"):
            spec = json.loads(chart.proto.spec)
            parts = spec.get("layer", [spec])
            sorts += [(len(parts) > 1, part["encoding"]["x"].get("sort")) for part in parts]
    assert any(labelled for labelled, _ in sorts), "no chart with value labels was drawn, so the labels go unchecked"
    assert {sort for _, sort in sorts} == {"ascending"}, sorts


def test_real_data_credits_the_county_on_every_page(demo_workspace: Path, monkeypatch):
    """Wake County publishes its data under CC BY 4.0, which asks for credit, a link to the licence and a note of any
    changes wherever the data is shown. Every page with real data names Wake County Open Data and links the licence,
    in the sidebar and under the page; synthetic demo data claims neither
    (docs/problems/P-023-the-dashboard-did-not-credit-the-county.md)."""
    from wake_inspections.dashboard import data, ui

    demo = render(demo_workspace / "public", "overview")
    assert not demo.exception, [e.value for e in demo.exception]
    assert "Wake County Open Data" not in " ".join(element.proto.body for element in demo.get("html"))
    monkeypatch.setattr(data, "data_class", lambda bundle: "observed")
    for page in PAGES:
        app = render(demo_workspace / "public", page)
        assert not app.exception, [e.value for e in app.exception]
        sidebar = " ".join(element.proto.body for element in app.sidebar.get("html"))
        main = " ".join(element.proto.body for element in app.main.get("html"))
        for part, html in (("sidebar", sidebar), ("page", main)):
            assert f'href="{ui.SOURCE_URL}"' in html and f'href="{ui.LICENCE_URL}"' in html, f"{page}: {part}"
        assert "aggregates computed from it" in main and "not affiliated with or endorsed by Wake County" in main
