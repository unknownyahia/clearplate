"""Live capture against a fake transport (no network): counts, retries, failures and the replay manifest."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from conftest import ROOT, cli, receipts
from wake_inspections.live import layer_text

DEMO_DIR = ROOT / "tests" / "fixtures" / "demo"


def fake_feeds(tmp_path: Path, counts: dict, errors: dict | None = None) -> Path:
    folder = tmp_path / "feeds"
    folder.mkdir()
    for source in ("inspections", "violations", "inventory"):
        shutil.copy(DEMO_DIR / f"{source}.csv", folder / f"{source}.csv")
    (folder / "counts.json").write_text(json.dumps(counts))
    if errors:
        (folder / "errors.json").write_text(json.dumps(errors))
    return folder


def test_live_capture_is_corroborated_and_replayable(tmp_path: Path):
    feeds = fake_feeds(tmp_path, {"inspections": [30, 30], "violations": [20, 20], "inventory": [30, 30]})
    workspace = tmp_path / "ws"
    result = cli(
        "run", "--profile", "live", "--workspace", workspace, clock="2026-12-23T08:17:00Z", WAKE_FAKE_LIVE=str(feeds)
    )
    assert result.returncode == 0, result.stderr
    run = receipts(workspace)[-1]
    assert run["status"] == "COMPLETED" and run["input_manifest_sha256"] is None
    assert not (workspace / "public" / "current.json").exists()  # live never publishes
    manifest_path = workspace / "private" / "receipts" / run["run_id"] / "input_manifest.json"
    manifest = json.loads(manifest_path.read_text())
    assert manifest["data_class"] == "observed"
    assert all(m["corroboration"]["method"] == "arcgis_layer_count" for m in manifest["snapshot_sets"][0]["members"])
    replay = cli("run", "--profile", "replay", "--input-manifest", manifest_path, "--workspace", tmp_path / "replay")
    assert replay.returncode == 0, replay.stderr
    assert receipts(tmp_path / "replay")[-1]["content_set_digest"] == run["content_set_digest"]


def test_count_moving_during_the_pull_is_retried_then_rejected(tmp_path: Path):
    feeds = fake_feeds(tmp_path, {"inspections": [30, 31, 31, 32], "violations": [20, 20], "inventory": [30, 30]})
    workspace = tmp_path / "ws"
    result = cli(
        "run", "--profile", "live", "--workspace", workspace, clock="2026-12-23T08:17:00Z", WAKE_FAKE_LIVE=str(feeds)
    )
    assert result.returncode == 3
    run = receipts(workspace)[-1]
    assert run["status"] == "REJECTED" and run["reason_code"] == "COMPLETENESS_SOURCE_CHANGED_DURING_PULL"
    assert (workspace / "private" / "receipts" / run["run_id"] / "rejected" / "inspections.csv").is_file()


def test_unreachable_feed_rejects_the_run(tmp_path: Path):
    feeds = fake_feeds(
        tmp_path,
        {"inspections": [30, 30], "violations": [20, 20], "inventory": [30, 30]},
        {"violations": "SOURCE_UNREACHABLE"},
    )
    workspace = tmp_path / "ws"
    result = cli(
        "run", "--profile", "live", "--workspace", workspace, clock="2026-12-23T08:17:00Z", WAKE_FAKE_LIVE=str(feeds)
    )
    assert result.returncode == 3
    assert receipts(workspace)[-1]["reason_code"] == "SOURCE_UNREACHABLE"


def test_layer_values_render_like_the_csv_export():
    assert layer_text(1588636800000, "esriFieldTypeDate") == "2020/05/05 00:00:00+00"
    assert layer_text(97.0, "esriFieldTypeDouble") == "97"
    assert layer_text(97.5, "esriFieldTypeDouble") == "97.5"
    assert layer_text(None, "esriFieldTypeString") == ""
    assert layer_text("04092018287", "esriFieldTypeString") == "04092018287"


class _Response:
    def __init__(self, body: bytes) -> None:
        self.body = body

    def read(self, *args) -> bytes:
        body, self.body = self.body, b""
        return body

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        return None


def test_transport_retries_dropped_connections(monkeypatch):
    import http.client
    import urllib.error
    import urllib.request

    from wake_inspections.live import TransportError, UrllibTransport

    outcomes = [
        ConnectionResetError(104, "Connection reset by peer"),
        http.client.IncompleteRead(b"{"),
        _Response(b'{"count": 7}'),
    ]
    calls, sleeps = [], []

    def fake_urlopen(request, timeout):
        calls.append(request.full_url)
        outcome = outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    transport = UrllibTransport(5, attempts=4, backoff=2, sleep=sleeps.append)
    assert transport.count("https://example.test/layer/1") == 7
    assert len(calls) == 3 and sleeps == [2.0, 4.0]

    def always_reset(request, timeout):
        raise ConnectionResetError(104, "Connection reset by peer")

    monkeypatch.setattr(urllib.request, "urlopen", always_reset)
    try:
        UrllibTransport(5, attempts=3, backoff=0, sleep=sleeps.append).get_json("https://example.test/x")
        raise AssertionError("expected SOURCE_UNREACHABLE")
    except TransportError as error:
        assert error.reason_code == "SOURCE_UNREACHABLE" and "after 3 attempts" in str(error)

    def not_found(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 404, "Not Found", {}, None)

    monkeypatch.setattr(urllib.request, "urlopen", not_found)
    try:
        UrllibTransport(5, attempts=3, backoff=0, sleep=sleeps.append).get_json("https://example.test/x")
        raise AssertionError("expected SOURCE_HTTP_ERROR")
    except TransportError as error:
        assert error.reason_code == "SOURCE_HTTP_ERROR"


def test_layer_query_writes_ranges_in_order(monkeypatch, tmp_path):
    """Ranges come from one returnIdsOnly list; rows are written in OBJECTID order whatever finishes first."""
    import time
    import urllib.parse

    from wake_inspections.live import UrllibTransport

    ids = [1, 2, 3, 5, 8, 13, 21]
    rows = {i: {"OBJECTID": i, "HSISID": f"0409201{i:04d}", "SCORE": 90.0 + i % 3, "DATE_": 1588636800000} for i in ids}
    meta = {
        "maxRecordCount": 3,
        "fields": [
            {"name": "OBJECTID", "type": "esriFieldTypeOID"},
            {"name": "HSISID", "type": "esriFieldTypeString"},
            {"name": "SCORE", "type": "esriFieldTypeDouble"},
            {"name": "DATE_", "type": "esriFieldTypeDate"},
            {"name": "Shape", "type": "esriFieldTypeGeometry"},
        ],
    }

    def fake_get_json(self, url):
        if url.endswith("?f=json"):
            return meta
        query = dict(urllib.parse.parse_qsl(url.split("?", 1)[1]))
        if query.get("returnIdsOnly") == "true":
            return {"objectIdFieldName": "OBJECTID", "objectIds": list(reversed(ids))}
        low, high = (int(part.split()[-1]) for part in query["where"].split(" AND "))
        time.sleep(0.05 if low == 1 else 0)  # the first range finishes last
        return {"features": [{"attributes": rows[i]} for i in ids if low <= i <= high]}

    monkeypatch.setattr(UrllibTransport, "get_json", fake_get_json)
    target = tmp_path / "layer.csv"
    UrllibTransport(5).query_csv("https://example.test/layer/1", target, 10**6, page_size=2000, workers=3)
    lines = target.read_text().splitlines()
    assert lines[0] == "OBJECTID,HSISID,SCORE,DATE_"
    assert [int(line.split(",")[0]) for line in lines[1:]] == ids
    assert lines[1] == "1,04092010001,91,2020/05/05 00:00:00+00"


def test_dates_render_in_the_layers_declared_time_reference():
    from datetime import UTC

    from wake_inspections.live import date_zone

    est = date_zone(
        {
            "dateFieldsTimeReference": {
                "timeZone": "Eastern Standard Time",
                "timeZoneIANA": "Etc/GMT+5",
                "respectsDaylightSaving": False,
            }
        }
    )
    july_midnight = 1501477200000  # 2017-07-31T05:00:00Z, as the county's layers store 31 July 2017
    assert layer_text(july_midnight, "esriFieldTypeDate", est) == "2017/07/31 00:00:00+00"
    assert layer_text(july_midnight, "esriFieldTypeDate") == "2017/07/31 05:00:00+00"
    standard_only = date_zone(
        {"dateFieldsTimeReference": {"timeZoneIANA": "America/New_York", "respectsDaylightSaving": False}}
    )
    assert layer_text(july_midnight, "esriFieldTypeDate", standard_only) == "2017/07/31 00:00:00+00"
    with_dst = date_zone(
        {"dateFieldsTimeReference": {"timeZoneIANA": "America/New_York", "respectsDaylightSaving": True}}
    )
    assert layer_text(july_midnight, "esriFieldTypeDate", with_dst) == "2017/07/31 01:00:00+00"
    assert date_zone({}) is UTC
