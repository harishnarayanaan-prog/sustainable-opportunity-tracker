"""Tests for normalization and safe CSV/JSON/ICS import/export."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from hypothesis import given
from hypothesis import strategies as st

from opptracker.io_formats import (
    PayloadTooLargeError,
    export_csv,
    export_ics,
    export_json,
    import_opportunities,
    parse_ics_events,
    sanitize_csv_cell,
)
from opptracker.models import FixedClock, OpportunityCreate
from opptracker.normalize import (
    canonicalize_url,
    normalize_currency,
    normalize_tags,
    parse_deadline,
    to_usd_equivalent,
)
from opptracker.storage import TrackerStorage


@pytest.mark.parametrize(
    ("raw", "expect_rolling", "expect_year"),
    [
        ("2026-09-15", False, 2026),
        ("2026-09-15T18:30:00Z", False, 2026),
        ("2026-09-15T18:30:00+02:00", False, 2026),
        ("15/09/2026", False, 2026),
        ("Sep 15, 2026", False, 2026),
        ("rolling", True, None),
        ("Ongoing", True, None),
    ],
    ids=["iso_date", "iso_utc", "iso_offset", "dmy_slash", "month_name", "rolling", "ongoing"],
)
def test_parse_deadline_formats(raw: str, expect_rolling: bool, expect_year: int | None) -> None:
    dt, is_roll = parse_deadline(raw)
    assert is_roll is expect_rolling
    if expect_year is not None:
        assert dt is not None
        assert dt.tzinfo == timezone.utc
        assert dt.year == expect_year
    else:
        assert dt is None


def test_parse_deadline_invalid_raises() -> None:
    with pytest.raises(ValueError):
        parse_deadline("not-a-date-xyz")


@pytest.mark.parametrize(
    ("raw_url", "expected"),
    [
        ("HTTPS://Example.COM/Grant/?utm_source=x&id=1", "https://example.com/Grant?id=1"),
        ("http://example.com/path/", "http://example.com/path"),
        ("", ""),
    ],
    ids=["strip_utm_lowercase_host", "strip_trailing_slash", "empty"],
)
def test_canonicalize_url(raw_url: str, expected: str) -> None:
    assert canonicalize_url(raw_url) == expected


def test_currency_and_tags_normalization() -> None:
    assert normalize_currency(" eur ") == "EUR"
    assert to_usd_equivalent(1000.0, "EUR") == 1080.0
    assert normalize_tags("Clean Energy, clean-energy; Climate!") == ["clean-energy", "climate"]


@given(st.text(min_size=0, max_size=40))
def test_normalize_tags_never_crashes(raw: str) -> None:
    out = normalize_tags(raw)
    assert isinstance(out, list)


def test_csv_import_validation_quarantine_dedup_and_formula_export(tmp_path) -> None:
    storage = TrackerStorage(tmp_path / "test.db")
    csv_bytes = (
        "title,organisation,type,topic_tags,region,eligibility_tags,award_value,currency,deadline,url\n"
        '"=cmd|\'/C calc\'!A0",Green Org,grant,"climate,water",global,undergraduate,5000,USD,2026-10-01,https://example.invalid/a\n'
        "Bad Row Missing Type,Org2,not_a_type,climate,global,all,1000,USD,2026-10-01,https://example.invalid/b\n"
        "Bad Date Row,Org3,fellowship,climate,global,all,1000,USD,invalid-date,https://example.invalid/c\n"
    ).encode("utf-8")

    rep1 = import_opportunities(storage, csv_bytes, "csv")
    assert rep1.imported == 1
    assert rep1.quarantined == 2
    assert rep1.duplicates_skipped == 0

    # Idempotent re-import
    rep2 = import_opportunities(storage, csv_bytes, "csv")
    assert rep2.imported == 0
    assert rep2.duplicates_skipped == 1
    assert rep2.quarantined == 2

    exported = export_csv(storage.list_opportunities())
    assert "'=cmd|" in exported
    assert sanitize_csv_cell("+1+1") == "'+1+1"


def test_json_and_ics_import_export_and_limits(tmp_path) -> None:
    clock = FixedClock(datetime(2026, 6, 1, tzinfo=timezone.utc))
    storage = TrackerStorage(tmp_path / "ics.db", clock=clock)

    json_bytes = (
        b'[{"title": "Clean Grid Grant", "organisation": "Grid Org", "type": "grant", '
        b'"deadline": "2026-08-01", "url": "https://example.invalid/grid"}]'
    )
    rep_j = import_opportunities(storage, json_bytes, "json")
    assert rep_j.imported == 1

    ics_text = export_ics(storage.list_opportunities(), now=clock.now())
    events = parse_ics_events(ics_text)
    assert len(events) == 1
    assert events[0]["SUMMARY"] == "Clean Grid Grant"

    # Re-import ICS into fresh DB
    storage2 = TrackerStorage(tmp_path / "ics2.db", clock=clock)
    rep_i = import_opportunities(storage2, ics_text.encode("utf-8"), "ics")
    assert rep_i.imported == 1
    assert "Clean Grid Grant" in export_json(storage2.list_opportunities())

    with pytest.raises(PayloadTooLargeError):
        import_opportunities(storage, b"x" * 200, "csv", max_bytes=100)

    with pytest.raises(ValueError):
        import_opportunities(storage, b"\xff\xfe\x00", "csv")

    # Direct create checks
    opp = storage.create_opportunity(
        OpportunityCreate(title="Extra", organisation="OrgX", type="event", is_rolling=True)
    )
    assert opp.is_rolling is True
