"""What-if sweep and goal-seeking over the plan LP (slide 10)."""
import pytest

from app.modeling import (PayInputs, PlanInputs, budget_sweep, max_rate_cut, new_share_from_dose, pay_kpis,
                          seek_budget_for_rate_cut, seek_floor_ratio, sweep)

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


def test_budget_sweep_slope_then_flat():
    rows = budget_sweep(INPUTS, s_new=0.10, budgets=[45, 45.6, 48])
    assert [r["watch_time"] for r in rows] == pytest.approx([54.0, 54.6, 54.6])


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


# Slide 8: A (Tier 1, protected, last pay 30 mVND) EDU 1.5 M and GENERAL 1.2 M views; B ENT 2.0 M; C ENT 0.4 M, EDU 0.5 M.
PAY = PayInputs(
    views={"ENT": 2_400_000, "EDU": 2_000_000, "GENERAL": 1_200_000},
    protected={"A": ({"EDU": 1_500_000, "GENERAL": 1_200_000}, 27_000_000, 0)},
    adjustment_total=0,
    rates_prev={"ENT": 10_000, "EDU": 12_000, "GENERAL": 10_000},
    budget=48_000_000,
    floor_ratio=0.9,
    category_rules=[{"category": "EDU", "reference": "GENERAL", "ratio": 1.2}], rate_min=5_000, topup_tolerance=0.01,
)


def test_max_rate_cut_ignores_increases():
    assert max_rate_cut({"ENT": 6_500, "EDU": 13_000}, {"ENT": 10_000, "EDU": 12_000}) == pytest.approx(0.35)
    assert max_rate_cut({"ENT": 11_000}, {"ENT": 10_000}) == 0


@pytest.mark.parametrize("max_topup, ratio", [(0, 0.7778), (6_000_000, 0.8111)])
def test_seek_floor_ratio_within_topup_limit(max_topup, ratio):
    # At B = 40 mVND, A can earn at most 23.33 mVND on views; each VND of top-up adds 1/6 VND of room.
    row = seek_floor_ratio(PayInputs(**(PAY.__dict__ | {"budget": 40_000_000})), max_topup)
    assert row["floor_ratio"] == pytest.approx(ratio, abs=0.002)
    assert row["topup_vnd"] <= max_topup + 1


def test_seek_budget_for_rate_cut_slide_8():
    # Cutting every rate by at most 10% costs 0.9 x 60 = 54 mVND.
    row = seek_budget_for_rate_cut(PAY, max_cut=0.10)
    assert row["budget_vnd"] == pytest.approx(54_000_000, rel=1e-3)
    assert row["max_rate_cut"] <= 0.10 + 1e-6


def test_pay_kpis_follow_q4():
    kpis = pay_kpis(pay={"A": 27_000_000, "B": 20_000_000, "C": 0}, floors={"A": 27_000_000.4, "B": 21_000_000},
                    topups={"A": 3_000_000, "B": 0}, rates={"ENT": 9_000, "EDU": 11_000, "GENERAL": 10_000, "TECH": 11_500},
                    rates_prev={"ENT": 10_000, "EDU": 12_000, "GENERAL": 0, "TECH": 10_000}, budget=50_000_000,
                    category_rules=[{"category": "EDU", "reference": "GENERAL", "ratio": 1.2},
                                    {"category": "TECH", "reference": "ENT", "ratio": 1.1}])
    assert kpis == pytest.approx({
        "budget_accuracy": 0.94, "merit_share": 1 - 3 / 47, "floor_violations": 1, "protected_creators": 2,
        "creators_paid": 2, "category_rules_broken": 1, "max_rpm_change": 0.15, "max_rate_cut": 0.1,
        "max_rate_rise": 0.15, "total_topup_vnd": 3_000_000, "creators_topped_up": 1})
