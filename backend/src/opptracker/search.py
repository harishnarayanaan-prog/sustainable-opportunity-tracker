"""Filtering, sorting, pagination, and self-contained BM25 text search."""

from __future__ import annotations

import math
import re
from collections import Counter
from datetime import datetime, timedelta

from opptracker.models import Clock, Opportunity, SystemClock
from opptracker.normalize import normalize_tag

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    """Lowercase alphanumeric tokenizer."""
    return _TOKEN_RE.findall(text.lower())


def bm25_scores(
    query: str,
    opportunities: list[Opportunity],
    *,
    k1: float = 1.5,
    b: float = 0.75,
) -> dict[int, float]:
    """Compute BM25 relevance scores for opportunities against query."""
    q_tokens = tokenize(query)
    if not q_tokens or not opportunities:
        return {opp.id: 0.0 for opp in opportunities}

    docs: list[tuple[int, list[str]]] = []
    df: Counter[str] = Counter()
    for opp in opportunities:
        doc_text = " ".join(
            [opp.title, opp.organisation, opp.description, " ".join(opp.topic_tags), opp.type]
        )
        toks = tokenize(doc_text)
        docs.append((opp.id, toks))
        for t in set(toks):
            df[t] += 1

    n_docs = len(docs)
    avgdl = sum(len(t) for _, t in docs) / max(1, n_docs)
    scores: dict[int, float] = {}
    for opp_id, toks in docs:
        tf = Counter(toks)
        dl = len(toks)
        score = 0.0
        for qt in set(q_tokens):
            if qt not in tf:
                continue
            idf = math.log(1.0 + (n_docs - df[qt] + 0.5) / (df[qt] + 0.5))
            freq = tf[qt]
            denom = freq + k1 * (1.0 - b + b * dl / max(avgdl, 1e-9))
            score += idf * (freq * (k1 + 1.0)) / max(denom, 1e-9)
        scores[opp_id] = round(score, 6)
    return scores


def filter_and_search(
    opportunities: list[Opportunity],
    *,
    opp_type: str | None = None,
    topic: str | None = None,
    region: str | None = None,
    eligibility: str | None = None,
    deadline_within_days: int | None = None,
    min_value_usd: float | None = None,
    max_value_usd: float | None = None,
    q: str | None = None,
    sort_by: str = "deadline",
    page: int = 1,
    page_size: int = 20,
    clock: Clock | None = None,
) -> tuple[list[Opportunity], int]:
    """Filter, search, sort, and paginate opportunities. Returns (items, total_matching)."""
    now = (clock or SystemClock()).now()
    filtered: list[Opportunity] = []
    topic_norm = normalize_tag(topic) if topic else None
    elig_norm = normalize_tag(eligibility) if eligibility else None
    region_norm = region.strip().lower() if region else None
    type_norm = opp_type.strip().lower() if opp_type else None

    for opp in opportunities:
        if type_norm and opp.type != type_norm:
            continue
        if topic_norm and topic_norm not in opp.topic_tags:
            continue
        if region_norm and region_norm not in opp.region and opp.region != "global":
            continue
        if elig_norm and elig_norm not in opp.eligibility_tags and "all" not in opp.eligibility_tags:
            continue
        if min_value_usd is not None and opp.award_value_usd_equiv < min_value_usd:
            continue
        if max_value_usd is not None and opp.award_value_usd_equiv > max_value_usd:
            continue
        if deadline_within_days is not None:
            if opp.is_rolling or opp.deadline is None:
                continue
            cutoff = now + timedelta(days=deadline_within_days)
            if opp.deadline < now or opp.deadline > cutoff:
                continue
        filtered.append(opp)

    rel_scores: dict[int, float] = {}
    if q and q.strip():
        rel_scores = bm25_scores(q, filtered)
        filtered = [o for o in filtered if rel_scores.get(o.id, 0.0) > 0.0]

    if sort_by == "relevance" and q and q.strip():
        filtered.sort(key=lambda o: (-rel_scores.get(o.id, 0.0), o.id))
    elif sort_by == "value":
        filtered.sort(key=lambda o: (-o.award_value_usd_equiv, o.id))
    elif sort_by == "title":
        filtered.sort(key=lambda o: (o.title.lower(), o.id))
    else:  # deadline (soonest concrete deadline first, rolling/none after)
        far_future = datetime.max.replace(tzinfo=now.tzinfo)
        filtered.sort(key=lambda o: (1 if (o.is_rolling or o.deadline is None) else 0, o.deadline or far_future, o.id))

    total = len(filtered)
    start = (page - 1) * page_size
    end = start + page_size
    return filtered[start:end], total
