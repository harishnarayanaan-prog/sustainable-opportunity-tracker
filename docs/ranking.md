# Explainable Ranking Formula & Curves

For an eligible, non-expired opportunity $o$ and student profile $p$ at clock time $t$:

$$\text{Score}(o, p, t) = \sum_{c \in \mathcal{C}} \tilde{w}_c \cdot r_c(o, p, t) \in [0, 1], \quad \sum_{c \in \mathcal{C}} \tilde{w}_c = 1.$$

1. **`topic_fit`**: Weighted tag overlap $\min\left(1, \frac{\sum_{k \in I_p \cap T_o} w_k}{\sum_{k \in I_p} w_k}\right)$.
2. **`eligibility_match`**: Hard-filters out mismatched career stages or non-matching non-global regions (`eligible=False`, `total_score=0.0`). Soft score combines stage (`1.0` exact, `0.85` `"all"`) × region (`1.0` exact, `0.85` `"global"`).
3. **`deadline_urgency`**: Excluded if `deadline < now`. Rolling deadlines receive neutral `0.50`. Concrete deadlines use $\exp(-\Delta\text{days} / H)$ where half-life $H$ is tuned on DEV.
4. **`effort_fit`**: Compares `effort_hours_estimate` against $B = 2 \times \text{weekly\_available\_hours}$: `1.0` if $\le B$, else $\exp(-(E - B) / B)$.
5. **`value`**: Log-scaled illustrative USD equivalent: $\min\left(1, \frac{\ln(1 + V_{\text{USD}})}{\ln(1 + 100{,}000)}\right)$.
6. **`type_preference`**: `1.0` if $o.\text{type} \in p.\text{preferred\_types}$, else `0.25`.

## Limitations
- Weights and curves are heuristic and tuned on synthetic author-labelled data, not real user clicks or outcomes.
- Illustrative FX rates in `normalize.py` are fixed offline constants, not live market exchange rates.
