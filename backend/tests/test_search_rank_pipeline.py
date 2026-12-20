"""Tests for filtering, BM25 search, explainable ranking invariants, pipeline, and reminders."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from hypothesis import given
from hypothesis import strategies as st

from opptracker.models import (
    FixedClock,
    OpportunityCreate,
    PipelineStatus,
    ProfileWeights,
    UserProfile,
    UserProfileUpdate,
)
from opptracker.pipeline import compute_funnel_stats, compute_reminders
from opptracker.ranking import rank_opportunities, score_opportunity
from opptracker.search import filter_and_search
from opptracker.storage import InvalidTransitionError, TrackerStorage


def _seed_fixture(storage: TrackerStorage, now: datetime) -> list[int]:
    specs = [
        OpportunityCreate(
            title="Solar Microgrid Fellowship",
            organisation="Org A",
            type="fellowship",
            description="Design rural solar microgrids and battery storage.",
            topic_tags=["clean-energy", "climate"],
            region="global",
            eligibility_tags=["undergraduate"],
            award_value=15000,
            effort_hours_estimate=12,
            deadline=now + timedelta(days=5),
            url="https://example.invalid/1",
        ),
        OpportunityCreate(
            title="Ocean Plastics Hackathon",
            organisation="Org B",
            type="competition",
            description="Weekend circular materials sprint.",
            topic_tags=["circular-economy"],
            region="europe",
            eligibility_tags=["all"],
            award_value=3000,
            effort_hours_estimate=20,
            deadline=now + timedelta(days=30),
            url="https://example.invalid/2",
        ),
        OpportunityCreate(
            title="Expired Climate Grant",
            organisation="Org C",
            type="grant",
            topic_tags=["climate"],
            region="global",
            eligibility_tags=["undergraduate"],
            award_value=50000,
            deadline=now - timedelta(days=2),
            url="https://example.invalid/3",
        ),
        OpportunityCreate(
            title="Rolling Water Internship",
            organisation="Org D",
            type="internship",
            topic_tags=["water", "climate"],
            region="global",
            eligibility_tags=["phd"],
            award_value=4000,
            is_rolling=True,
            url="https://example.invalid/4",
        ),
    ]
    return [storage.create_opportunity(s).id for s in specs]


def test_filter_search_and_pagination() -> None:
    now = datetime(2026, 6, 1, tzinfo=timezone.utc)
    clock = FixedClock(now)
    storage = TrackerStorage(":memory:", clock=clock)
    _seed_fixture(storage, now)
    opps = storage.list_opportunities()

    res_topic, total_topic = filter_and_search(opps, topic="clean-energy", clock=clock)
    assert total_topic == 1
    assert res_topic[0].title == "Solar Microgrid Fellowship"

    res_bm25, total_q = filter_and_search(opps, q="solar microgrids", sort_by="relevance", clock=clock)
    assert total_q == 1
    assert res_bm25[0].title == "Solar Microgrid Fellowship"

    page1, total_all = filter_and_search(opps, page=1, page_size=2, clock=clock)
    page2, _ = filter_and_search(opps, page=2, page_size=2, clock=clock)
    assert total_all == 4
    assert len(page1) == 2 and len(page2) == 2
    assert {o.id for o in page1}.isdisjoint({o.id for o in page2})


def test_ranking_invariants_monotonicity_and_exclusions() -> None:
    now = datetime(2026, 6, 1, tzinfo=timezone.utc)
    clock = FixedClock(now)
    storage = TrackerStorage(":memory:", clock=clock)
    ids = _seed_fixture(storage, now)
    opps = storage.list_opportunities()
    profile = UserProfile(
        interest_tags={"clean-energy": 1.0, "climate": 0.8},
        career_stage="undergraduate",
        region="global",
        weekly_available_hours=10.0,
        preferred_types=["fellowship", "grant"],
    )

    ranked = rank_opportunities(opps, profile, clock=clock, include_ineligible=True)
    by_id = {r.opportunity.id: r for r in ranked}

    # Expired item excluded, PhD-only item hard-filtered for undergraduate
    assert by_id[ids[2]].eligible is False
    assert by_id[ids[3]].eligible is False
    assert by_id[ids[0]].eligible is True

    # Contributions sum to total_score and bounds hold
    for r in ranked:
        assert 0.0 <= r.total_score <= 1.0
        assert r.total_score == pytest.approx(sum(c.contribution for c in r.criteria), abs=1e-9)

    # Monotonicity: closer deadline raises deadline_urgency
    opp_near = opps[0]
    opp_far = opp_near.model_copy(update={"deadline": now + timedelta(days=45)})
    s_near = score_opportunity(opp_near, profile, clock=clock)
    s_far = score_opportunity(opp_far, profile, clock=clock)
    urg_near = next(c.raw_score for c in s_near.criteria if c.criterion == "deadline_urgency")
    urg_far = next(c.raw_score for c in s_far.criteria if c.criterion == "deadline_urgency")
    assert urg_near > urg_far

    # Rolling deadline is neutral (0.50)
    opp_roll = opp_near.model_copy(update={"deadline": None, "is_rolling": True})
    s_roll = score_opportunity(opp_roll, profile, clock=clock)
    assert next(c.raw_score for c in s_roll.criteria if c.criterion == "deadline_urgency") == 0.5


@given(
    w1=st.floats(min_value=0.1, max_value=5.0),
    w2=st.floats(min_value=0.1, max_value=5.0),
    w3=st.floats(min_value=0.1, max_value=5.0),
)
def test_ranking_score_always_bounded_and_additive(w1: float, w2: float, w3: float) -> None:
    now = datetime(2026, 6, 1, tzinfo=timezone.utc)
    clock = FixedClock(now)
    storage = TrackerStorage(":memory:", clock=clock)
    _seed_fixture(storage, now)
    opp = storage.list_opportunities()[0]
    prof = UserProfile(weights=ProfileWeights(topic_fit=w1, eligibility_match=w2, deadline_urgency=w3))
    res = score_opportunity(opp, prof, clock=clock)
    assert 0.0 <= res.total_score <= 1.0
    assert res.total_score == pytest.approx(sum(c.contribution for c in res.criteria), abs=1e-9)


@pytest.mark.parametrize(
    ("from_status", "to_status", "allowed"),
    [
        (None, "saved", True),
        (None, "applied", False),
        ("saved", "preparing", True),
        ("saved", "interview", False),
        ("preparing", "applied", True),
        ("applied", "interview", True),
        ("interview", "accepted", True),
        ("rejected", "saved", False),
        ("withdrawn", "saved", True),
    ],
    ids=[
        "init_saved",
        "init_applied_forbidden",
        "saved_to_preparing",
        "saved_to_interview_forbidden",
        "preparing_to_applied",
        "applied_to_interview",
        "interview_to_accepted",
        "rejected_terminal",
        "withdrawn_reopen",
    ],
)
def test_pipeline_transitions_matrix(
    from_status: PipelineStatus | None,
    to_status: PipelineStatus,
    allowed: bool,
) -> None:
    now = datetime(2026, 6, 1, tzinfo=timezone.utc)
    storage = TrackerStorage(":memory:", clock=FixedClock(now))
    opp = storage.create_opportunity(
        OpportunityCreate(title="Pipeline Item", organisation="Org", type="grant", deadline=now + timedelta(days=10))
    )
    path_to_state: dict[PipelineStatus | None, list[PipelineStatus]] = {
        None: [],
        "saved": ["saved"],
        "preparing": ["saved", "preparing"],
        "applied": ["saved", "preparing", "applied"],
        "interview": ["saved", "preparing", "applied", "interview"],
        "rejected": ["saved", "preparing", "applied", "rejected"],
        "withdrawn": ["saved", "withdrawn"],
    }
    for step in path_to_state[from_status]:
        storage.transition_pipeline(opp.id, step)

    if allowed:
        updated = storage.transition_pipeline(opp.id, to_status, notes="step ok")
        assert updated.pipeline_status == to_status
    else:
        with pytest.raises(InvalidTransitionError):
            storage.transition_pipeline(opp.id, to_status)


def test_funnel_stats_and_clock_reminders() -> None:
    now = datetime(2026, 6, 1, tzinfo=timezone.utc)
    clock = FixedClock(now)
    storage = TrackerStorage(":memory:", clock=clock)
    ids = _seed_fixture(storage, now)
    storage.transition_pipeline(ids[0], "saved", follow_up_date=now - timedelta(days=1))
    storage.transition_pipeline(ids[2], "saved")

    opps = storage.list_opportunities()
    funnel = compute_funnel_stats(opps)
    assert funnel["total_opportunities"] == 4
    assert funnel["total_tracked"] == 2
    assert funnel["by_stage"]["saved"] == 2

    rems = compute_reminders(opps, clock=clock, upcoming_days=14)
    assert len(rems["upcoming"]) == 1
    assert len(rems["overdue"]) == 2

    # Profile update
    prof = storage.update_profile(
        UserProfileUpdate(
            name="Updated",
            interest_tags={"climate": 1.0},
            career_stage="undergraduate",
            region="global",
            weekly_available_hours=15.0,
            preferred_types=["grant"],
            weights=ProfileWeights(),
        )
    )
    assert prof.name == "Updated"
