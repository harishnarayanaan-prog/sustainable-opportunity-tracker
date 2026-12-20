# Pre-Registered Ranking Evaluation Protocol

> **Label**: All numbers produced under this protocol are **synthetic corpus; author-written relevance labels; small sample; not real user preference**. Because the author wrote both the rubric-based relevance labels and the ranking function, this evaluation measures consistency with the documented rubric rather than real student preference.

## 1. Synthetic Corpus & Profiles

- **Corpus**: `420` synthetic sustainability opportunities (`seed=2026`, fixed evaluation clock `2026-06-01T12:00:00Z`) spanning 6 types (`grant`, `fellowship`, `internship`, `competition`, `event`, `scholarship`), 12 sustainability topics, 4 regions, 4 eligibility stages, and illustrative USD-equivalent award values.
- **Profiles**: `20` synthetic student profiles split strictly by profile:
  - **DEV split**: Profiles `1..8` (`8` profiles)
  - **Locked TEST split**: Profiles `9..20` (`12` profiles, evaluated **once** after freezing DEV-selected weights/curves)
- **Graded Relevance Labels (`0–3`)**: `40` candidate opportunities per profile (`800` profile-opportunity pairs total) scored with a documented rubric combining eligibility/region/expiry gate, weighted topic overlap, effort feasibility, type preference, and deadline urgency.

## 2. Pre-Registered DEV Tuning Grid

Grid over 4 weight presets (`balanced`, `topic_heavy`, `urgency_heavy`, `feasibility`) × 3 urgency half-lives (`14.0`, `21.0`, `35.0` days) = `12` configurations, selecting the configuration maximizing mean `NDCG@10` on the 8 DEV profiles.

## 3. Baselines, Confidence Intervals & Sensitivity

- **Baselines**: `keyword_overlap`, `soonest_deadline`, `highest_value`, `random`.
- **Metrics**: `NDCG@10` and `Precision@5` (relevance `>= 2`) with `1000`-resample bootstrap 95% CIs over the 12 TEST profiles, plus paired-difference 95% bootstrap CIs vs the best baseline.
- **Weight Sensitivity**: One-at-a-time `±25%` perturbation of all 6 criterion weights, reporting mean Kendall $\tau_a$ vs the nominal ranking.
- **Criterion Ablation**: Drop each criterion (`weight = 0.0`, renormalized) and report `Δ NDCG@10`.

## 4. Locked Manifest & Results

- **Label**: `synthetic corpus; author-written relevance labels; small sample; not real user preference`
- **Locked Manifest SHA-256**: `90df428c68c102d7ddb16290c2115dd0a321feab0d157c6698f91d69ab00c5fa` (`420` opportunities, `20` profiles, `40` labels/profile)
- **DEV Tuning (`8` profiles, 12-point grid)**: selected `feasibility` preset (`topic_fit=0.35, eligibility_match=0.22, deadline_urgency=0.12, effort_fit=0.18, value=0.05, type_preference=0.08`), `urgency_half_life_days = 35.0`, `DEV NDCG@10 = 0.9879`.

### TEST Comparison (`12` profiles, evaluated ONCE)

| Method | NDCG@10 [95% Bootstrap CI] | Precision@5 [95% Bootstrap CI] |
|---|---:|---:|
| `opptracker_tuned` | **0.9895** `[0.9816, 0.9963]` | **0.9000** `[0.8000, 0.9833]` |
| `keyword_overlap` (best baseline) | 0.2725 `[0.1623, 0.3863]` | 0.2000 `[0.1167, 0.3000]` |
| `highest_value` | 0.2653 `[0.1813, 0.3444]` | 0.1500 `[0.0667, 0.2333]` |
| `random` | 0.2412 `[0.1572, 0.3406]` | 0.1667 `[0.0833, 0.2667]` |
| `soonest_deadline` | 0.1308 `[0.0660, 0.2177]` | 0.0833 `[0.0000, 0.2000]` |

- **Paired difference vs `keyword_overlap`**: `Δ NDCG@10 = +0.7170 [0.6028, 0.8253]`, `Δ Precision@5 = +0.7000 [0.6167, 0.8000]`.
- **Weight sensitivity (`±25%`)**: Mean Kendall $\tau_a$ stays between `0.9934` (`effort_fit +25%`) and `0.9987` (`value -25%`).
- **Criterion ablation (`Δ NDCG@10`)**: `topic_fit` `-0.1323`, `effort_fit` `-0.0427`, `type_preference` `-0.0304`, `value` `+0.0010`, `deadline_urgency` `+0.0013`, `eligibility_match` `+0.0024` (hard-filter already excludes ineligible items).
