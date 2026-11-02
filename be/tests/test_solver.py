"""Worked examples of the spec, solved by hand, checked against the LPs."""
import pytest

from app.solver import largest_remainder, solve_exposure, solve_payout


def test_payout_lp_matches_hand_solution():
    # Spec example: A (EDU, protected, floor 18 mn), B (ENT, unprotected), C (ENT, protected, floor 27 mn).
    solution = solve_payout(
        weighted_by_category={"EDU": 2_000, "ENT": 11_000},
        protected={"A": ({"EDU": 2_000}, 18_000_000), "C": ({"ENT": 3_000}, 27_000_000)},
        rpm_prev={"EDU": 10_000, "ENT": 10_000},
        distributable=100_000_000,
        edu_multiplier=0, rpm_min=0, topup_tolerance=0,
    )
    assert solution.status == "OPTIMAL"
    assert solution.rpm["EDU"] == pytest.approx(9_000)
    assert solution.rpm["ENT"] == pytest.approx(6_875)
    assert solution.topup == pytest.approx({"C": 6_375_000})


def test_payout_lp_respects_edu_priority_and_min_rpm():
    solution = solve_payout(
        weighted_by_category={"EDU": 1_000, "GENERAL": 1_000},
        protected={},
        rpm_prev={"EDU": 10_000, "GENERAL": 10_000},
        distributable=22_000_000,
        edu_multiplier=1.2, rpm_min=5_000, topup_tolerance=0.01,
    )
    assert solution.rpm["EDU"] >= 1.2 * solution.rpm["GENERAL"] - 1e-6
    assert min(solution.rpm.values()) >= 5_000 - 1e-6
    assert 1_000 * sum(solution.rpm.values()) == pytest.approx(22_000_000)


def test_payout_lp_reports_infeasible_budget():
    solution = solve_payout({"EDU": 1_000}, {}, {"EDU": 10_000}, distributable=1_000,
                            edu_multiplier=0, rpm_min=5_000, topup_tolerance=0)
    assert solution.status == "INFEASIBLE"


def test_largest_remainder_keeps_total():
    rounded = largest_remainder({"a": 1.6, "b": 1.6, "c": 1.8}, target=5)
    assert sum(rounded.values()) == 5
    assert rounded == {"a": 1, "b": 2, "c": 2} or rounded == {"a": 2, "b": 1, "c": 2}


@pytest.mark.parametrize("s_new, expected", [
    (0.15, {"T1": 61, "T3": 24, "NEW": 15}),
    (0.25, {"T1": 51, "T3": 24, "NEW": 25}),
])
def test_exposure_lp_matches_spec_example(s_new, expected):
    solution = solve_exposure(
        baseline_k={"T1": 60, "T3": 30, "NEW": 10},
        watch_per_k={"T1": 6, "T3": 5, "NEW": 3},
        payout_per_k={"T1": 0.5, "T3": 0.4, "NEW": 0.3},
        s_new=s_new, psi=0.8, lambda_max=1.2, distributable=45,
    )
    assert solution.status == "OPTIMAL"
    assert solution.planned_k == pytest.approx(expected)


def test_exposure_lp_infeasible_above_max_new_share():
    solution = solve_exposure({"T1": 60, "T3": 30, "NEW": 10}, {"T1": 6, "T3": 5, "NEW": 3},
                              {"T1": 0.5, "T3": 0.4, "NEW": 0.3}, s_new=0.30, psi=0.8, lambda_max=1.2,
                              distributable=45)
    assert solution.status == "INFEASIBLE"
