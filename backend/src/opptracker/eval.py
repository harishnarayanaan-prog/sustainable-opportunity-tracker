"""Pre-registered offline ranking evaluation harness (synthetic corpus & author-written labels)."""

from __future__ import annotations

import hashlib
import json
import math
import random
from datetime import datetime, timedelta, timezone
from typing import Any

import numpy as np

from opptracker.models import FixedClock, Opportunity, OpportunityType, ProfileWeights, UserProfile
from opptracker.normalize import to_usd_equivalent
from opptracker.ranking import RankingConfig, rank_opportunities

EVAL_LABEL = "synthetic corpus; author-written relevance labels; small sample; not real user preference"
EVAL_NOW = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)

_TOPICS_POOL = [
    "climate",
    "clean-energy",
    "circular-economy",
    "biodiversity",
    "water",
    "sustainable-agriculture",
    "grid-storage",
    "urban-sustainability",
    "mobility",
    "carbon-accounting",
    "materials",
    "ocean-conservation",
]
_REGIONS = ["global", "north america", "europe", "asia-pacific"]
_STAGES = ["undergraduate", "graduate", "phd", "all"]
_TYPES: list[OpportunityType] = [
    "grant",
    "fellowship",
    "internship",
    "competition",
    "event",
    "scholarship",
]


def _bootstrap_ci(values: list[float], seed: int = 42, n_boot: int = 1000) -> list[float]:
    if not values:
        return [0.0, 0.0]
    arr = np.asarray(values, dtype=float)
    rng = np.random.default_rng(seed)
    n = len(arr)
    boots = [float(np.mean(arr[rng.integers(0, n, size=n)])) for _ in range(n_boot)]
    return [round(float(np.percentile(boots, 2.5)), 4), round(float(np.percentile(boots, 97.5)), 4)]


def ndcg_at_k(relevances: list[int], k: int = 10) -> float:
    """Compute NDCG@k for graded relevance labels in {0, 1, 2, 3}."""
    top = relevances[:k]
    dcg = sum(((2**rel - 1) / math.log2(idx + 2)) for idx, rel in enumerate(top))
    ideal = sorted(relevances, reverse=True)[:k]
    idcg = sum(((2**rel - 1) / math.log2(idx + 2)) for idx, rel in enumerate(ideal))
    return round(dcg / idcg, 4) if idcg > 0.0 else 0.0


def precision_at_k(relevances: list[int], k: int = 5, min_rel: int = 2) -> float:
    """Compute Precision@k treating relevance >= min_rel as relevant."""
    top = relevances[:k]
    if not top:
        return 0.0
    return round(sum(1 for r in top if r >= min_rel) / len(top), 4)


def kendall_tau(order_a: list[int], order_b: list[int]) -> float:
    """Compute Kendall's tau-a between two rankings of the same item IDs."""
    n = len(order_a)
    if n < 2:
        return 1.0
    rank_b = {item_id: idx for idx, item_id in enumerate(order_b)}
    concordant = 0
    discordant = 0
    for i in range(n):
        for j in range(i + 1, n):
            bi = rank_b[order_a[i]]
            bj = rank_b[order_a[j]]
            if bi < bj:
                concordant += 1
            else:
                discordant += 1
    total = n * (n - 1) // 2
    return round((concordant - discordant) / total, 4) if total > 0 else 1.0


