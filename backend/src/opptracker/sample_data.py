"""Deterministic synthetic sample sustainability opportunities (fictional organisations only)."""

from __future__ import annotations

import random
from datetime import datetime, timedelta

from opptracker.models import Clock, OpportunityCreate, SystemClock
from opptracker.storage import DuplicateOpportunityError, TrackerStorage

_SAMPLE_ORGS = [
    "Verdant Horizon Foundation",
    "Solstice CleanTech Collective",
    "BlueCanopy Research Trust",
    "NorthGrid Energy Alliance",
    "CircularForge Institute",
    "Tidewater Ecology Lab",
    "AeroLeaf Climate Fellows",
    "TerraPulse Innovation Fund",
]

_SAMPLE_TOPICS = [
    ["climate", "clean-energy"],
    ["circular-economy", "materials"],
    ["biodiversity", "water"],
    ["sustainable-agriculture", "climate"],
    ["clean-energy", "grid-storage"],
    ["urban-sustainability", "mobility"],
]


def build_sample_opportunities(
    count: int = 24,
    *,
    seed: int = 2026,
    clock: Clock | None = None,
) -> list[OpportunityCreate]:
    """Generate deterministic synthetic sustainability opportunities."""
    rng = random.Random(seed)
    now = (clock or SystemClock()).now()
    types = ["grant", "fellowship", "internship", "competition", "event", "scholarship"]
    regions = ["global", "north america", "europe", "asia-pacific"]
    stages = ["undergraduate", "graduate", "phd", "all"]
    currencies = ["USD", "EUR", "GBP", "CAD"]

    items: list[OpportunityCreate] = []
    for i in range(1, count + 1):
        opp_type = types[(i - 1) % len(types)]
        org = _SAMPLE_ORGS[(i - 1) % len(_SAMPLE_ORGS)]
        topics = _SAMPLE_TOPICS[(i - 1) % len(_SAMPLE_TOPICS)]
        region = regions[rng.randrange(len(regions))]
        stage = stages[rng.randrange(len(stages))]
        curr = currencies[rng.randrange(len(currencies))]
        val = float(rng.choice([1500, 3000, 5000, 10000, 25000, 50000]))
        effort = float(rng.choice([4, 8, 12, 18, 24, 35]))
        is_rolling = i % 6 == 0
        dl: datetime | None = None if is_rolling else now + timedelta(days=3 + (i * 4) % 75)
        items.append(
            OpportunityCreate(
                title=f"Fictional {org.split()[0]} {opp_type.title()} Cohort #{i:02d}",
                organisation=org,
                type=opp_type,  # type: ignore[arg-type]
                description=(
                    f"Synthetic sample {opp_type} supporting student work in "
                    f"{', '.join(topics)} ({region}). Not a real programme."
                ),
                topic_tags=topics,
                region=region,
                eligibility_tags=[stage],
                award_value=val,
                currency=curr,
                effort_hours_estimate=effort,
                deadline=dl,
                is_rolling=is_rolling,
                posted_date=now - timedelta(days=5),
                url=f"https://example.invalid/opportunities/sample-{i:02d}",
                source="synthetic-sample",
                is_sample=True,
            )
        )
    return items


def seed_sample_data(storage: TrackerStorage, *, count: int = 24, seed: int = 2026) -> int:
    """Idempotently seed synthetic sample opportunities into storage."""
    inserted = 0
    for item in build_sample_opportunities(count=count, seed=seed, clock=storage.clock):
        try:
            storage.create_opportunity(item)
            inserted += 1
        except DuplicateOpportunityError:
            continue
    return inserted
