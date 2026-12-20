"""Safe CSV, JSON, and ICS import/export with validation, quarantine, and formula neutralization."""

from __future__ import annotations

import csv
import io
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from opptracker.models import (
    ImportErrorRow,
    ImportReport,
    Opportunity,
    OpportunityCreate,
)
from opptracker.normalize import normalize_tags
from opptracker.storage import DuplicateOpportunityError, TrackerStorage

MAX_IMPORT_BYTES = 2 * 1024 * 1024  # 2 MiB default ceiling
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


class PayloadTooLargeError(Exception):
    """Raised when an import payload exceeds max_bytes."""


def sanitize_csv_cell(value: str) -> str:
    """Neutralize spreadsheet formula injection by prefixing risky leading characters."""
    if value and value[0] in _FORMULA_PREFIXES:
        return "'" + value
    return value


def _decode_utf8(raw_bytes: bytes) -> str:
    if raw_bytes.startswith(b"\xef\xbb\xbf"):
        raw_bytes = raw_bytes[3:]
    try:
        return raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"Invalid UTF-8 encoding: {exc}") from exc


def _coerce_row_to_create(row: dict[str, Any], default_source: str) -> OpportunityCreate:
    norm_keys = {str(k).strip().lower(): v for k, v in row.items() if k is not None}
    deadline_raw = norm_keys.get("deadline")
    is_rolling = bool(norm_keys.get("is_rolling", False))
    if isinstance(deadline_raw, str) and deadline_raw.strip().lower() in {
        "rolling",
        "ongoing",
        "continuous",
        "open",
    }:
        is_rolling = True
        deadline_val: str | None = None
    else:
        deadline_val = str(deadline_raw).strip() if deadline_raw not in (None, "") else None

    award_raw = norm_keys.get("award_value", 0.0)
    effort_raw = norm_keys.get("effort_hours_estimate", 10.0)
    return OpportunityCreate(
        title=str(norm_keys.get("title", "")),
        organisation=str(norm_keys.get("organisation", norm_keys.get("organization", ""))),
        type=str(norm_keys.get("type", "")).strip().lower(),  # type: ignore[arg-type]
        description=str(norm_keys.get("description", "")),
        topic_tags=normalize_tags(norm_keys.get("topic_tags", [])),
        region=str(norm_keys.get("region", "global") or "global"),
        eligibility_tags=normalize_tags(norm_keys.get("eligibility_tags", [])),
        award_value=float(award_raw) if award_raw not in (None, "") else 0.0,
        currency=str(norm_keys.get("currency", "USD") or "USD"),
        effort_hours_estimate=float(effort_raw) if effort_raw not in (None, "") else 10.0,
        deadline=deadline_val,
        is_rolling=is_rolling,
        posted_date=norm_keys.get("posted_date"),
        url=str(norm_keys.get("url", "")),
        source=str(norm_keys.get("source", default_source) or default_source),
        is_sample=bool(norm_keys.get("is_sample", False)),
    )


def _unfold_ics_lines(text: str) -> list[str]:
    raw_lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    unfolded: list[str] = []
    for line in raw_lines:
        if line.startswith((" ", "\t")) and unfolded:
            unfolded[-1] += line[1:]
        else:
            unfolded.append(line)
    return unfolded


def parse_ics_events(text: str) -> list[dict[str, str]]:
    """Parse VEVENT blocks from an ICS calendar string without executing code."""
    events: list[dict[str, str]] = []
    current: dict[str, str] | None = None
    for line in _unfold_ics_lines(text):
        stripped = line.strip()
        if stripped == "BEGIN:VEVENT":
            current = {}
        elif stripped == "END:VEVENT":
            if current is not None:
                events.append(current)
                current = None
        elif current is not None and ":" in line:
            prop, val = line.split(":", 1)
            prop_name = prop.split(";", 1)[0].strip().upper()
            val_clean = val.replace("\\n", "\n").replace("\\,", ",").strip()
            current[prop_name] = val_clean
    return events


