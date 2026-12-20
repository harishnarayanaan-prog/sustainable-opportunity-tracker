"""Pipeline conversion funnel statistics and clock-driven local reminders."""

from __future__ import annotations

from collections import Counter
from datetime import timedelta
from typing import Any

from opptracker.models import Clock, Opportunity, SystemClock

PIPELINE_STAGES = (
    "saved",
    "preparing",
    "applied",
    "interview",
    "accepted",
    "rejected",
    "withdrawn",
)


def compute_funnel_stats(opportunities: list[Opportunity]) -> dict[str, Any]:
    """Compute counts per pipeline stage and conversion ratios."""
    counts = Counter(o.pipeline_status for o in opportunities if o.pipeline_status is not None)
    stage_counts = {stage: int(counts.get(stage, 0)) for stage in PIPELINE_STAGES}
    tracked = sum(stage_counts.values())
    submitted = (
        stage_counts["applied"]
        + stage_counts["interview"]
        + stage_counts["accepted"]
        + stage_counts["rejected"]
    )
    interviews_reached = stage_counts["interview"] + stage_counts["accepted"]
    return {
        "total_opportunities": len(opportunities),
        "total_tracked": tracked,
        "by_stage": stage_counts,
        "conversion": {
            "tracked_to_applied": round(submitted / tracked, 4) if tracked else 0.0,
            "applied_to_interview": round(interviews_reached / submitted, 4) if submitted else 0.0,
            "interview_to_accepted": round(stage_counts["accepted"] / interviews_reached, 4)
            if interviews_reached
            else 0.0,
        },
    }


def compute_reminders(
    opportunities: list[Opportunity],
    *,
    clock: Clock | None = None,
    upcoming_days: int = 14,
) -> dict[str, list[dict[str, Any]]]:
    """Compute local upcoming deadlines and overdue follow-ups/deadlines (no emails sent)."""
    now = (clock or SystemClock()).now()
    horizon = now + timedelta(days=upcoming_days)
    upcoming: list[dict[str, Any]] = []
    overdue: list[dict[str, Any]] = []

    for opp in opportunities:
        if opp.pipeline_status in {"accepted", "rejected", "withdrawn"}:
            continue
        if opp.deadline is not None and not opp.is_rolling:
            if opp.deadline < now and opp.pipeline_status in {"saved", "preparing"}:
                overdue.append(
                    {
                        "opportunity_id": opp.id,
                        "title": opp.title,
                        "reason": "deadline_passed_before_apply",
                        "due_at": opp.deadline.isoformat(),
                    }
                )
            elif now <= opp.deadline <= horizon:
                upcoming.append(
                    {
                        "opportunity_id": opp.id,
                        "title": opp.title,
                        "reason": "deadline_upcoming",
                        "due_at": opp.deadline.isoformat(),
                        "days_left": round((opp.deadline - now).total_seconds() / 86400.0, 1),
                    }
                )
        if opp.follow_up_date is not None and opp.follow_up_date < now:
            overdue.append(
                {
                    "opportunity_id": opp.id,
                    "title": opp.title,
                    "reason": "follow_up_overdue",
                    "due_at": opp.follow_up_date.isoformat(),
                }
            )

    upcoming.sort(key=lambda x: x["due_at"])
    overdue.sort(key=lambda x: x["due_at"])
    return {"upcoming": upcoming, "overdue": overdue}
