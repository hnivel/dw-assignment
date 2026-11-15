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
    psi: dict[str, float]       # lower band factor per established tier
    upper: dict[str, float]     # upper band factor per established tier
    min_share: dict[str, float]  # minimum share of T per established tier
    protected: list[tuple[str, float, float]]   # (segment, merit last month, F_i)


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


def seek_psi(inputs: PlanInputs, s_new: float, segment: str, max_watch_loss: float, step: float = 0.01) -> dict | None:
    """Largest psi of one tier whose watch time stays within max_watch_loss of the plan with that tier's psi at 0;
    the other tiers keep the policy's psi."""
    reference = _row(inputs, s_new, inputs.psi | {segment: 0.0}) | {"psi": 0.0}
    if not reference["feasible"]:
        return None
    best = reference
    # Watch time cannot rise with psi, because a larger psi only shrinks the feasible region.
    for k in range(1, int(round(1.0 / step)) + 1):
        psi = round(k * step, 10)
        row = _row(inputs, s_new, inputs.psi | {segment: psi}) | {"psi": psi}
        if not row["feasible"] or row["watch_time"] < (1 - max_watch_loss) * reference["watch_time"] - 1e-9:
            break
        best = row
    return best | {"segment": segment, "reference_watch_time": reference["watch_time"],
                   "watch_loss": 1 - best["watch_time"] / reference["watch_time"]}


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
