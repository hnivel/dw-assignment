"""Worked examples of the slide deck, solved by hand, checked against the LPs."""
import pytest

from app.solver import forecast_topup, largest_remainder, new_share_max, solve_pay, solve_plan

EDU_RULE = [{"category": "EDU", "reference": "GENERAL", "ratio": 1.2}]
UPPER = {"T1": 1.2, "T2": 1.2}
NO_SHARE = {"T1": 0.0, "T2": 0.0}


def test_pay_lp_matches_slide_8_example():
    # Slide 8: A (Tier 1, protected) EDU 1,500,000 + GENERAL 1,200,000 views; B ENT 2,000,000; C ENT 400,000 + EDU 500,000.
    solution = solve_pay(
        views_by_category={"ENT": 2_400_000, "EDU": 2_000_000, "GENERAL": 1_200_000},
        protected={"A": ({"EDU": 1_500_000, "GENERAL": 1_200_000}, 27_000_000, 0)},
        adjustment_total=0,
        rates_prev={"ENT": 10_000, "EDU": 12_000, "GENERAL": 10_000},
        budget=48_000_000,
        category_rules=EDU_RULE, rate_min=5_000, topup_tolerance=0.01,
    )
    assert solution.status == "OPTIMAL"
    assert solution.rates["ENT"] == pytest.approx(6_500)
    assert solution.rates["EDU"] == pytest.approx(10_800)
    assert solution.rates["GENERAL"] == pytest.approx(9_000)
    assert solution.topups == {}
    assert solution.topup_best == pytest.approx(0)
    assert solution.delta == pytest.approx(0.35)

    pay_a = solution.rates["EDU"] * 1_500_000 / 1000 + solution.rates["GENERAL"] * 1_200_000 / 1000
    pay_b = solution.rates["ENT"] * 2_000_000 / 1000
    pay_c = solution.rates["ENT"] * 400_000 / 1000 + solution.rates["EDU"] * 500_000 / 1000
    assert pay_a == pytest.approx(27_000_000)
    assert pay_b == pytest.approx(13_000_000)
    assert pay_c == pytest.approx(8_000_000)


def test_pay_lp_slide_8_baselines_for_reference():
    # Slide 8 baselines, plain arithmetic (not the LP): documents why the LP must move rates.
    rates_prev = {"ENT": 10_000, "EDU": 12_000, "GENERAL": 10_000}
    views_a = {"EDU": 1_500_000, "GENERAL": 1_200_000}
    views_by_category = {"ENT": 2_400_000, "EDU": 2_000_000, "GENERAL": 1_200_000}

    total_b1 = sum(rates_prev[c] * v / 1000 for c, v in views_by_category.items())
    pay_a_b1 = sum(rates_prev[c] * v / 1000 for c, v in views_a.items())
    assert total_b1 == pytest.approx(60_000_000)
    assert total_b1 == pytest.approx(1.25 * 48_000_000)
    assert pay_a_b1 == pytest.approx(30_000_000)

    factor = 48_000_000 / 60_000_000
    pay_a_b2 = factor * pay_a_b1
    assert factor == pytest.approx(0.8)
    assert pay_a_b2 == pytest.approx(24_000_000)
    assert 27_000_000 - pay_a_b2 == pytest.approx(3_000_000)


def test_pay_lp_audit_adjustment_inside_budget():
    solution = solve_pay(
        views_by_category={"EDU": 1_000_000, "GENERAL": 1_000_000},
        protected={},
        adjustment_total=-2_000_000,
        rates_prev={"EDU": 10_000, "GENERAL": 10_000},
        budget=22_000_000,
        category_rules=EDU_RULE, rate_min=5_000, topup_tolerance=0.01,
    )
    assert solution.status == "OPTIMAL"
    total_merit = sum(solution.rates[c] * v / 1000 for c, v in
                       {"EDU": 1_000_000, "GENERAL": 1_000_000}.items())
    assert total_merit == pytest.approx(24_000_000)
    assert solution.rates["EDU"] >= 1.2 * solution.rates["GENERAL"] - 1e-6