def generate_synthetic_eval_data(
    seed: int = 2026,
) -> tuple[list[Opportunity], list[UserProfile], dict[int, dict[int, int]], str]:
    """Generate 420 synthetic opportunities, 20 profiles (8 DEV, 12 TEST), and 40 labels/profile."""
    rng = random.Random(seed)
    now = EVAL_NOW
    opps: list[Opportunity] = []
    for oid in range(1, 421):
        opp_type = _TYPES[(oid - 1) % len(_TYPES)]
        topics = rng.sample(_TOPICS_POOL, k=rng.choice([2, 3]))
        region = rng.choice(_REGIONS)
        stage = rng.choice(_STAGES)
        val = float(rng.choice([500, 1500, 3500, 8000, 15000, 35000, 75000]))
        curr = rng.choice(["USD", "EUR", "GBP", "CAD"])
        effort = float(rng.choice([4, 8, 12, 16, 24, 36, 48]))
        is_rolling = oid % 10 == 0
        if is_rolling:
            dl = None
        elif oid % 25 == 0:
            dl = now - timedelta(days=rng.randint(1, 10))  # expired
        else:
            dl = now + timedelta(days=rng.randint(1, 90))
        opps.append(
            Opportunity(
                id=oid,
                title=f"Synthetic {topics[0].title()} {opp_type.title()} #{oid:03d}",
                organisation=f"Fictional Org {(oid % 30) + 1:02d}",
                type=opp_type,
                description=f"Synthetic programme on {' and '.join(topics)} in {region}.",
                topic_tags=topics,
                region=region,
                eligibility_tags=[stage],
                award_value=val,
                currency=curr,
                award_value_usd_equiv=to_usd_equivalent(val, curr),
                effort_hours_estimate=effort,
                deadline=dl,
                is_rolling=is_rolling,
                posted_date=now - timedelta(days=7),
                url=f"https://example.invalid/eval/{oid}",
                canonical_url=f"https://example.invalid/eval/{oid}",
                source="synthetic-eval",
                is_sample=True,
                created_at=now,
                updated_at=now,
            )
        )

    profiles: list[UserProfile] = []
    labels: dict[int, dict[int, int]] = {}
    for pid in range(1, 21):
        chosen_topics = rng.sample(_TOPICS_POOL, k=3)
        interests = {
            chosen_topics[0]: 1.0,
            chosen_topics[1]: 0.75,
            chosen_topics[2]: 0.5,
        }
        stage = rng.choice(["undergraduate", "graduate", "phd"])
        region = rng.choice(_REGIONS)
        hours = float(rng.choice([8.0, 12.0, 18.0]))
        pref_types = rng.sample(_TYPES, k=3)
        prof = UserProfile(
            id=pid,
            name=f"Synthetic Student #{pid:02d}",
            interest_tags=interests,
            career_stage=stage,
            region=region,
            weekly_available_hours=hours,
            preferred_types=pref_types,
            weights=ProfileWeights(),
            updated_at=now,
        )
        profiles.append(prof)

        # Sample 40 candidate opportunities per profile and assign graded 0-3 rubric labels
        candidates = rng.sample(opps, k=40)
        prof_labels: dict[int, int] = {}
        for o in candidates:
            stage_ok = "all" in o.eligibility_tags or stage in o.eligibility_tags
            region_ok = o.region == "global" or region == "global" or o.region == region
            not_expired = o.is_rolling or (o.deadline is not None and o.deadline >= now)
            if not (stage_ok and region_ok and not_expired):
                prof_labels[o.id] = 0
                continue
            matched_w = sum(interests.get(t, 0.0) for t in o.topic_tags)
            topic_ratio = matched_w / sum(interests.values())
            effort_ok = 1.0 if o.effort_hours_estimate <= hours * 2.0 else 0.3
            type_bonus = 0.45 if o.type in pref_types else 0.0
            urg_bonus = 0.35 if (o.deadline is not None and (o.deadline - now).days <= 21) else 0.1
            rubric = 2.0 * topic_ratio + 0.65 * effort_ok + type_bonus + urg_bonus + rng.gauss(0.0, 0.08)
            if rubric >= 1.85:
                rel = 3
            elif rubric >= 1.15:
                rel = 2
            elif rubric >= 0.65:
                rel = 1
            else:
                rel = 0
            prof_labels[o.id] = rel
        labels[pid] = prof_labels

    manifest = {
        "opps": [o.model_dump(mode="json") for o in opps],
        "profiles": [p.model_dump(mode="json") for p in profiles],
        "labels": {str(k): v for k, v in labels.items()},
    }
    sha = hashlib.sha256(json.dumps(manifest, sort_keys=True).encode("utf-8")).hexdigest()
    return opps, profiles, labels, sha


