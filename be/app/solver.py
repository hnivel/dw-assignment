"""Linear programs of the DSS. Pure functions: no database access."""
import math
from dataclasses import dataclass

import numpy as np
from scipy.optimize import linprog

CATEGORIES = ["EDU", "TECH", "MUSIC", "ENT", "GENERAL"]


@dataclass
class PayoutSolution:
    status: str                      # OPTIMAL or INFEASIBLE
    rpm: dict[str, float]
    topup: dict[str, float]          # creator_id -> t_i
    stage1_topup: float = 0.0
    max_rpm_change: float = 0.0


def solve_payout(
    weighted_by_category: dict[str, float],
    protected: dict[str, tuple[dict[str, float], float]],
    rpm_prev: dict[str, float],
    distributable: float,
    edu_multiplier: float,
    rpm_min: float,
    topup_tolerance: float,
) -> PayoutSolution:
    """Two-stage LP: (1) minimize total top-up; (2) among near-optimal plans, keep RPM closest to last month.

    weighted_by_category: W_c, weighted thousand views of eligible creators per category.
    protected: creator_id -> ({category: W_ic}, floor F_i).
    """
    cats = [c for c in CATEGORIES if c in weighted_by_category or c in rpm_prev]
    ids = list(protected)
    n_r, n_t = len(cats), len(ids)

    a_eq = [[weighted_by_category.get(c, 0.0) for c in cats] + [1.0] * n_t]
    b_eq = [distributable]
    a_ub, b_ub = [], []
    for k, creator in enumerate(ids):
        views, floor = protected[creator]
        row = [-views.get(c, 0.0) for c in cats] + [0.0] * n_t
        row[n_r + k] = -1.0
        a_ub.append(row)
        b_ub.append(-floor)
    if "EDU" in cats and "GENERAL" in cats:
        row = [0.0] * (n_r + n_t)
        row[cats.index("EDU")] = -1.0
        row[cats.index("GENERAL")] = edu_multiplier
        a_ub.append(row)
        b_ub.append(0.0)
    bounds = [(rpm_min, None)] * n_r + [(0, None)] * n_t

    stage1 = linprog([0.0] * n_r + [1.0] * n_t, A_ub=a_ub or None, b_ub=b_ub or None,
                     A_eq=a_eq, b_eq=b_eq, bounds=bounds, method="highs")
    if stage1.status != 0:
        return PayoutSolution("INFEASIBLE", {}, {})
    best_topup = float(stage1.fun)

    # Stage 2 adds z = largest relative RPM change: |r_c - r_prev_c| <= z * r_prev_c.
    a2 = [row + [0.0] for row in a_ub]
    b2 = list(b_ub)
    a2.append([0.0] * n_r + [1.0] * n_t + [0.0])
    b2.append(best_topup * (1 + topup_tolerance) + 1e-6 * max(best_topup, 1.0))
    for j, c in enumerate(cats):
        prev = rpm_prev.get(c) or 0.0
        if prev <= 0:
            continue
        up = [0.0] * (n_r + n_t + 1)
        up[j], up[-1] = 1.0, -prev
        a2.append(up)
        b2.append(prev)
        down = [0.0] * (n_r + n_t + 1)
        down[j], down[-1] = -1.0, -prev
        a2.append(down)
        b2.append(-prev)
    # Tiny cost on top-ups stops the solver from spending the stage-1 tolerance for nothing.
    stage2 = linprog([0.0] * n_r + [1e-12] * n_t + [1.0], A_ub=a2, b_ub=b2,
                     A_eq=[row + [0.0] for row in a_eq], b_eq=b_eq,
                     bounds=bounds + [(0, None)], method="highs")
    x = stage2.x if stage2.status == 0 else np.append(stage1.x, 0.0)
    return PayoutSolution(
        status="OPTIMAL",
        rpm={c: float(x[j]) for j, c in enumerate(cats)},
        topup={creator: float(x[n_r + k]) for k, creator in enumerate(ids) if x[n_r + k] > 1e-6},
        stage1_topup=best_topup,
        max_rpm_change=float(x[-1]) if stage2.status == 0 else 0.0,
    )


def largest_remainder(amounts: dict[str, float], target: int) -> dict[str, int]:
    """Round to whole VND so the rounded amounts sum to target, giving leftover VND to the largest fractions."""
    floors = {k: math.floor(v) for k, v in amounts.items()}
    leftover = target - sum(floors.values())
    by_fraction = sorted(amounts, key=lambda k: amounts[k] - floors[k], reverse=True)
    for k in by_fraction[:max(leftover, 0)]:
        floors[k] += 1
    return floors


@dataclass
class ExposureSolution:
    status: str
    planned_k: dict[str, float]
    objective: float = 0.0


def solve_exposure(baseline_k: dict[str, float], watch_per_k: dict[str, float], payout_per_k: dict[str, float],
                   s_new: float, psi: float, lambda_max: float, distributable: float) -> ExposureSolution:
    """Max total watch time over impressions per segment (X1-X4 of spec v2, section 4.3)."""
    segs = list(baseline_k)
    total = sum(baseline_k.values())
    bounds = [(0, None) if g == "NEW" else (psi * baseline_k[g], lambda_max * baseline_k[g]) for g in segs]
    a_ub = [[payout_per_k[g] for g in segs]]
    b_ub = [distributable]
    if "NEW" in segs:
        a_ub.append([-1.0 if g == "NEW" else 0.0 for g in segs])
        b_ub.append(-s_new * total)
    res = linprog([-watch_per_k[g] for g in segs], A_ub=a_ub, b_ub=b_ub,
                  A_eq=[[1.0] * len(segs)], b_eq=[total], bounds=bounds, method="highs")
    if res.status != 0:
        return ExposureSolution("INFEASIBLE", {})
    return ExposureSolution("OPTIMAL", {g: float(v) for g, v in zip(segs, res.x)}, float(-res.fun))