def test_pay_lp_floor_includes_adjustment():
    solution = solve_pay(
        views_by_category={"EDU": 2_000_000},
        protected={"A": ({"EDU": 1_000_000}, 10_000_000, -2_000_000)},
        adjustment_total=-2_000_000,
        rates_prev={"EDU": 10_000},
        budget=20_000_000,
        category_rules=EDU_RULE, rate_min=5_000, topup_tolerance=0.01,
    )
    assert solution.status == "OPTIMAL"
    assert solution.rates["EDU"] == pytest.approx(10_000)
    assert solution.topups == pytest.approx({"A": 2_000_000})


def test_pay_lp_reports_infeasible_budget():
    solution = solve_pay({"EDU": 1_000_000}, {}, 0, {"EDU": 10_000}, budget=1_000,
                          category_rules=[], rate_min=5_000, topup_tolerance=0)
    assert solution.status == "INFEASIBLE"


def test_pay_lp_category_rule_for_any_pair():
    # A business rule other than Education: Technology at least 1.2 times Entertainment.
    solution = solve_pay({"TECH": 1_000_000, "ENT": 1_000_000}, {}, 0, {"TECH": 10_000, "ENT": 10_000},
                         budget=20_000_000, category_rules=[{"category": "TECH", "reference": "ENT", "ratio": 1.2}],
                         rate_min=5_000, topup_tolerance=0.01)
    assert solution.status == "OPTIMAL"
    assert solution.rates["TECH"] == pytest.approx(1.2 * solution.rates["ENT"])
    assert solution.rates["ENT"] == pytest.approx(20_000 / 2.2)


def test_pay_lp_without_category_rules_keeps_rates():
    solution = solve_pay({"TECH": 1_000_000, "ENT": 1_000_000}, {}, 0, {"TECH": 10_000, "ENT": 10_000},
                         budget=20_000_000, category_rules=[], rate_min=5_000, topup_tolerance=0.01)
    assert solution.rates == pytest.approx({"TECH": 10_000, "ENT": 10_000})


def test_pay_lp_ignores_rule_on_absent_category():
    solution = solve_pay({"TECH": 1_000_000}, {}, 0, {"TECH": 10_000}, budget=10_000_000,
                         category_rules=EDU_RULE, rate_min=5_000, topup_tolerance=0.01)
    assert solution.rates == pytest.approx({"TECH": 10_000})


def test_largest_remainder_keeps_total():
    rounded = largest_remainder({"a": 1.6, "b": 1.6, "c": 1.8}, target=5)
    assert sum(rounded.values()) == 5
    assert rounded == {"a": 1, "b": 2, "c": 2} or rounded == {"a": 2, "b": 1, "c": 2}


@pytest.mark.parametrize("s_new, expected, watch_time", [
    (0.10, {"T1": 6.0, "T2": 3.0, "NEW": 1.0}, 54.0),
    (0.15, {"T1": 6.1, "T2": 2.4, "NEW": 1.5}, 53.1),
    (0.20, {"T1": 5.6, "T2": 2.4, "NEW": 2.0}, 51.6),
    (0.25, {"T1": 5.1, "T2": 2.4, "NEW": 2.5}, 50.1),
])
def test_plan_lp_matches_slide_10_example(s_new, expected, watch_time):
    solution = solve_plan(
        last={"T1": 6.0, "T2": 3.0, "NEW": 1.0},
        watch={"T1": 6, "T2": 5, "NEW": 3},
        pay={"T1": 5, "T2": 4, "NEW": 3},
        total=10, budget=45, s_new=s_new, psi={"T1": 0.8, "T2": 0.8}, upper=UPPER, min_share=NO_SHARE,
    )
    assert solution.status == "OPTIMAL"
    assert solution.impressions == pytest.approx(expected)
    assert solution.watch_time == pytest.approx(watch_time)


def test_plan_lp_slide_10_infeasible_above_new_share_max():
    solution = solve_plan(
        last={"T1": 6.0, "T2": 3.0, "NEW": 1.0},
        watch={"T1": 6, "T2": 5, "NEW": 3},
        pay={"T1": 5, "T2": 4, "NEW": 3},
        total=10, budget=45, s_new=0.30, psi={"T1": 0.8, "T2": 0.8}, upper=UPPER, min_share=NO_SHARE,
    )
    assert solution.status == "INFEASIBLE"
    assert new_share_max({"T1": 6.0, "T2": 3.0, "NEW": 1.0}, 10, {"T1": 0.8, "T2": 0.8}, NO_SHARE) == pytest.approx(0.28)


