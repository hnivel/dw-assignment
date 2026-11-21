"""What-if sweep and goal-seeking over the plan LP. Pure functions: no database access."""
from dataclasses import dataclass, replace

from .solver import forecast_topup, lower_bounds, new_share_max, solve_plan


@dataclass
class PlanInputs:
    last: dict[str, float]      # L_s
    watch: dict[str, float]     # w_s
    pay: dict[str, float]       # p_s
    total: float                # T
    budget: float               # B
    psi: dict[str, float]       # lower band factor per established tier
    upper: dict[str, float]     # upper band factor per established tier
    min_share: dict[str, float]  # minimum share of T per established tier
    protected: list[tuple[str, float, float]]   # (segment, merit last month, F_i)


def new_share_from_dose(d_min: float, new_creators: int, total_m: float) -> float:
    """s_new = d_min x N_NEW / T: the share of all impressions that gives every NEW creator d_min impressions."""
    return d_min * new_creators / (total_m * 1_000_000)


def _row(inputs: PlanInputs, s_new: float, psi: dict[str, float]) -> dict:
    solution = solve_plan(inputs.last, inputs.watch, inputs.pay, inputs.total, inputs.budget, s_new, psi,
                          inputs.upper, inputs.min_share)
    feasible = solution.status == "OPTIMAL"
    change = None
    topup = None
    if feasible:
        change = {s: solution.impressions[s] / inputs.last[s] - 1
                  for s in inputs.last if inputs.last[s] > 0}
        topup = forecast_topup(solution.impressions, inputs.last, inputs.protected)
    return {
        "s_new": s_new,
        "feasible": feasible,
        "impressions": solution.impressions if feasible else None,
        "watch_time": solution.watch_time if feasible else None,
        "forecast_topup": topup,
        "change": change,
    }


def sweep(inputs: PlanInputs, s_new_values: list[float], psi_values: list[float | None]) -> list[dict]:
    """A psi value applies to every established tier; None keeps the policy's psi per tier."""
    rows = []
    for psi in psi_values:
        bands = inputs.psi if psi is None else {s: psi for s in inputs.psi}
        rows += [_row(inputs, s_new, bands) | {"psi": psi} for s_new in s_new_values]
    return rows


def common_psi(inputs: PlanInputs, s_new: float, max_watch_loss: float, tolerance: float = 1e-4) -> dict | None:
    """Largest psi, applied to every established tier, whose watch time stays within max_watch_loss of the plan
    without lower bands (psi = 0, other constraints kept). Bisection is valid because a larger psi only shrinks the
    feasible region, so feasibility and watch time cannot improve as psi grows."""
    def at(psi: float) -> dict:
        return _row(inputs, s_new, {s: psi for s in inputs.psi}) | {"psi": psi}

    reference = at(0.0)
    if not reference["feasible"]:
        return None
    psi_max = _largest(lambda psi: at(psi)["feasible"], tolerance)
    psi = _largest(lambda psi: psi <= psi_max and at(psi)["watch_time"]
                   >= (1 - max_watch_loss) * reference["watch_time"] - 1e-9, tolerance)
    best = at(psi)
    return best | {"psi_max": psi_max, "reference_watch_time": reference["watch_time"],
                   "watch_loss": 1 - best["watch_time"] / reference["watch_time"]}


def _largest(holds, tolerance: float) -> float:
    """Largest value in [0, 1] for which a monotone predicate holds, assuming it holds at 0."""
    if holds(1.0):
        return 1.0
    low, high = 0.0, 1.0
    while high - low > tolerance:
        middle = (low + high) / 2
        low, high = (middle, high) if holds(middle) else (low, middle)
    return low


def tier_status(inputs: PlanInputs, s_new: float, psi: dict[str, float], step: float = 0.05) -> dict:
    """Plan at the given psi per tier, with each tier's state (free: its lower bound does not bind; binding;
    infeasible: lower bound above upper bound or no plan) and price: the share of reference watch time lost by
    raising that tier's psi by step."""
    reference = _row(inputs, s_new, {s: 0.0 for s in inputs.psi})
    row = _row(inputs, s_new, psi)
    lower = lower_bounds(inputs.last, inputs.total, psi, inputs.min_share)
    tiers = []
    for segment in inputs.psi:
        overlap = lower[segment] > inputs.upper[segment] * inputs.last[segment] + 1e-9
        if overlap or not row["feasible"] or not reference["feasible"]:
            tiers.append({"segment": segment, "psi": psi[segment], "state": "infeasible", "price": None,
                          "change": None})
            continue
        raised = _row(inputs, s_new, psi | {segment: psi[segment] + step})
        tiers.append({
            "segment": segment, "psi": psi[segment], "change": row["change"][segment],
            "state": "binding" if row["impressions"][segment] <= lower[segment] + 1e-6 else "free",
            "price": (row["watch_time"] - raised["watch_time"]) / reference["watch_time"] if raised["feasible"] else None,
        })
    return row | {"psi": psi, "tiers": tiers, "reference_watch_time": reference["watch_time"],
                  "watch_loss": 1 - row["watch_time"] / reference["watch_time"]
                  if row["feasible"] and reference["feasible"] else None}


def budget_sweep(inputs: PlanInputs, s_new: float, budgets: list[float]) -> list[dict]:
    """Optimal watch time for each budget (in budget units) at the policy's bands."""
    return [_row(replace(inputs, budget=b), s_new, inputs.psi) | {"budget": b} for b in budgets]


def seek_s_new(inputs: PlanInputs, max_topup: float = 0.0, max_watch_loss: float | None = None,
               step: float = 0.001) -> dict | None:
    max_s_new = new_share_max(inputs.last, inputs.total, inputs.psi, inputs.min_share)
    baseline_watch = sum(inputs.watch[s] * inputs.last[s] for s in inputs.last)
    steps = int(round(max(max_s_new, 0) / step + 1e-9))
    best = None
    for k in range(steps + 1):
        s_new = round(k * step, 10)
        if s_new > max_s_new + 1e-9:
            break
        row = _row(inputs, s_new, inputs.psi)
        if not row["feasible"] or row["forecast_topup"] > max_topup + 1e-6:
            continue
        if max_watch_loss is not None and row["watch_time"] < (1 - max_watch_loss) * baseline_watch - 1e-9:
            continue
        best = row
    if best is None:
        return None
    best["s_new"] = round(best["s_new"], 6)
    return best
