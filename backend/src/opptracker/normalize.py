"""Normalization helpers for deadlines, currencies (illustrative), URLs, and tags."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

# Documented illustrative fixed comparison rates to USD (offline, not live FX).
ILLUSTRATIVE_FX_TO_USD: dict[str, float] = {
    "USD": 1.0,
    "EUR": 1.08,
    "GBP": 1.27,
    "CAD": 0.73,
    "AUD": 0.65,
    "INR": 0.012,
    "CHF": 1.12,
    "JPY": 0.0065,
}

_DATE_FORMATS = (
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%d-%m-%Y",
    "%d/%m/%Y",
    "%m/%d/%Y",
    "%Y%m%d",
    "%Y%m%dT%H%M%SZ",
    "%Y%m%dT%H%M%S",
    "%b %d, %Y",
    "%B %d, %Y",
)

_TRACKING_PARAMS = {"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "ref"}


def parse_deadline(value: str | datetime | None) -> tuple[datetime | None, bool]:
    """Parse a deadline string or datetime into (UTC datetime | None, is_rolling).

    Returns (None, True) for 'rolling'/'ongoing'/'open'. Raises ValueError on invalid text.
    """
    if value is None:
        return None, False
    if isinstance(value, datetime):
        dt = value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc), False

    raw = value.strip()
    if not raw:
        return None, False
    if raw.lower() in {"rolling", "ongoing", "continuous", "open"}:
        return None, True

    # Try ISO 8601 first (supports offsets and Z)
    iso_candidate = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
    try:
        dt = datetime.fromisoformat(iso_candidate)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc), False
    except ValueError:
        pass

    for fmt in _DATE_FORMATS:
        try:
            dt = datetime.strptime(raw, fmt).replace(tzinfo=timezone.utc)
            return dt, False
        except ValueError:
            continue

    raise ValueError(f"Unrecognized deadline format: {value!r}")


def normalize_currency(currency: str) -> str:
    """Normalize a 3-letter currency code to uppercase."""
    code = currency.strip().upper()
    if not re.fullmatch(r"[A-Z]{3}", code):
        raise ValueError(f"Invalid ISO-style currency code: {currency!r}")
    return code


def to_usd_equivalent(amount: float, currency: str) -> float:
    """Convert award_value to an illustrative USD comparison figure."""
    if amount < 0:
        raise ValueError("award_value must be >= 0")
    code = normalize_currency(currency)
    rate = ILLUSTRATIVE_FX_TO_USD.get(code, 1.0)
    return round(float(amount) * rate, 2)


def canonicalize_url(url: str) -> str:
    """Canonicalize URL (lowercase scheme/host, strip tracking params and trailing slash)."""
    raw = url.strip()
    if not raw:
        return ""
    parsed = urlparse(raw)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"URL must be http or https with a host: {url!r}")
    scheme = parsed.scheme.lower()
    netloc = parsed.netloc.lower()
    path = parsed.path.rstrip("/") or "/"
    kept_query = [
        (k, v) for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if k.lower() not in _TRACKING_PARAMS
    ]
    kept_query.sort()
    return urlunparse((scheme, netloc, path, "", urlencode(kept_query), ""))


def normalize_tag(tag: str) -> str:
    """Normalize a single topic or eligibility tag to lowercase hyphenated slug."""
    cleaned = re.sub(r"[^a-z0-9]+", "-", tag.strip().lower()).strip("-")
    return cleaned


def normalize_tags(tags: list[str] | str) -> list[str]:
    """Normalize and deduplicate a list or comma/semicolon-separated string of tags."""
    if isinstance(tags, str):
        items = re.split(r"[,;|]", tags)
    else:
        items = list(tags)
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        slug = normalize_tag(item)
        if slug and slug not in seen:
            seen.add(slug)
            out.append(slug)
    return out


def normalize_region(region: str) -> str:
    """Normalize region/country string."""
    s = re.sub(r"\s+", " ", region.strip().lower())
    return s or "global"


def dedup_key(title: str, organisation: str, canonical_url: str) -> str:
    """Compute a deterministic deduplication key preferring canonical URL."""
    if canonical_url:
        return f"url:{canonical_url}"
    t = re.sub(r"\s+", " ", title.strip().lower())
    o = re.sub(r"\s+", " ", organisation.strip().lower())
    return f"title_org:{t}::{o}"
