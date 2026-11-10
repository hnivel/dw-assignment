"""What-if sweep and goal-seeking over the plan LP (slide 10)."""
import pytest

from app.modeling import PlanInputs, seek_psi, seek_s_new, sweep

INPUTS = PlanInputs(
    last={"T1": 6.0, "T2": 3.0, "NEW": 1.0},
    watch={"T1": 6, "T2": 5, "NEW": 3},
    pay={"T1": 5, "T2": 4, "NEW": 3},
    total=10,
    budget=45,
    protected=[("T1", 30.0, 27.0)],
)


def test_seek_psi_finds_smallest_feasible_psi():
    row = seek_psi(INPUTS, s_new=0.15, segment="T2", min_change=-0.10)
    assert row is not None
    assert row["psi"] == pytest.approx(0.90)
    assert row["change"]["T2"] == pytest.approx(-0.10)


def test_seek_s_new_stops_at_topup_boundary():
    row = seek_s_new(INPUTS, psi=0.8)
    assert row is not None
    assert row["s_new"] == pytest.approx(0.22)


def test_seek_s_new_with_topup_budget():
    row = seek_s_new(INPUTS, psi=0.8, max_topup=1.5)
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
