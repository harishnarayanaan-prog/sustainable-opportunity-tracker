"""Transparent, explainable weighted-sum opportunity ranking with deterministic clock."""

from __future__ import annotations

import math
from dataclasses import dataclass

from opptracker.models import (
    Clock,
    Opportunity,
    RankedOpportunity,
    RankingCriterion,
    SystemClock,
    UserProfile,
)
from opptracker.normalize import normalize_tag


@dataclass(frozen=True)
class RankingConfig:
    """Curve parameters for explainable scoring (tuned on DEV only)."""

    urgency_half_life_days: float = 21.0
    value_scale_usd: float = 100_000.0
    rolling_urgency_score: float = 0.50
    non_preferred_type_score: float = 0.25


def _topic_fit_score(opp: Opportunity, profile: UserProfile) -> tuple[float, str]:
    if not profile.interest_tags:
        return 0.5, "No profile interest tags configured (neutral 0.50)"
    norm_interests = {
        normalize_tag(k): max(0.0, float(v))
        for k, v in profile.interest_tags.items()
        if normalize_tag(k)
    }
    if not norm_interests:
        return 0.5, "No valid profile interest tags (neutral 0.50)"
    total_w = sum(norm_interests.values())
    if total_w <= 0.0:
        return 0.0, "All profile interest weights are zero"
    opp_tags = set(opp.topic_tags)
    matched = [tag for tag in norm_interests if tag in opp_tags]
    matched_w = sum(norm_interests[t] for t in matched)
    score = min(1.0, matched_w / total_w)
    detail = f"Matched {len(matched)}/{len(norm_interests)} tags ({', '.join(matched) or 'none'})"
    return score, detail


def _eligibility_check(opp: Opportunity, profile: UserProfile) -> tuple[bool, float, str]:
    stage = normalize_tag(profile.career_stage)
    opp_elig = set(opp.eligibility_tags)
    if opp_elig and "all" not in opp_elig and stage not in opp_elig:
        return False, 0.0, f"Hard-filtered: requires {', '.join(sorted(opp_elig))}"

    stage_score = 1.0 if (not opp_elig or stage in opp_elig) else 0.85
    prof_region = profile.region.strip().lower()
    opp_region = opp.region.strip().lower()
    if opp_region == prof_region:
        region_factor = 1.0
        region_note = "exact region"
    elif opp_region == "global" or prof_region == "global":
        region_factor = 0.85
        region_note = "global scope"
    else:
        return False, 0.0, f"Hard-filtered: region '{opp.region}' does not match '{profile.region}'"

    score = min(1.0, stage_score * region_factor)
    return True, score, f"Eligible ({stage}, {region_note})"


def _deadline_urgency_score(
    opp: Opportunity, clock: Clock, cfg: RankingConfig
) -> tuple[bool, float, str]:
    if opp.is_rolling or opp.deadline is None:
        return True, cfg.rolling_urgency_score, "Rolling/open deadline (neutral)"
    now = clock.now()
    delta_days = (opp.deadline - now).total_seconds() / 86400.0
    if delta_days < 0.0:
        return False, 0.0, "Excluded: deadline has passed"
    score = math.exp(-delta_days / max(1.0, cfg.urgency_half_life_days))
    return True, min(1.0, max(0.0, score)), f"{delta_days:.1f} days remaining"


def _effort_fit_score(opp: Opportunity, profile: UserProfile) -> tuple[float, str]:
    budget_hours = max(1.0, profile.weekly_available_hours * 2.0)
    effort = max(0.0, opp.effort_hours_estimate)
    if effort <= budget_hours:
        return 1.0, f"Fits within 2-week budget ({effort:.0f}h <= {budget_hours:.0f}h)"
    excess = effort - budget_hours
    score = math.exp(-excess / budget_hours)
    return max(0.0, min(1.0, score)), f"Exceeds 2-week budget ({effort:.0f}h > {budget_hours:.0f}h)"


