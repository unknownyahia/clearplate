"""The 13 acceptance checks, row parsing and dispositions (CONTRACTS section 5)."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from wake_inspections.manifest import Member
from wake_inspections.sources import (
    check_member,
    civil_date,
    dispositions,
    parse_rows,
    parse_score,
)
from wake_inspections.util import sha256_bytes

HEADER = b"OBJECTID,HSISID,DATE_,TYPE,SCORE\n"
GOOD = HEADER + b"1,000001,2024/02/01 00:00:00+00,1 - INSPECTION,94\n2,000002,2024-02-01,1 - INSPECTION,\n"


def member(
    payload: bytes,
    source: str = "inspections",
    method: str = "declared_count",
    before=2,
    after=2,
    digest: str | None = None,
) -> Member:
    return Member(
        source=source,
        snapshot_id="00000000-0000-0000-0000-000000000001",
        path=Path("x.csv"),
        file="x.csv",
        payload_sha256=digest or sha256_bytes(payload),
        bytes=len(payload),
        received_at_utc="2024-02-05T12:00:00Z",
        method=method,
        count_before=None if method == "none" else before,
        count_after=None if method == "none" else after,
        pull_id="test",
    )


def outcome(payload: bytes | None, tmp_path: Path, **kwargs):
    item = member(payload or b"", **kwargs)
    return check_member(payload, item, len(payload or b""), tmp_path)


def test_accepts_a_clean_payload(tmp_path):
    result = outcome(GOOD, tmp_path)
    assert result.reason_code is None
    assert (result.parsed_rows, result.loaded_rows, result.completeness_level) == (2, 2, "CORROBORATED")


@pytest.mark.parametrize(
    ("payload", "kwargs", "reason"),
    [
        (None, {}, "MANIFEST_PAYLOAD_MISSING"),
        (GOOD, {"digest": "0" * 64}, "MANIFEST_HASH_MISMATCH"),
        (HEADER + b"1,000001,2024-02-01,1 - INSPECTION,9\xff\n", {"before": 1, "after": 1}, "CSV_ENCODING"),
        (GOOD.rstrip(b"\n"), {}, "CSV_MISSING_TERMINATOR"),
        (HEADER + b'1,000001,2024-02-01,"1 - INSPECTION,94\n', {"before": 1, "after": 1}, "CSV_PARSE"),
        (
            b"OBJECTID,Object_ID,HSISID,DATE_,TYPE,SCORE\n1,1,000001,2024-02-01,x,9\n",
            {"before": 1, "after": 1},
            "CSV_HEADER_DUPLICATE",
        ),
        (
            b"OBJECTID,HSISID,DATE_,SCORE\n1,000001,2024-02-01,9\n",
            {"before": 1, "after": 1},
            "CSV_HEADER_MISSING_REQUIRED",
        ),
        (HEADER + b"1,000001,2024-02-01,1 - INSPECTION\n", {"before": 1, "after": 1}, "CSV_ROW_WIDTH"),
        (HEADER, {"before": 0, "after": 0}, "CSV_EMPTY"),
        (GOOD, {"before": 2, "after": 3}, "COMPLETENESS_SOURCE_CHANGED_DURING_PULL"),
        (GOOD, {"before": 3, "after": 3}, "COMPLETENESS_COUNT_MISMATCH"),
    ],
)
def test_first_failing_check_sets_the_reason(tmp_path, payload, kwargs, reason):
    assert outcome(payload, tmp_path, **kwargs).reason_code == reason


def test_structural_only_without_a_count_method(tmp_path):
    result = outcome(GOOD, tmp_path, method="none")
    assert result.reason_code is None and result.completeness_level == "STRUCTURAL_ONLY"


def test_bom_and_quoted_multiline_fields_are_accepted(tmp_path):
    payload = (
        b"\xef\xbb\xbfOBJECTID,HSISID,INSPECTDATE,VIOLATIONCODE,COMMENTS\n"
        b'1,000001,2024/02/01 00:00:00+00,X-1,"line one\nline ""two"""\n'
    )
    result = outcome(payload, tmp_path, source="violations", before=1, after=1)
    assert result.reason_code is None and result.parsed_rows == 1 == result.loaded_rows


