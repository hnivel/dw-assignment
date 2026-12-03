"""What-if sweep over the plan LP and goal-seeking over the pay LP. Pure functions: no database access."""
from dataclasses import dataclass, replace

from .solver import PaySolution, forecast_topup, solve_pay, solve_plan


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
        topup = forecast_topup(solution.impressions, inputs.last, inputs.protected, inputs.total)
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


def _largest(holds, tolerance: float) -> float:
    """Largest value in [0, 1] for which a monotone predicate holds, assuming it holds at 0."""
    if holds(1.0):
        return 1.0
    low, high = 0.0, 1.0
    while high - low > tolerance:
        middle = (low + high) / 2
        low, high = (middle, high) if holds(middle) else (low, middle)
    return low


def budget_sweep(inputs: PlanInputs, s_new: float, budgets: list[float]) -> list[dict]:
    """Optimal watch time for each budget (in budget units) at the policy's bands."""
    return [_row(replace(inputs, budget=b), s_new, inputs.psi) | {"budget": b} for b in budgets]


@dataclass
class PayInputs:
    views: dict[str, float]                                   # V_c, weighted views per category
    protected: dict[str, tuple[dict[str, float], float, float]]  # creator -> (views per category, F_i, a_i)
    adjustment_total: float                                   # sum of a_i
    rates_prev: dict[str, float]                              # q_c
    budget: float                                             # B_t in VND
    floor_ratio: float                                        # ratio behind the floors F_i
    category_rules: list[dict]                                # r_category >= ratio x r_reference
    rate_min: float
    topup_tolerance: float


def _pay(inputs: PayInputs, budget: float, floor_ratio: float) -> PaySolution:
    scale = floor_ratio / inputs.floor_ratio
    protected = {i: (views, floor * scale, adjustment) for i, (views, floor, adjustment) in inputs.protected.items()}
    return solve_pay(inputs.views, protected, inputs.adjustment_total, inputs.rates_prev, budget,
                     inputs.category_rules, inputs.rate_min, inputs.topup_tolerance)


def max_rate_cut(rates: dict[str, float], rates_prev: dict[str, float]) -> float:
    """Largest relative decrease of a category rate against last month; increases count as no cut."""
    return max([0.0] + [(q - rates[c]) / q for c, q in rates_prev.items() if c in rates and q > 0])


def _summary(inputs: PayInputs, solution: PaySolution) -> dict:
    return {"topup_vnd": solution.topup_best, "max_rate_cut": max_rate_cut(solution.rates, inputs.rates_prev),
            "rates": solution.rates}


def seek_floor_ratio(inputs: PayInputs, max_topup: float) -> dict | None:
    """Largest floor ratio whose minimal top-up stays within max_topup. A lower floor never needs more top-up, so
    the answer is found by bisection."""
    def holds(ratio: float) -> bool:
        solution = _pay(inputs, inputs.budget, ratio)
        return solution.status == "OPTIMAL" and solution.topup_best <= max_topup + 1

    if not holds(0.0):
        return None
    ratio = _largest(holds, 1e-4)
    return _summary(inputs, _pay(inputs, inputs.budget, ratio)) | {"floor_ratio": ratio}


def seek_budget_for_rate_cut(inputs: PayInputs, max_cut: float) -> dict | None:
    """Smallest budget, up to twice the current one, for which no category rate falls by more than max_cut. A larger
    budget lets the rates stay closer to last month, so the answer is found by bisection."""
    def holds(budget: float) -> bool:
        solution = _pay(inputs, budget, inputs.floor_ratio)
        return solution.status == "OPTIMAL" and max_rate_cut(solution.rates, inputs.rates_prev) <= max_cut + 1e-9

    low, high = 0.0, 2 * inputs.budget
    if not holds(high):
        return None
    while high - low > inputs.budget * 1e-4:
        middle = (low + high) / 2
        low, high = (low, middle) if holds(middle) else (middle, high)
    return _summary(inputs, _pay(inputs, high, inputs.floor_ratio)) | {"budget_vnd": high}


def pay_kpis(pay: dict[str, int], floors: dict[str, float], topups: dict[str, float], rates: dict[str, float],
             rates_prev: dict[str, float], budget: float, category_rules: list[dict]) -> dict:
    """The KPIs of Q4 for one pay solution; floors are compared at the VND, as stored in dss_run_creator_payout."""
    total, total_topup = sum(pay.values()), sum(topups.values())
    return {
        "budget_accuracy": total / budget,
        "merit_share": 1 - total_topup / total,
        "floor_violations": sum(1 for i, floor in floors.items() if pay.get(i, 0) < round(floor)),
        "protected_creators": len(floors),
        "creators_paid": sum(1 for p in pay.values() if p > 0),
        "category_rules_broken": sum(1 for r in category_rules if r["category"] in rates and r["reference"] in rates
                                     and rates[r["category"]] < float(r["ratio"]) * rates[r["reference"]] - 0.01),
        "max_rpm_change": max((abs(rates[c] / q - 1) for c, q in rates_prev.items() if q > 0 and c in rates), default=0.0),
        "max_rate_cut": max_rate_cut(rates, rates_prev),
        "max_rate_rise": max([0.0] + [rates[c] / q - 1 for c, q in rates_prev.items() if q > 0 and c in rates]),
        "total_topup_vnd": total_topup,
        "creators_topped_up": sum(1 for u in topups.values() if u > 0),
    }
