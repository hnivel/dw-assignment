"""What-if sweep and goal-seeking over the plan LP. Pure functions: no database access."""
from dataclasses import dataclass

from .solver import forecast_topup, new_share_max, solve_plan


@dataclass
class PlanInputs:
    last: dict[str, float]      # L_s
    watch: dict[str, float]     # w_s
    pay: dict[str, float]       # p_s
    total: float                # T
    budget: float               # B
    protected: list[tuple[str, float, float]]   # (segment, merit last month, F_i)


def _row(inputs: PlanInputs, s_new: float, psi: float) -> dict:
    solution = solve_plan(inputs.last, inputs.watch, inputs.pay, inputs.total, inputs.budget, s_new, psi)
    feasible = solution.status == "OPTIMAL"
    change = None
    topup = None
    if feasible:
        change = {s: solution.impressions[s] / inputs.last[s] - 1
                  for s in inputs.last if inputs.last[s] > 0}
        topup = forecast_topup(solution.impressions, inputs.last, inputs.protected)
    return {
        "s_new": s_new,
        "psi": psi,
        "feasible": feasible,
        "impressions": solution.impressions if feasible else None,
        "watch_time": solution.watch_time if feasible else None,
        "forecast_topup": topup,
        "change": change,
    }


def sweep(inputs: PlanInputs, s_new_values: list[float], psi_values: list[float]) -> list[dict]:
    return [_row(inputs, s_new, psi) for psi in psi_values for s_new in s_new_values]


def seek_psi(inputs: PlanInputs, s_new: float, segment: str, min_change: float, step: float = 0.01) -> dict | None:
    steps = int(round(1.0 / step))
    for k in range(steps + 1):
        psi = round(k * step, 10)
        row = _row(inputs, s_new, psi)
        if row["feasible"] and row["change"][segment] >= min_change - 1e-9:
            return row
    return None


def seek_s_new(inputs: PlanInputs, psi: float, max_topup: float = 0.0, max_watch_loss: float | None = None,
               step: float = 0.001) -> dict | None:
    max_s_new = new_share_max(inputs.last, inputs.total, psi)
    baseline_watch = sum(inputs.watch[s] * inputs.last[s] for s in inputs.last)
    steps = int(round(max_s_new / step + 1e-9))
    best = None
    for k in range(steps + 1):
        s_new = round(k * step, 10)
        if s_new > max_s_new + 1e-9:
            break
        row = _row(inputs, s_new, psi)
        if not row["feasible"] or row["forecast_topup"] > max_topup + 1e-6:
            continue
        if max_watch_loss is not None and row["watch_time"] < (1 - max_watch_loss) * baseline_watch - 1e-9:
            continue
        best = row
    if best is None:
        return None
    best["s_new"] = round(best["s_new"], 6)
    return best