def test_plan_lp_slide_11_band_effect():
    solution = solve_plan(
        last={"T1": 6.0, "T2": 3.0, "NEW": 1.0},
        watch={"T1": 6, "T2": 5, "NEW": 3},
        pay={"T1": 5, "T2": 4, "NEW": 3},
        total=10, budget=45, s_new=0.15, psi={"T1": 0.9, "T2": 0.9}, upper=UPPER, min_share=NO_SHARE,
    )
    assert solution.status == "OPTIMAL"
    assert solution.impressions == pytest.approx({"T1": 5.8, "T2": 2.7, "NEW": 1.5})


def test_forecast_topup_slide_10():
    last = {"T1": 6.0, "T2": 3.0, "NEW": 1.0}
    topup_25 = forecast_topup({"T1": 5.1, "T2": 2.4, "NEW": 2.5}, last, [("T1", 30.0, 27.0)])
    assert topup_25 == pytest.approx(1.5)

    topup_20 = forecast_topup({"T1": 5.6, "T2": 2.4, "NEW": 2.0}, last, [("T1", 30.0, 27.0)])
    assert topup_20 == pytest.approx(0)


def test_plan_lp_share_floor_holds_tier_above_its_band():
    solution = solve_plan(
        last={"T1": 6.0, "T2": 3.0, "NEW": 1.0},
        watch={"T1": 6, "T2": 5, "NEW": 3},
        pay={"T1": 5, "T2": 4, "NEW": 3},
        total=10, budget=45, s_new=0.20, psi={"T1": 0.8, "T2": 0.8}, upper=UPPER, min_share={"T1": 0.0, "T2": 0.30},
    )
    assert solution.status == "OPTIMAL"
    assert solution.impressions == pytest.approx({"T1": 5.0, "T2": 3.0, "NEW": 2.0})
    assert new_share_max({"T1": 6.0, "T2": 3.0, "NEW": 1.0}, 10, {"T1": 0.8, "T2": 0.8},
                         {"T1": 0.0, "T2": 0.30}) == pytest.approx(0.22)


def test_plan_lp_share_floor_above_upper_band_is_infeasible():
    solution = solve_plan(
        last={"T1": 6.0, "T2": 3.0, "NEW": 1.0},
        watch={"T1": 6, "T2": 5, "NEW": 3},
        pay={"T1": 5, "T2": 4, "NEW": 3},
        total=10, budget=45, s_new=0.10, psi={"T1": 0.8, "T2": 0.8}, upper=UPPER, min_share={"T1": 0.0, "T2": 0.40},
    )
    assert solution.status == "INFEASIBLE"


JUNE_LAST = {"NEW": 164.50, "T1": 684.64, "T2": 534.60, "T3": 208.13}
JUNE_TIERS = {"T1": 0.8, "T2": 0.8, "T3": 0.8}


def test_plan_lp_extra_capacity_is_priced_at_the_rates_the_pay_lp_will_need():
    # Capacity 4.55% above last month: at last month's rates the plan would overspend 5,000 M VND,
    # but the Pay LP lowers every rate by sum(L) / T, so the extra impressions cost nothing extra.
    solution = solve_plan(
        last=JUNE_LAST,
        watch={"NEW": 10.77, "T1": 28.65, "T2": 21.91, "T3": 18.08},
        pay={"NEW": 1.401, "T1": 3.751, "T2": 2.896, "T3": 2.373},
        total=1664.26, budget=5000.0, s_new=0.1024, psi=JUNE_TIERS,
        upper={"T1": 1.2, "T2": 1.2, "T3": 1.2}, min_share={"T1": 0.0, "T2": 0.0, "T3": 0.0},
    )
    assert solution.status == "OPTIMAL"
    assert solution.impressions["NEW"] == pytest.approx(0.1024 * 1664.26)
    assert solution.impressions["T1"] == pytest.approx(1.2 * JUNE_LAST["T1"])
    assert solution.impressions["T3"] == pytest.approx(0.8 * JUNE_LAST["T3"])


def test_forecast_topup_uses_the_rates_scaled_for_extra_capacity():
    last = {"T1": 6.0, "T2": 3.0, "NEW": 1.0}
    topup = forecast_topup({"T1": 6.0, "T2": 3.0, "NEW": 2.0}, last, [("T1", 30.0, 28.0)], total=11.0)
    assert topup == pytest.approx(28.0 - 30.0 * 10 / 11)
