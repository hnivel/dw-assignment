"""What-if sweep and goal-seeking over the plan LP (slide 10)."""
import pytest

from app.modeling import (PlanInputs, budget_sweep, common_psi, new_share_from_dose, seek_s_new, sweep,
                          tier_status)

INPUTS = PlanInputs(
    last={"T1": 6.0, "T2": 3.0, "NEW": 1.0},
    watch={"T1": 6, "T2": 5, "NEW": 3},
    pay={"T1": 5, "T2": 4, "NEW": 3},
    total=10,
    budget=45,
    psi={"T1": 0.8, "T2": 0.8},
    upper={"T1": 1.2, "T2": 1.2},
    min_share={"T1": 0.0, "T2": 0.0},
    protected=[("T1", 30.0, 27.0)],
)


@pytest.mark.parametrize("max_loss, expected", [(0.005, 0.756), (0.01, 0.845), (0.015, 0.934)])
def test_common_psi_matches_spec_example(max_loss, expected):
    row = common_psi(INPUTS, s_new=0.15, max_watch_loss=max_loss)
    assert row["reference_watch_time"] == pytest.approx(53.5)
    assert row["psi"] == pytest.approx(expected, abs=0.001)
    assert row["psi_max"] == pytest.approx(0.944, abs=0.001)
    assert row["watch_loss"] <= max_loss + 1e-9


def test_tier_status_marks_binding_tier_and_its_price():
    status = tier_status(INPUTS, s_new=0.15, psi={"T1": 0.8, "T2": 0.8})
    tiers = {t["segment"]: t for t in status["tiers"]}
    assert tiers["T2"]["state"] == "binding"
    assert tiers["T2"]["price"] == pytest.approx(0.15 / 53.5)
    assert tiers["T1"]["state"] == "free"
    assert tiers["T1"]["price"] == pytest.approx(0)


def test_tier_status_flags_overlapping_bounds():
    inputs = PlanInputs(**(INPUTS.__dict__ | {"min_share": {"T1": 0.0, "T2": 0.40}}))
    tiers = {t["segment"]: t for t in tier_status(inputs, s_new=0.10, psi={"T1": 0.8, "T2": 0.8})["tiers"]}
    assert tiers["T2"]["state"] == "infeasible"


def test_budget_sweep_slope_then_flat():
    rows = budget_sweep(INPUTS, s_new=0.10, budgets=[45, 45.6, 48])
    assert [r["watch_time"] for r in rows] == pytest.approx([54.0, 54.6, 54.6])


def test_seek_s_new_stops_at_topup_boundary():
    row = seek_s_new(INPUTS)
    assert row is not None
    assert row["s_new"] == pytest.approx(0.22)


def test_seek_s_new_with_topup_budget():
    row = seek_s_new(INPUTS, max_topup=1.5)
    assert row is not None
    assert row["s_new"] == pytest.approx(0.25)


def test_sweep_matches_slide_10_example():
    rows = sweep(INPUTS, [0.10, 0.15, 0.20, 0.25, 0.30], [0.8])
    assert len(rows) == 5
    watch_times = [row["watch_time"] for row in rows[:4]]
    assert watch_times == pytest.approx([54.0, 53.1, 51.6, 50.1])
    assert rows[4]["feasible"] is False
    assert rows[4]["impressions"] is None
    topups = [row["forecast_topup"] for row in rows]
    assert topups[:4] == pytest.approx([0, 0, 0, 1.5])
    assert topups[4] is None


def test_sweep_band_effect_halves_tier2_loss():
    rows = sweep(INPUTS, [0.15], [0.8, 0.9])
    assert len(rows) == 2
    assert rows[0]["change"]["T2"] == pytest.approx(-0.20)
    assert rows[1]["change"]["T2"] == pytest.approx(-0.10)


def test_sweep_none_uses_policy_psi_per_tier():
    inputs = PlanInputs(**(INPUTS.__dict__ | {"psi": {"T1": 0.8, "T2": 0.9}}))
    rows = sweep(inputs, [0.15], [None, 0.8])
    assert rows[0]["psi"] is None and rows[0]["change"]["T2"] == pytest.approx(-0.10)
    assert rows[1]["change"]["T2"] == pytest.approx(-0.20)


def test_new_share_from_dose_scales_with_new_creators():
    assert new_share_from_dose(d_min=500_000, new_creators=341, total_m=1664.3) == pytest.approx(0.10245, abs=1e-5)
    assert new_share_from_dose(d_min=500_000, new_creators=0, total_m=1664.3) == 0