def _baseline_order(
    candidates: list[Opportunity],
    profile: UserProfile,
    method: str,
    seed: int,
) -> list[int]:
    if method == "random":
        ids = [o.id for o in candidates]
        random.Random(seed + profile.id).shuffle(ids)
        return ids
    if method == "soonest_deadline":
        far = datetime.max.replace(tzinfo=timezone.utc)
        return [
            o.id
            for o in sorted(
                candidates,
                key=lambda o: (
                    1 if (o.is_rolling or o.deadline is None or o.deadline < EVAL_NOW) else 0,
                    o.deadline or far,
                    o.id,
                ),
            )
        ]
    if method == "keyword_overlap":
        interests = set(profile.interest_tags.keys())
        return [
            o.id
            for o in sorted(
                candidates,
                key=lambda o: (-len(interests & set(o.topic_tags)), o.id),
            )
        ]
    if method == "highest_value":
        return [
            o.id
            for o in sorted(candidates, key=lambda o: (-o.award_value_usd_equiv, o.id))
        ]
    raise ValueError(f"Unknown baseline: {method}")


def run_ranking_evaluation(seed: int = 2026) -> dict[str, Any]:
    """Tune on DEV (8 profiles), freeze, and evaluate TEST (12 profiles) ONCE."""
    opps, profiles, labels, manifest_sha = generate_synthetic_eval_data(seed=seed)
    opp_by_id = {o.id: o for o in opps}
    clock = FixedClock(EVAL_NOW)

    dev_profiles = profiles[:8]
    test_profiles = profiles[8:]

    weight_presets = [
        (
            "balanced",
            ProfileWeights(
                topic_fit=0.32,
                eligibility_match=0.20,
                deadline_urgency=0.18,
                effort_fit=0.10,
                value=0.12,
                type_preference=0.08,
            ),
        ),
        (
            "topic_heavy",
            ProfileWeights(
                topic_fit=0.45,
                eligibility_match=0.18,
                deadline_urgency=0.15,
                effort_fit=0.10,
                value=0.05,
                type_preference=0.07,
            ),
        ),
        (
            "urgency_heavy",
            ProfileWeights(
                topic_fit=0.25,
                eligibility_match=0.15,
                deadline_urgency=0.35,
                effort_fit=0.10,
                value=0.08,
                type_preference=0.07,
            ),
        ),
        (
            "feasibility",
            ProfileWeights(
                topic_fit=0.35,
                eligibility_match=0.22,
                deadline_urgency=0.12,
                effort_fit=0.18,
                value=0.05,
                type_preference=0.08,
            ),
        ),
    ]
    half_lives = [14.0, 21.0, 35.0]

    best_dev_ndcg = -1.0
    best_preset_name = "balanced"
    best_weights = weight_presets[0][1]
    best_half_life = 21.0
    dev_grid_results: list[dict[str, Any]] = []

    for pname, weights in weight_presets:
        for hl in half_lives:
            cfg = RankingConfig(urgency_half_life_days=hl)
            ndcgs: list[float] = []
            for prof in dev_profiles:
                p_copy = prof.model_copy(update={"weights": weights})
                cands = [opp_by_id[oid] for oid in labels[prof.id]]
                ranked = rank_opportunities(cands, p_copy, clock=clock, config=cfg, include_ineligible=True)
                rels = [labels[prof.id][r.opportunity.id] for r in ranked]
                ndcgs.append(ndcg_at_k(rels, 10))
            mean_ndcg = round(float(np.mean(ndcgs)), 4)
            dev_grid_results.append({"preset": pname, "half_life_days": hl, "dev_ndcg@10": mean_ndcg})
            if mean_ndcg > best_dev_ndcg:
                best_dev_ndcg = mean_ndcg
                best_preset_name = pname
                best_weights = weights
                best_half_life = hl

    frozen_cfg = RankingConfig(urgency_half_life_days=best_half_life)

    def _eval_split(method_name: str, weights_override: ProfileWeights | None = None) -> dict[str, Any]:
        ndcg_list: list[float] = []
        p5_list: list[float] = []
        orders: dict[int, list[int]] = {}
        for prof in test_profiles:
            cands = [opp_by_id[oid] for oid in labels[prof.id]]
            if method_name == "opptracker_tuned":
                p_copy = prof.model_copy(update={"weights": weights_override or best_weights})
                ranked = rank_opportunities(cands, p_copy, clock=clock, config=frozen_cfg, include_ineligible=True)
                order = [r.opportunity.id for r in ranked]
            else:
                order = _baseline_order(cands, prof, method_name, seed)
            orders[prof.id] = order
            rels = [labels[prof.id][oid] for oid in order]
            ndcg_list.append(ndcg_at_k(rels, 10))
            p5_list.append(precision_at_k(rels, 5))
        return {
            "ndcg@10_mean": round(float(np.mean(ndcg_list)), 4),
            "ndcg@10_ci95": _bootstrap_ci(ndcg_list, seed=seed),
            "precision@5_mean": round(float(np.mean(p5_list)), 4),
            "precision@5_ci95": _bootstrap_ci(p5_list, seed=seed),
            "per_profile_ndcg@10": ndcg_list,
            "per_profile_precision@5": p5_list,
            "orders": orders,
        }

    methods = ["opptracker_tuned", "keyword_overlap", "soonest_deadline", "highest_value", "random"]
    test_results = {m: _eval_split(m) for m in methods}
    best_baseline = max(
        ["keyword_overlap", "soonest_deadline", "highest_value", "random"],
        key=lambda m: test_results[m]["ndcg@10_mean"],
    )
    paired_ndcg_diffs = [
        a - b
        for a, b in zip(
            test_results["opptracker_tuned"]["per_profile_ndcg@10"],
            test_results[best_baseline]["per_profile_ndcg@10"],
            strict=True,
        )
    ]
    paired_p5_diffs = [
        a - b
        for a, b in zip(
            test_results["opptracker_tuned"]["per_profile_precision@5"],
            test_results[best_baseline]["per_profile_precision@5"],
            strict=True,
        )
    ]

    # Weight sensitivity (+/-25% one-at-a-time Kendall tau vs nominal)
    nom_orders = test_results["opptracker_tuned"]["orders"]
    sensitivity: list[dict[str, Any]] = []
    for field in ("topic_fit", "eligibility_match", "deadline_urgency", "effort_fit", "value", "type_preference"):
        for factor, tag in ((0.75, "-25%"), (1.25, "+25%")):
            perturbed = best_weights.model_copy(update={field: getattr(best_weights, field) * factor})
            pert_res = _eval_split("opptracker_tuned", weights_override=perturbed)
            taus = [
                kendall_tau(nom_orders[p.id], pert_res["orders"][p.id])
                for p in test_profiles
            ]
            sensitivity.append(
                {
                    "weight": field,
                    "perturbation": tag,
                    "mean_kendall_tau": round(float(np.mean(taus)), 4),
                    "ndcg@10_mean": pert_res["ndcg@10_mean"],
                }
            )

    # Criterion ablation (drop each criterion)
    nom_ndcg = test_results["opptracker_tuned"]["ndcg@10_mean"]
    ablation: list[dict[str, Any]] = []
    for field in ("topic_fit", "eligibility_match", "deadline_urgency", "effort_fit", "value", "type_preference"):
        ablated_w = best_weights.model_copy(update={field: 0.0})
        abl_res = _eval_split("opptracker_tuned", weights_override=ablated_w)
        ablation.append(
            {
                "dropped_criterion": field,
                "ndcg@10_mean": abl_res["ndcg@10_mean"],
                "delta_ndcg@10": round(abl_res["ndcg@10_mean"] - nom_ndcg, 4),
            }
        )

    summary_methods = {
        m: {k: v for k, v in res.items() if k not in ("orders", "per_profile_ndcg@10", "per_profile_precision@5")}
        for m, res in test_results.items()
    }
    return {
        "label": EVAL_LABEL,
        "manifest_sha256": manifest_sha,
        "corpus_size": len(opps),
        "dev_profiles": len(dev_profiles),
        "test_profiles": len(test_profiles),
        "dev_tuning": {
            "selected_preset": best_preset_name,
            "selected_half_life_days": best_half_life,
            "selected_weights": best_weights.model_dump(),
            "best_dev_ndcg@10": best_dev_ndcg,
            "grid": dev_grid_results,
        },
        "test_comparison": summary_methods,
        "best_baseline": best_baseline,
        "paired_diff_vs_best_baseline": {
            "ndcg@10_diff_mean": round(float(np.mean(paired_ndcg_diffs)), 4),
            "ndcg@10_diff_ci95": _bootstrap_ci(paired_ndcg_diffs, seed=seed),
            "precision@5_diff_mean": round(float(np.mean(paired_p5_diffs)), 4),
            "precision@5_diff_ci95": _bootstrap_ci(paired_p5_diffs, seed=seed),
        },
        "weight_sensitivity": sensitivity,
        "criterion_ablation": ablation,
    }