def test_violation_rows_keep_form_item_outcome_and_points(tmp_path):
    header = b"OBJECTID,HSISID,INSPECTDATE,VIOLATIONCODE,QUESTIONNO,SHORTDESC,VIOLATIONTYPE,POINTVALUE\n"
    payload = header + b"1,000001,2024-02-01,3-501.16,22,Proper  cold holding temperatures,cdi,1.5\n"
    payload += b"2,000002,2024-02-01,,\xc2\xb2,,,ten\n"
    rows = parse_rows("violations", outcome(payload, tmp_path, source="violations"))
    first, second = rows
    assert (first["form_item"], first["item_text"], first["outcome_code"], first["points"]) == (
        22,
        "Proper cold holding temperatures",
        "CDI",
        "1.5",
    )
    assert (second["form_item"], second["item_text"], second["outcome_code"], second["points"]) == (
        None,
        None,
        None,
        None,
    )
    assert second["code_status"] == "MISSING_CODE" and first["reason"] is None


def test_civil_dates_and_scores():
    assert civil_date("2024/02/01 00:00:00+00") == "2024-02-01"
    assert civil_date("2024-02-30") is None
    assert civil_date("2024/02/01 05:00:00+00") is None
    assert parse_score("") == (None, "BLANK")
    assert parse_score("97.5") == (Decimal("97.5"), "SCORED")
    assert parse_score("100.001")[1] == "INVALID"
    assert parse_score("101")[1] == "INVALID"


def test_dispositions_duplicates_conflicts_and_quarantine(tmp_path):
    payload = HEADER + (
        b"1,000001,2024-02-01,1 - INSPECTION,94\n"
        b"1,000001,2024-02-01,1 - INSPECTION,94\n"  # identical: duplicate
        b"2,000002,2024-02-01,1 - INSPECTION,94\n"
        b"2,000002,2024-02-01,1 - INSPECTION,95\n"  # same key, different row: conflict
        b"3,000003,2024-13-01,1 - INSPECTION,94\n"  # invalid date
        b"4,,2024-02-01,1 - INSPECTION,94\n"  # missing facility
        b"5,000005,2024-02-01,2 - RE-INSPECTION,abc\n"
    )  # invalid score
    result = outcome(payload, tmp_path, before=7, after=7)
    rows = parse_rows("inspections", result)
    found = dispositions("inspections", rows)
    assert found.counts == {
        "parsed_rows": 7,
        "accepted_rows": 1,
        "duplicate_rows": 1,
        "quarantined_rows": 5,
        "out_of_scope_rows": 0,
    }
    reasons = {r["ordinal"]: (r["disposition"], r["reason_code"]) for r in found.records}
    assert reasons[2] == ("DUPLICATE", None)
    assert reasons[3] == reasons[4] == ("QUARANTINED", "CONFLICTING_KEY")
    assert reasons[5] == ("QUARANTINED", "INVALID_EVENT_DATE")
    assert reasons[6] == ("QUARANTINED", "MISSING_FACILITY_ID")
    assert reasons[7] == ("QUARANTINED", "INVALID_SCORE")
    assert rows[6]["visit_type"] == "FOLLOW_UP"
    assert (
        sum(found.counts[k] for k in ("accepted_rows", "duplicate_rows", "quarantined_rows", "out_of_scope_rows"))
        == found.counts["parsed_rows"]
    )


def test_leading_zeros_are_kept(tmp_path):
    rows = parse_rows("inspections", outcome(GOOD, tmp_path))
    assert [r["facility_id"] for r in rows] == ["000001", "000002"]