def _value_score(opp: Opportunity, cfg: RankingConfig) -> tuple[float, str]:
    val = max(0.0, opp.award_value_usd_equiv)
    if val <= 0.0:
        return 0.0, "No monetary award listed"
    score = min(1.0, math.log1p(val) / math.log1p(max(1.0, cfg.value_scale_usd)))
    return score, f"~USD {val:,.0f} illustrative equiv."


def _type_preference_score(opp: Opportunity, profile: UserProfile, cfg: RankingConfig) -> tuple[float, str]:
    if not profile.preferred_types:
        return 0.5, "No type preferences set"
    if opp.type in profile.preferred_types:
        return 1.0, f"Preferred type ({opp.type})"
    return cfg.non_preferred_type_score, f"Non-preferred type ({opp.type})"


def score_opportunity(
    opp: Opportunity,
    profile: UserProfile,
    *,
    clock: Clock | None = None,
    config: RankingConfig | None = None,
) -> RankedOpportunity:
    """Compute explainable [0,1] score and exact additive criterion contributions."""
    clk = clock or SystemClock()
    cfg = config or RankingConfig()
    weights = profile.weights.normalized()

    elig_ok, elig_raw, elig_detail = _eligibility_check(opp, profile)
    dl_ok, dl_raw, dl_detail = _deadline_urgency_score(opp, clk, cfg)

    if not elig_ok or not dl_ok:
        reason = elig_detail if not elig_ok else dl_detail
        zero_criteria = [
            RankingCriterion(criterion=k, raw_score=0.0, weight=weights[k], contribution=0.0, detail=reason)
            for k in ("topic_fit", "eligibility_match", "deadline_urgency", "effort_fit", "value", "type_preference")
        ]
        return RankedOpportunity(
            opportunity=opp,
            total_score=0.0,
            eligible=False,
            excluded_reason=reason,
            criteria=zero_criteria,
            explanation=f"Excluded: {reason}",
        )

    topic_raw, topic_detail = _topic_fit_score(opp, profile)
    eff_raw, eff_detail = _effort_fit_score(opp, profile)
    val_raw, val_detail = _value_score(opp, cfg)
    type_raw, type_detail = _type_preference_score(opp, profile, cfg)

    raw_items = [
        ("topic_fit", topic_raw, topic_detail),
        ("eligibility_match", elig_raw, elig_detail),
        ("deadline_urgency", dl_raw, dl_detail),
        ("effort_fit", eff_raw, eff_detail),
        ("value", val_raw, val_detail),
        ("type_preference", type_raw, type_detail),
    ]

    criteria: list[RankingCriterion] = []
    for name, raw_s, detail in raw_items:
        w = weights[name]
        contrib = w * raw_s
        criteria.append(
            RankingCriterion(
                criterion=name,
                raw_score=round(raw_s, 6),
                weight=round(w, 6),
                contribution=contrib,
                detail=detail,
            )
        )

    total = sum(c.contribution for c in criteria)
    top_reasons = sorted(criteria, key=lambda c: -c.contribution)[:2]
    explanation = (
        f"Score {total:.3f}: driven by {top_reasons[0].criterion} ({top_reasons[0].detail}) "
        f"and {top_reasons[1].criterion} ({top_reasons[1].detail})."
    )
    return RankedOpportunity(
        opportunity=opp,
        total_score=total,
        eligible=True,
        excluded_reason=None,
        criteria=criteria,
        explanation=explanation,
    )


def rank_opportunities(
    opportunities: list[Opportunity],
    profile: UserProfile,
    *,
    clock: Clock | None = None,
    config: RankingConfig | None = None,
    include_ineligible: bool = False,
) -> list[RankedOpportunity]:
    """Rank opportunities for a profile with stable (-total_score, id) tie-breaking."""
    scored = [score_opportunity(o, profile, clock=clock, config=config) for o in opportunities]
    if not include_ineligible:
        scored = [r for r in scored if r.eligible]
    scored.sort(key=lambda r: (0 if r.eligible else 1, -round(r.total_score, 10), r.opportunity.id))
    return scored
