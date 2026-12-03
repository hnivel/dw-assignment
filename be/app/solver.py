"""Linear programs of the DSS. Pure functions: no database access."""
import math
from dataclasses import dataclass

import numpy as np
from scipy.optimize import linprog

CATEGORIES = ["EDU", "TECH", "MUSIC", "ENT", "GENERAL"]


@dataclass
class PaySolution:
    status: str                    # OPTIMAL or INFEASIBLE
    rates: dict[str, float]        # r_c
    topups: dict[str, float]       # u_i (only creators with u_i > 1e-6)
    topup_best: float = 0.0        # U*
    delta: float = 0.0             # largest relative change vs q_c


def solve_pay(
    views_by_category: dict[str, float],
    protected: dict[str, tuple[dict[str, float], float, float]],
    adjustment_total: float,
    rates_prev: dict[str, float],
    budget: float,
    category_rules: list[dict],
    rate_min: float,
    topup_tolerance: float,
) -> PaySolution:
    """Pay LP (slide 7). Decisions r_c (RPM per category) and u_i (top-up per protected creator i).

    views_by_category: V_c = sum_i v_ic over all paid creators, raw weighted views.
    protected: i -> ({c: v_ic}, F_i, a_i).
    adjustment_total: sum_i a_i over all paid creators (protected or not).
    category_rules: business priorities r_category >= ratio x r_reference; a rule on an absent category is skipped.
    """
    cats = [c for c in CATEGORIES if c in views_by_category or c in rates_prev]
    cats += [c for c in views_by_category if c not in cats]
    cats += [c for c in rates_prev if c not in cats]
    ids = list(protected)
    n_r, n_t = len(cats), len(ids)

    # Sigma_c r_c V_c / 1000 + Sigma_i u_i + Sigma_i a_i = B.
    a_eq = [[views_by_category.get(c, 0.0) / 1000 for c in cats] + [1.0] * n_t]
    b_eq = [budget - adjustment_total]
    a_ub, b_ub = [], []
    for k, creator in enumerate(ids):
        views, floor, adjustment = protected[creator]
        row = [-v / 1000 for v in (views.get(c, 0.0) for c in cats)] + [0.0] * n_t
        row[n_r + k] = -1.0
        a_ub.append(row)
        b_ub.append(adjustment - floor)
    for rule in category_rules:
        if rule["category"] not in cats or rule["reference"] not in cats:
            continue
        row = [0.0] * (n_r + n_t)
        row[cats.index(rule["category"])] = -1.0
        row[cats.index(rule["reference"])] = float(rule["ratio"])
        a_ub.append(row)
        b_ub.append(0.0)
    bounds = [(rate_min, None)] * n_r + [(0, None)] * n_t

    stage1 = linprog([0.0] * n_r + [1.0] * n_t, A_ub=a_ub or None, b_ub=b_ub or None,
                     A_eq=a_eq, b_eq=b_eq, bounds=bounds, method="highs")
    if stage1.status != 0:
        return PaySolution("INFEASIBLE", {}, {})
    topup_best = float(stage1.fun)

    # Stage 2 adds delta = largest relative rate change: |r_c - q_c| <= delta * q_c.
    a2 = [row + [0.0] for row in a_ub]
    b2 = list(b_ub)
    a2.append([0.0] * n_r + [1.0] * n_t + [0.0])
    b2.append(topup_best * (1 + topup_tolerance) + 1e-6 * max(topup_best, 1.0))
    for j, c in enumerate(cats):
        prev = rates_prev.get(c) or 0.0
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
    return PaySolution(
        status="OPTIMAL",
        rates={c: float(x[j]) for j, c in enumerate(cats)},
        topups={creator: float(x[n_r + k]) for k, creator in enumerate(ids) if x[n_r + k] > 1e-6},
        topup_best=topup_best,
        delta=float(x[-1]) if stage2.status == 0 else 0.0,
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
class PlanSolution:
    status: str                    # OPTIMAL or INFEASIBLE
    impressions: dict[str, float]  # x_s
    watch_time: float = 0.0        # Sigma_s w_s x_s


def solve_plan(last: dict[str, float], watch: dict[str, float], pay: dict[str, float],
               total: float, budget: float, s_new: float, psi: dict[str, float], upper: dict[str, float],
               min_share: dict[str, float]) -> PlanSolution:
    """Plan LP (slide 9). Decision x_s, impressions per segment s.

    last: L_s, watch: w_s, pay: p_s, total: T, budget: B, s_new: minimum NEW share. The budget prices x_s
    at p_s * Sigma L / T, the rates the Pay LP will need to spend B on capacity T. Per established tier s:
    psi: lower band factor, upper: upper band factor, min_share: minimum share sigma_s of T.
    """
    segs = list(last)
    lower = lower_bounds(last, total, psi, min_share)
    if any(lower[s] > upper[s] * last[s] + 1e-9 for s in lower):
        return PlanSolution("INFEASIBLE", {})
    bounds = [(0, None) if s == "NEW" else (lower[s], upper[s] * last[s]) for s in segs]
    scale = rate_scale(last, total)
    a_ub = [[pay[s] * scale for s in segs]]
    b_ub = [budget]
    if "NEW" in segs:
        a_ub.append([-1.0 if s == "NEW" else 0.0 for s in segs])
        b_ub.append(-s_new * total)
    res = linprog([-watch[s] for s in segs], A_ub=a_ub, b_ub=b_ub,
                  A_eq=[[1.0] * len(segs)], b_eq=[total], bounds=bounds, method="highs")
    if res.status != 0:
        return PlanSolution("INFEASIBLE", {})
    return PlanSolution("OPTIMAL", {s: float(v) for s, v in zip(segs, res.x)}, float(-res.fun))


def rate_scale(last: dict[str, float], total: float) -> float:
    """Factor Sigma_s L_s / T by which the Pay LP lowers last month's rates when the capacity T grows."""
    return sum(last.values()) / total


def lower_bounds(last: dict[str, float], total: float, psi: dict[str, float],
                 min_share: dict[str, float]) -> dict[str, float]:
    """Lower bound per established tier: max(psi_s L_s, sigma_s T)."""
    return {s: max(psi[s] * v, min_share[s] * total) for s, v in last.items() if s != "NEW"}


def new_share_max(last: dict[str, float], total: float, psi: dict[str, float], min_share: dict[str, float]) -> float:
    """Hard limit s_new_max = 1 - Sigma_s max(psi_s L_s, sigma_s T) / T (slide 9, with tier share floors)."""
    return 1 - sum(lower_bounds(last, total, psi, min_share).values()) / total


def forecast_topup(impressions: dict[str, float], last: dict[str, float],
                   protected: list[tuple[str, float, float]], total: float | None = None) -> float:
    """Forecast top-up: Sigma max(0, F - merit_last * x_s / L_s * Sigma L / T), at the rates scaled for capacity T."""
    scale = rate_scale(last, total) if total else 1.0
    topup = 0.0
    for segment, merit_last, floor in protected:
        forecast_merit = merit_last * impressions[segment] / last[segment] * scale
        topup += max(0.0, floor - forecast_merit)
    return topup