def import_opportunities(
    storage: TrackerStorage,
    raw_bytes: bytes,
    fmt: str,
    *,
    max_bytes: int = MAX_IMPORT_BYTES,
) -> ImportReport:
    """Import CSV, JSON, or ICS bytes with validation, quarantine, and idempotent dedup."""
    if len(raw_bytes) > max_bytes:
        raise PayloadTooLargeError(f"Import payload {len(raw_bytes)} bytes exceeds {max_bytes} bytes")

    fmt_norm = fmt.strip().lower()
    if fmt_norm not in {"csv", "json", "ics"}:
        raise ValueError(f"Unsupported import format: {fmt!r}")

    text = _decode_utf8(raw_bytes)
    imported = 0
    duplicates = 0
    errors: list[ImportErrorRow] = []

    rows_with_num: list[tuple[int, dict[str, Any]]] = []
    if fmt_norm == "csv":
        reader = csv.DictReader(io.StringIO(text))
        if reader.fieldnames is None:
            raise ValueError("CSV file is missing a header row")
        for idx, row in enumerate(reader, start=2):
            rows_with_num.append((idx, dict(row)))
    elif fmt_norm == "json":
        parsed = json.loads(text)
        if isinstance(parsed, dict) and "opportunities" in parsed:
            parsed = parsed["opportunities"]
        if not isinstance(parsed, list):
            raise ValueError("JSON import must be a list of opportunity objects")
        for idx, item in enumerate(parsed, start=1):
            if not isinstance(item, dict):
                errors.append(
                    ImportErrorRow(
                        row_number=idx,
                        error="Row is not a JSON object",
                        raw_preview=str(item)[:120],
                    )
                )
                continue
            rows_with_num.append((idx, item))
    else:  # ics
        events = parse_ics_events(text)
        for idx, ev in enumerate(events, start=1):
            cats = ev.get("CATEGORIES", "")
            opp_type = "event"
            for candidate in ("grant", "fellowship", "internship", "competition", "scholarship", "event"):
                if candidate in cats.lower():
                    opp_type = candidate
                    break
            rows_with_num.append(
                (
                    idx,
                    {
                        "title": ev.get("SUMMARY", ""),
                        "organisation": ev.get("ORGANIZER", "Calendar Import"),
                        "type": opp_type,
                        "description": ev.get("DESCRIPTION", ""),
                        "topic_tags": cats,
                        "deadline": ev.get("DTSTART", ev.get("DUE", "")),
                        "url": ev.get("URL", ""),
                        "source": "ics-import",
                    },
                )
            )

    for row_num, raw_row in rows_with_num:
        try:
            create_obj = _coerce_row_to_create(raw_row, default_source=f"{fmt_norm}-import")
            storage.create_opportunity(create_obj)
            imported += 1
        except DuplicateOpportunityError:
            duplicates += 1
        except Exception as exc:
            errors.append(
                ImportErrorRow(
                    row_number=row_num,
                    error=str(exc),
                    raw_preview=json.dumps(raw_row, default=str)[:140],
                )
            )

    return ImportReport(
        format=fmt_norm,  # type: ignore[arg-type]
        imported=imported,
        duplicates_skipped=duplicates,
        quarantined=len(errors),
        errors=errors,
    )


def export_csv(opportunities: list[Opportunity]) -> str:
    """Export opportunities to formula-safe CSV text."""
    buf = io.StringIO()
    fieldnames = [
        "id",
        "title",
        "organisation",
        "type",
        "description",
        "topic_tags",
        "region",
        "eligibility_tags",
        "award_value",
        "currency",
        "effort_hours_estimate",
        "deadline",
        "is_rolling",
        "url",
        "source",
        "pipeline_status",
    ]
    writer = csv.DictWriter(buf, fieldnames=fieldnames)
    writer.writeheader()
    for opp in opportunities:
        writer.writerow(
            {
                "id": opp.id,
                "title": sanitize_csv_cell(opp.title),
                "organisation": sanitize_csv_cell(opp.organisation),
                "type": opp.type,
                "description": sanitize_csv_cell(opp.description),
                "topic_tags": sanitize_csv_cell(",".join(opp.topic_tags)),
                "region": sanitize_csv_cell(opp.region),
                "eligibility_tags": sanitize_csv_cell(",".join(opp.eligibility_tags)),
                "award_value": opp.award_value,
                "currency": opp.currency,
                "effort_hours_estimate": opp.effort_hours_estimate,
                "deadline": opp.deadline.isoformat() if opp.deadline else ("rolling" if opp.is_rolling else ""),
                "is_rolling": str(opp.is_rolling).lower(),
                "url": sanitize_csv_cell(opp.url),
                "source": sanitize_csv_cell(opp.source),
                "pipeline_status": opp.pipeline_status or "",
            }
        )
    return buf.getvalue()


def export_json(opportunities: list[Opportunity]) -> str:
    """Export opportunities to formatted JSON."""
    return json.dumps([opp.model_dump(mode="json") for opp in opportunities], indent=2)


def _ics_escape(text: str) -> str:
    return re.sub(r"[\r\n]+", "\\n", text.replace(",", "\\,"))


def export_ics(opportunities: list[Opportunity], now: datetime | None = None) -> str:
    """Export opportunities with concrete deadlines to an RFC 5545 .ics calendar."""
    stamp = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//SustainableOpportunityTracker//opptracker//EN",
        "CALSCALE:GREGORIAN",
    ]
    for opp in opportunities:
        if opp.deadline is None or opp.is_rolling:
            continue
        dt_start = opp.deadline.astimezone(timezone.utc)
        dt_end = dt_start + timedelta(hours=1)
        lines.extend(
            [
                "BEGIN:VEVENT",
                f"UID:opp-{opp.id}@opptracker.local",
                f"DTSTAMP:{stamp}",
                f"DTSTART:{dt_start.strftime('%Y%m%dT%H%M%SZ')}",
                f"DTEND:{dt_end.strftime('%Y%m%dT%H%M%SZ')}",
                f"SUMMARY:{_ics_escape(opp.title)}",
                f"ORGANIZER:{_ics_escape(opp.organisation)}",
                f"CATEGORIES:{opp.type}",
                f"DESCRIPTION:{_ics_escape(opp.description[:300])}",
                f"URL:{opp.url}" if opp.url else "URL:",
                "END:VEVENT",
            ]
        )
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"
