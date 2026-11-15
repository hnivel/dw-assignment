"""What-if sweep and goal-seeking over the plan LP (slide 10)."""
import pytest

from app.modeling import PlanInputs, seek_psi, seek_s_new, sweep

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


def test_seek_psi_finds_largest_psi_within_watch_loss():
    row = seek_psi(INPUTS, s_new=0.20, segment="T2", max_watch_loss=0.03)
    assert row is not None
    assert row["reference_watch_time"] == pytest.approx(53.0)
    assert row["psi"] == pytest.approx(0.86)
    assert row["watch_loss"] == pytest.approx(1 - 51.42 / 53.0)


def test_seek_psi_holds_other_tiers_at_policy_psi():
    row = seek_psi(INPUTS, s_new=0.20, segment="T2", max_watch_loss=1.0)
    assert row["psi"] == pytest.approx(1.0)
    assert row["impressions"] == pytest.approx({"T1": 5.0, "T2": 3.0, "NEW": 2.0})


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
