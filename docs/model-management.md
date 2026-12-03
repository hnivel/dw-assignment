# Model Management Subsystem

This document describes the model management subsystem of the Creator Resource Allocation DSS (slides 6 to 11, 26 and 27): the model base (which models exist), the model directory (what each model takes in and gives back), model execution (how the models are run and linked), the versioned policies that hold their parameters, the life cycle of a run, and the questions the subsystem answers. The source code is in [be/app/solver.py](../be/app/solver.py) (the linear programs), [be/app/modeling.py](../be/app/modeling.py) (what-if and goal-seeking), [be/app/payout.py](../be/app/payout.py) (payout runs), [be/app/exposure.py](../be/app/exposure.py) (traffic plans) and [be/app/workflow.py](../be/app/workflow.py) (status changes).

## 1. Overview

The DSS supports two linked monthly decisions (slide 5):

- **Plan**, before the month: how many feed impressions each creator segment (NEW, Tier 1, Tier 2, Tier 3) receives.
- **Pay**, after the month: the rate per 1,000 qualified views (RPM) of each of the five content categories, plus a top-up for protected Tier 1 creators.

The decisions are linked: traffic decides views and views decide pay. The six goals of slide 6 are written as two linear programs: the Pay LP (spend the fund, keep the promise to top creators, pay for views rather than cash patches, explain every payout) and the Plan LP (spend within the fund, give new creators a fair start, keep viewers watching).

| Component (slide 26) | Content |
| --- | --- |
| Model base | Pay LP (rates per category), Plan LP (traffic per segment), baselines B1 and B2 |
| Model directory | For every model: decisions, objective, constraints, inputs and their queries, policy parameters, output tables (served by `GET /api/models` and shown on the Models page) |
| Model execution | DSS, B1 and B2 on one frozen snapshot; the Plan's traffic becomes the views that Pay settles; total paid equals the fund to the VND |

All models are tactical (slide 14): middle managers use them to split a fixed monthly fund. They read only the monthly marts; their results go to the warehouse (per-creator results) and to the application database (run and plan records).

---

## 2. Model base

### 2.1 Pay LP: a two-stage linear program (slide 7)

**Notation.**

| Symbol | Meaning | Where it comes from |
| --- | --- | --- |
| c | Content category: `EDU`, `TECH`, `MUSIC`, `ENT`, `GENERAL` | `dim_category` |
| i | Creator of the snapshot | `mart_creator_month` |
| v_ic | Weighted qualified views of creator i in category c: net qualified views × (1 + β_ic) | Q3 |
| β_ic | Engagement bonus: β_max × clamp((CR_ic − CR_0) / (CR_1 − CR_0), 0, 1), where CR_ic is the view-weighted completion ratio | Q3 |
| V_c | Σ_i v_ic over eligible creators | Computed from Q3 |
| a_i | Audit adjustment of creator i (claw-back negative, repayment positive), frozen in the snapshot | Q2, read by Q3 |
| B | Budget of the month: B_t = fund_t × (1 − ρ) + R_{t−1}, where R_{t−1} = ρ × fund_{t−1} is the reserve held back last month (policy of last month's approved run; 0 in the first month). 4.8 bn VND in the first month and 5.0 bn VND afterwards by default. Late fraud is recovered only through a_i, never deducted from the reserve. | Policy; `snapshot.reserve_carry_in` |
| q_c | Last month's approved RPM of category c (10,000 VND for every category in the first month of data) | Q3 (`dss_run_category_rpm` of the previous approved run) |
| F_i | Floor of protected creator i: ⌈φ × mean gross pay of the last three months with a payout⌉, with φ = 0.9 by default. The mean dampens the effect of a single surge month such as Tết. A run is refused before solving when Σ F_i exceeds B. | Q2 (`payout_avg3_vnd` from `fact_finance_payout_month`), Q3 |
| P | Protected creators: eligible, Tier 1 at month start, at least n_min = 8 videos published in the month, and paid last month | Q3 |
| Eligible | Contract `ACTIVE` at month start and no suspended day in the month | Q3 |

**Decisions.** r_c, the RPM of category c (VND per 1,000 weighted views), and u_i ≥ 0, the top-up of protected creator i.

**Pay of a creator.** pay_i = Σ_c r_c · v_ic / 1000 + u_i + a_i. The merit term counts only for eligible creators; a_i is paid to every creator of the snapshot, eligible or not.

**Stage 1: minimize the top-up.**

```
min  Σ_i u_i
s.t. Σ_c r_c · V_c / 1000 + Σ_i u_i + Σ_i a_i = B          (spend the budget exactly)
     Σ_c r_c · v_ic / 1000 + u_i + a_i ≥ F_i,   i ∈ P       (protected at the floor)
     r_k ≥ m · r_l   for each priority rule (k, l, m)      (business priorities; default EDU ≥ 1.2 × GENERAL)
     r_c ≥ r_min                                            (minimum rate, 5,000 VND)
     u_i ≥ 0
```

Following the slides literally (decision D4), the audit adjustment is inside the budget and the floor applies to the pay including a_i. A protected creator whose earlier views are clawed back therefore receives a larger top-up, and the total of all creators' pay is exactly B.

**Stage 2: keep the rates close to last month.** Let U* be the optimum of stage 1. Stage 2 adds the variable δ (the largest relative change of any rate) and solves

```
min  δ
s.t. Σ_i u_i ≤ (1 + ε) · U*            (top-up within ε = 1% of the best)
     |r_c − q_c| ≤ δ · q_c   for every c with q_c > 0
     and every constraint of stage 1
```

A negligible cost (10⁻¹²) on each u_i stops the solver from spending the stage-1 tolerance for no reason. Both stages are solved with the HiGHS solver through `scipy.optimize.linprog`. When stage 1 is infeasible (for example a budget too small for the minimum rates), the run is stored with status `INFEASIBLE` and no results, and it cannot be approved.

### 2.2 Baselines B1 and B2 (slide 8)

| Baseline | Rule | Total |
| --- | --- | --- |
| B1, keep rates | r_c = q_c; pay_i = merit + a_i; no top-up | Floats; it can overspend or underspend the budget |
| B2, same cut for all | r_c = k · q_c with k = (B − Σ_i a_i) / (Σ_c q_c · V_c / 1000); no top-up | Exactly B |

The baselines represent what a manager would do without the DSS: keep last month's rates (and overspend when views surge) or cut every rate by the same factor (and break the floors of protected creators).

### 2.3 Plan LP: an exposure linear program (slide 9)

**Notation (slide units).**

| Symbol | Meaning | Unit | Source |
| --- | --- | --- | --- |
| s | Segment: NEW (first 90 days after joining), T1, T2, T3 (segment at month start) | | `dim_creator.segment` |
| L_s | Last month's impressions of segment s | million impressions | Q12, Q13 |
| w_s | Watch time per impression last month | seconds | Q12, Q13 |
| p_s | Pay per impression last month at the approved rates (merit only) | VND | Q12, Q13 |
| T | This month's total impressions: the capacity forecast of Content Distribution, summed over surfaces | million impressions | Q13 |
| B | Distributable budget | million VND | Policy |
| ψ_s | Lower band factor per established tier (default 0.8 for T1, T2 and T3) | | Policy |
| u_s | Upper band factor per established tier (default 1.2) | | Policy |
| σ_s | Minimum share of T per established tier (default 0) | | Policy |
| d_min | Impressions each NEW creator should receive to overcome the cold start (default 500,000 at the scale of the simulation). The decision maker sets it from experience; the DSS does not estimate it. | | Policy |
| N_NEW | Number of creators in the NEW segment at the start of the plan month | | `new_creators.sql` on `dim_creator` |
| s_new | Minimum NEW share of impressions, derived: s_new = d_min × N_NEW / T (10.2% for June 2026) | | Derived |

**Decision.** x_s, million impressions for segment s.

```
max  Σ_s w_s · x_s                         objective: total watch time (million seconds)
s.t. Σ_s x_s = T                           C1: total traffic fixed
     x_NEW ≥ s_new · T                     C2: minimum NEW share
     ψ_s · L_s ≤ x_s ≤ u_s · L_s,  s ∈ {T1, T2, T3}   C3: band around last month
     x_s ≥ σ_s · T,  s ∈ {T1, T2, T3}              C5: minimum share of all traffic
     Σ_s p_s · (ΣL / T) · x_s ≤ B          C4: forecast pay within the budget (million VND)
     x_s ≥ 0
```

Slide 9 uses one ψ = 0.8 and one upper band of 1.2 for all tiers; the policy holds them per tier, with these values as defaults. C5 is an extension beyond the slides. C3 is relative to last month, so a tier that sits at its lower band every month keeps only ψ^n of its traffic after n months (0.8^6 ≈ 26%). C5 is relative to the total traffic of the month and therefore does not compound; it stops the gradual loss of traffic of the tiers with low watch time per impression. With σ_s = 0 (the default) C5 is inactive and the model is the slide model. In the solver, C3 and C5 combine into one lower bound max(ψ_s L_s, σ_s T); a plan is infeasible when that bound exceeds u_s L_s. C4 prices the impressions at last month's pay per impression scaled by ΣL / T, the factor by which the Pay LP lowers every rate when the capacity T exceeds last month's traffic ΣL. Without the scaling, every impression of a capacity increase would look more expensive than it will be, because the Pay LP always spends exactly B; the budget would then push the extra traffic to the cheapest segment instead of the segment with the most watch time. When T = ΣL the factor is 1. From C1, C3 and C5 follows a hard limit on the NEW share, computed and shown before solving:

s_new_max = 1 − Σ_{s ≠ NEW} max(ψ_s L_s, σ_s T) / T.

**Reported, not decided.** After solving, the plan reports for every segment the change against last month (x_s / L_s − 1), whether the segment sits at a band edge, the forecast watch time (w_s · x_s), last month's pay and the forecast pay (p_s · L_s and p_s · (ΣL / T) · x_s), and the **forecast top-up**. The forecast assumes that each protected creator's merit scales with the traffic of the creator's segment: forecast top-up = Σ_i max(0, F_i − merit_i^last · x_s(i) / L_s(i) · ΣL / T), over the protected creators of last month's approved run, with F_i = φ × the mean pay of the last three months. A segment row carries a **top-up risk** flag when x_T1 < φ · L_T1. The top-up is decided by the Pay LP after the month, on real views. The forecast top-up is reported, not constrained: a plan that lowers Tier 1 traffic can therefore leave a top-up that the Pay LP finances by lowering every rate (March 2026: the plan lowers Tier 1 by 16.4% with a forecast top-up of 201 million VND, and the Pay LP pays 455 million VND), and the Approver judges whether that forecast is acceptable before approving the plan.

---

## 3. Model directory

| Model | Used in | Inputs (query) | Policy parameters | Outputs |
| --- | --- | --- | --- | --- |
| Pay LP | Pay | v_ic, V_c, eligibility, protection, F_i (Q3 on `mart_creator_category_month`, `mart_creator_month`); q_c (Q3 on `dss_run_category_rpm`); a_i (Q3 on `mart_creator_month`) | `fund_vnd`, `reserve_ratio`, `floor_ratio`, `min_videos`, `category_rules` (priority rules), `rpm_min_vnd` (r_min), `bonus_max_ratio` (β_max), `cr_low_ratio` (CR_0), `cr_high_ratio` (CR_1), `topup_tolerance` (ε) | `payout_run` (application database); `dss_run_category_rpm`, `dss_run_creator_category`, `dss_run_creator_payout`, `dss_kpi_result` (warehouse) |
| B1 keep rates | Pay | v_ic, a_i, q_c | `bonus_max_ratio`, `cr_low_ratio`, `cr_high_ratio` (through v_ic) | Same tables, scenario `B1_KEEP_RPM` |
| B2 same cut for all | Pay | v_ic, a_i, q_c | `fund_vnd`, `reserve_ratio` | Same tables, scenario `B2_UNIFORM` |
| Plan LP | Plan | L_s, w_s, p_s of the base month (Q12 into `mart_segment_month`, read by Q13); T of the plan month (Q13 on `fact_capacity_forecast_month`); protected creators' merit and mean pay of the last three months (`exposure_protected.sql`); N_NEW (`new_creators.sql`); reserve carried in | `psi_t1..t3`, `upper_band_t1..t3`, `min_share_t1..t3`, `d_min`, `fund_vnd`, `reserve_ratio`, `floor_ratio` | `exposure_plan` (application database); `dss_exposure_plan_segment` (warehouse) |
| What-if sweep | Plan | Plan LP inputs | Grid of s_new and ψ | Rows of (s_new, ψ, feasible, x_s, watch time, forecast top-up, change per segment); not stored |
| Budget sensitivity | Plan | Plan LP inputs | Budget factors (80% to 120%) | Optimal watch time per budget; the slope is the shadow price of the budget; not stored |
| Goal-seek floor | Pay | Pay LP inputs of a run | Top-up limit | The highest floor ratio within the limit; not stored |
| Goal-seek fund | Pay | Pay LP inputs of a run | Largest rate cut | The smallest budget that keeps every rate cut within the limit; not stored |

The KPIs of every payout run are computed by Q4 and stored in long format (one row per KPI) in `dss_kpi_result`:

| KPI | Definition | Target |
| --- | --- | --- |
| `budget_accuracy` | Total pay / B | 99.5% to 100% |
| `floor_violations` | Protected creators paid below their floor | 0 |
| `merit_share` | 1 − total top-up / total pay | High (most pay earned on views) |
| `max_rpm_change` | Largest relative change of a rate against last month, up or down | Shown |
| `max_rate_cut` | Largest relative decrease of a rate against last month | Shown |
| `max_rate_rise` | Largest relative increase of a rate against last month | Shown |
| `total_topup_vnd` | Total top-up of the run | Shown |
| `creators_topped_up` | Creators who receive a top-up | Shown |
| `protected_creators` | Number of protected creators | Shown |
| `creators_paid` | Creators with a positive pay | Shown |
| `category_rules_broken` | Priority rules r_k ≥ m · r_l of the policy that the run's rates break | 0 |

A pay trial computes the same eleven KPIs in Python (`modeling.pay_kpis`) without storing them; with no overridden field, they equal those of the stored Pay LP run.

---

## 4. Model execution

### 4.1 Every model runs on one frozen snapshot

A payout calculation is requested with a snapshot identifier and a policy version. `payout.create_runs` loads the inputs once (Q3 with the policy's bonus and floor parameters, last month's approved rates, the frozen audit adjustments and the creator list), then executes the three scenarios on exactly the same data, in the order `DSS_LP`, `B2_UNIFORM`, `B1_KEEP_RPM`. Each scenario becomes a new row of `payout_run` (identifier `RUN-yyyymm-nnn`) with its solver status, U*, δ, Σ a_i and solve time, and its results are written to the warehouse under that identifier. Q4 then computes the KPIs. Because the snapshot froze the views as known at τ and the audit adjustments, the three runs are directly comparable and any of them can be recomputed later.

### 4.2 The Plan's traffic becomes Pay's views

The approved plan of month `m` is applied during the month. In the demonstration the recommender is played by the simulator: `exposure.planned_impressions` converts the approved x_s into absolute impressions per segment, and `world.simulate_month` multiplies each segment's organic impressions by m_s = x_s / O_s, where O_s is the segment's organic impressions. Views respond with a saturating curve, views × m_s^α_s with α = 0.6 (NEW), 0.9 (T1), 0.8 (T2) and 0.75 (T3) ([simulation.md](simulation.md)). The resulting daily statistics flow through the ETL into the marts and become the views v_ic that the Pay LP settles after the month. A month without an approved plan (January in the demonstration) runs on organic traffic.

### 4.3 Total paid equals the fund, to the VND

The LP works with real numbers; creators are paid in whole VND. `payout._pay_amounts` computes each creator's exact pay (merit + top-up + a_i), sets a protected creator's pay to its floor when the solver result lies within 0.01 VND below it (solver precision would otherwise read as a floor violation), and rounds with the **largest remainder** method: every amount is rounded down, and the VND left over are given one by one to the creators with the largest fractional parts. For the budget-bound scenarios (DSS and B2) the rounded amounts sum to round(B) exactly; B1 keeps its own rounded total. In every month of the demonstration the DSS and B2 runs use 100.00% of the budget.

### 4.4 From pay to payment

For each creator the run also records the carry-in from last month (a negative balance left by a claw-back larger than the pay), the net payable amount max(pay + carry-in, 0) and the carry-out min(pay + carry-in, 0). When Finance pays an approved run, `payout.pay` writes one row per creator with a non-zero amount into the Finance source table `creator_payout` (period `yyyy-mm`, gross, top-up, adjustment, personal income tax withheld at 10% on net amounts of 2,000,000 VND or more, net paid, payment date as text `dd/MM/yyyy`, status `PAID`, the run identifier), replacing any earlier rows of the period, and moves the run to `PAID`. The next ETL batch loads these rows into `fact_finance_payout_month`, where they become next month's "last month's pay" and floors.

---

## 5. Policies and versions

All parameters of both models live in one versioned **policy** in the application database (slide 27: "a person sets the fund, floor and ψ; each change is saved as a policy version").

| Field | Symbol | Default | Used by |
| --- | --- | --- | --- |
| `fund_vnd` | fund | 5,000,000,000 VND | Pay, Plan |
| `reserve_ratio` | ρ | 4% | Pay, Plan (fund × (1 − ρ) = 4.8 bn VND, stored as `distributable_vnd`; the next month's budget adds this month's reserve) |
| `floor_ratio` | φ | 90% | Pay (floors on the mean pay of the last three months), Plan (forecast top-up, top-up risk) |
| `min_videos` | n_min | 8 | Pay (protection) |
| `category_rules` | (k, l, m) | EDU ≥ 1.2 × GENERAL | Pay (one constraint r_k ≥ m · r_l per rule; any pair of categories; an empty list means no priority) |
| `rpm_min_vnd` | r_min | 5,000 VND | Pay |
| `bonus_max_ratio` | β_max | 20% | Pay |
| `cr_low_ratio`, `cr_high_ratio` | CR_0, CR_1 | 30%, 70% | Pay |
| `topup_tolerance` | ε | 1% | Pay (stage 2) |
| `psi_t1`, `psi_t2`, `psi_t3` | ψ_s | 0.8 | Plan (C3, lower band) |
| `upper_band_t1`, `upper_band_t2`, `upper_band_t3` | u_s | 1.2 | Plan (C3, upper band) |
| `min_share_t1`, `min_share_t2`, `min_share_t3` | σ_s | 0 | Plan (C5, minimum share of T) |
| `d_min` | d_min | 500,000 impressions | Plan (s_new = d_min × N_NEW / T) |

A policy is identified by `POL-yyyymm` and a version number. A version is never changed; the Analyst's "Save as new version" inserts the next version. Every payout run and every plan stores the `(policy_id, version)` it used, enforced by a foreign key, so any result can be traced to the exact parameters behind it. The NEW threshold (90 days) is fixed, not a policy parameter.

---

## 6. Run life cycle and approval rules

![State machine of payout runs and exposure plans](diagrams/run-lifecycle.png)

*Figure 1. Statuses of a payout run (DRAFT, SUBMITTED, APPROVED, REJECTED, PAID) and of an exposure plan (the same without PAID), with the role allowed to make each transition.*

| Transition | Who | Conditions |
| --- | --- | --- |
| (created) → `DRAFT` | Analyst | A payout run is created by "Calculate payouts" (three runs at once); a plan by "Calculate plan". |
| `DRAFT` → `SUBMITTED` | The Analyst who created it | Only the creator of the item can submit it. The user interface offers submission only for feasible items. |
| `SUBMITTED` → `APPROVED` | Approver | The item is submitted; the approver is not its creator (also a database constraint); the result is not infeasible; for a payout run, the snapshot passed the quality gate; no other run (or plan) of the month is already approved (partial unique index). |
| `SUBMITTED` → `REJECTED` | Approver | The item is submitted; the approver is not its creator. The user interface requires a reason, which is stored as the comment of the transition. |
| `APPROVED` → `PAID` | Finance | Payout runs only; the run is approved. |

Every transition is appended to `decision_log` with the user, the time and the comment. Rule violations are reported by the API as HTTP 403 (wrong role or own item), 409 (wrong status, infeasible result, failed gate, a second approval in the month) or 404 (unknown item). Once an item of the month is approved, the user interface replaces *Approve* and *Reject* on the other items of the month with a note, because a second approval would be refused. A paid month is closed: the API refuses with 409 to simulate, load, freeze, save a policy version, calculate runs or plans, or run trials for it, so that the paid run remains the final result of the month. When a payout run is approved, the settlement ledger `dss_settlement_ledger` is written in the same request (`app_sql/ledger.sql`): `PAID` and `HELD` days of the month, `RELEASED` days held earlier and now audited, and `ADJUSTED` days paid earlier whose audit changed.

---

## 7. What model management answers (slide 27)

### 7.1 Worked example of the Pay LP (slide 8)

Three creators share a budget of 48.0 million VND (fund 50.0 million VND minus a 4% reserve). Views in millions:

| Creator | ENT | EDU | GEN | Notes |
| --- | ---: | ---: | ---: | --- |
| A, Tier 1 | 0 | 1.5 | 1.2 | Protected: paid 30.0 M last month, floor 27.0 M |
| B, Tier 2 | 2.0 | 0 | 0 | |
| C, NEW | 0.4 | 0.5 | 0 | |
| Total | 2.4 | 2.0 | 1.2 | |

Last month's rates q: ENT 10,000, EDU 12,000, GEN 10,000 VND per 1,000 views. Entertainment views surged at Tết.

| | B1 keep rates | B2 × 48/60 = 0.8 | LP (DSS) |
| --- | ---: | ---: | ---: |
| RPM ENT | 10,000 | 8,000 | 6,500 (−35%) |
| RPM EDU | 12,000 | 9,600 | 10,800 (−10%) |
| RPM GEN | 10,000 | 8,000 | 9,000 (−10%) |
| Pay A | 30.0 | 24.0 | 27.0 |
| Pay B | 20.0 | 16.0 | 13.0 |
| Pay C | 10.0 | 8.0 | 8.0 |
| Total | 60.0 (125%) | 48.0 (100%) | 48.0 (100%) |
| A against the floor | OK | 3.0 M short | OK, no top-up |

The LP finds rates that pay A exactly its floor without any top-up (1.5 × 10,800 + 1.2 × 9,000 = 27.0 M), keep Education at 1.2 times General, spend exactly 48.0 M, and among such solutions change no rate by more than 35%: the cut falls on Entertainment, whose views surged. The test `test_pay_lp_matches_slide_8_example` checks r = 6,500 / 10,800 / 9,000, u = 0, U* = 0 and δ = 0.35; `test_pay_lp_slide_8_baselines_for_reference` checks the baselines. Two further tests check the slide-7 treatment of a_i: a claw-back of 2.0 M raises the rates so that merit totals B + 2.0 M (`test_pay_lp_audit_adjustment_inside_budget`), and a protected creator with a = −2.0 M whose merit equals the floor receives u = 2.0 M (`test_pay_lp_floor_includes_adjustment`).

### 7.2 Worked example of the Plan LP and the what-if sweep (slides 10 and 11)

Three segments: A, Tier 1 and protected (last month 6.0 M impressions, last pay 30.0 M VND, floor 27.0 M VND); B, Tier 2 (3.0 M); C, NEW (1.0 M). T = 10 M impressions, B = 45 M VND, ψ = 0.8, upper band 1.2. Watch time per impression w: T1 6, T2 5, NEW 3 seconds. Pay per impression p: T1 5, T2 4, NEW 3 VND.

| s_new | T1 / T2 / NEW (M) | A pay (M VND) | B pay (M VND) | Watch time (M s) | Note |
| --- | --- | --- | --- | --- | --- |
| 10% | 6.0 / 3.0 / 1.0 | 30.0 (0%) | 12.0 (0%) | 54.0 | Budget binds (5·6 + 4·3 + 3·1 = 45) |
| 15% | 6.1 / 2.4 / 1.5 | 30.5 (+1.7%) | 9.6 (−20%) | 53.1 (−1.7%) | T2 cut to its band floor |
| 20% | 5.6 / 2.4 / 2.0 | 28.0 (−6.7%) | 9.6 (−20%) | 51.6 (−4.4%) | |
| 25% | 5.1 / 2.4 / 2.5 | 25.5 + 1.5 top-up | 9.6 (−20%) | 50.1 (−7.2%) | A under its floor |
| 30% | infeasible | | | | s_new_max = 1 − 0.8 × 9 / 10 = 28% |

Maximizing watch time favours established creators, because Tier 1 converts impressions into the most watch time; the LP therefore takes traffic from Tier 2 first, down to its band floor. ψ is the fairness knob: at s_new = 15%, raising ψ from 0.8 to 0.9 gives T1 / T2 / NEW = 5.8 / 2.7 / 1.5, which halves B's loss (from −20% to −10%) for about 0.5% of watch time (slide 11). The tests `test_plan_lp_matches_slide_10_example`, `test_plan_lp_slide_10_infeasible_above_new_share_max`, `test_plan_lp_slide_11_band_effect`, `test_forecast_topup_slide_10` and `test_sweep_matches_slide_10_example` reproduce every number.

The **what-if sweep** (`POST /api/exposure/sweep`) solves the Plan LP for every pair of a grid of s_new and ψ values. Each LP takes about a millisecond, so the Plan page draws the full watch-time curve against s_new (from 0% to 50% in steps of 2%) at the policy's ψ and at ψ = 0.8 and 0.9.

### 7.3 Asking backwards: goal-seeking

Goal-seeking is offered on the Pay side, where the monthly trade-off between the budget, the floors and the rates is costly and changes from month to month. Both questions solve the Pay LP repeatedly on the frozen inputs of a run (its snapshot and policy) and use bisection, which is valid because each outcome moves in one direction with the searched value.

**Highest floor within a top-up limit** (`POST /api/runs/{run_id}/seek-floor`): the floors F_i are scaled from the policy ratio to a candidate ratio, and the answer is the highest ratio whose minimal top-up U* stays within the limit; a lower floor never needs more top-up. In February 2026 (Tết) the run needs about 186 M VND of top-up at the policy floor of 90%; a limit of 50 M VND gives a floor of 77.4%, at which the largest rate cut rises to 26.2%. On the slide 8 example with a budget of 40 M VND, a top-up limit of 0 gives 77.8% and a limit of 6 M VND gives 81.1% (test `test_seek_floor_ratio_within_topup_limit`).

**Budget that limits the rate cut** (`POST /api/runs/{run_id}/seek-fund`): the answer is the smallest budget, up to twice the run's budget, for which no category rate falls by more than a given share against last month; a larger budget lets the rates stay closer to last month. In February 2026 the largest cut is 25.5% at 5.0 bn VND; keeping every cut within 15% needs about 5.85 bn VND, with a top-up of 55.6 M VND. On the slide 8 example, a cut of at most 10% needs 54 M VND, 0.9 times the 60 M VND that last month's rates would cost (test `test_seek_budget_for_rate_cut_slide_8`).

The Plan page offers what-if curves (new-creator share, budget) but no goal-seeking: on the demonstration data the watch time barely changes with the plan settings, so plan-side targets either follow from the parameters directly or reach their bounds.

**Trials.** A goal-seeking answer, or any other change of a parameter, can be tried before it is saved. A trial (`POST /api/trials/pay`, `POST /api/trials/plan`, Analyst only) solves the Pay LP on a snapshot, or the Plan LP for a month, with a stored policy version whose fields are partly overridden, and returns the KPIs and rates or the planned impressions without storing anything. A trial therefore cannot be submitted, approved or paid; to make a tried value official, the Analyst saves a new policy version and calculates again. The Pay settings are edited and tried on the Payouts page, the Plan settings on the Plan page.

### 7.4 Comparison with the baselines

The Payouts page compares the three scenarios of a month side by side. The demonstration history (2,000 creators, default policy, bootstrap output) gives:

| Month | Gate | NEW share of impressions | Plan | DSS budget used / below floor | B2 budget used / below floor | B1 budget used / below floor |
| --- | --- | ---: | --- | --- | --- | --- |
| January 2026 | PASS | 10.2% | none (first month) | 100.00% / 0 | 100.00% / 0 | 98.03% / 0 |
| February 2026 (Tết) | PASS | 17.2% | OPTIMAL (s_new 8.7%, s_new_max 44.8%) | 100.00% / 0 | 100.00% / 44 | 119.85% / 19 |
| March 2026 | PASS | 9.4% | OPTIMAL (s_new 9.4%, s_new_max 26.5%) | 100.00% / 0 | 100.00% / 82 | 91.75% / 96 |
| April 2026 | PASS | 9.3% | OPTIMAL (s_new 9.3%, s_new_max 31.8%) | 100.00% / 0 | 100.00% / 73 | 98.18% / 76 |
| May 2026 | PASS | 10.3% | OPTIMAL (s_new 10.3%, s_new_max 29.3%) | 100.00% / 0 | 100.00% / 47 | 99.69% / 48 |

January has no protected creators (nobody was paid in December), so no floor can be broken. In every later month the DSS spends exactly the budget and leaves no protected creator below the floor, while keeping last month's rates (B1) overspends or underspends and a uniform cut (B2) breaks between 44 and 82 floors. From February the budget is 5.0 bn VND, because the reserve held back in the previous month (200 million VND) is added.

**February (Tết).** Entertainment views surge between 10 and 25 February. Keeping January's rates would pay 119.85% of the 5.0 bn VND budget; cutting every rate by the same factor leaves 44 of the 131 protected creators below their floor. The DSS pays exactly the budget with no creator below the floor: it cuts Entertainment from 9,588 to 7,145 VND and General from 9,091 to 6,775 (both −25.5%, the largest change of the month), Music from 10,909 to 8,431 (−22.7%) and Tech to 9,572 (−12.3%), raises Education slightly to 11,065 VND (+1.4%, above 1.2 times the General rate), and pays about 186 million VND of top-up (3.7% of pay).

**The February plan.** The capacity forecast T for February is 1,621.0 million impressions, about 30% above January's total of 1,245.1 million, because of the Tết surge. The budget constraint C4 prices these impressions at January's pay per impression scaled by 1,245.1 / 1,621.0 ≈ 0.77, the rate at which the Pay LP will spend exactly the budget, so a plan exists at the default ψ = 0.8. Every established tier reaches its upper band of +20%, because each has a higher watch time per impression than the new creators. C1 nevertheless allocates the whole capacity, and NEW is the only segment without an upper band, so the new creators receive the remaining 278.9 million impressions: 120% more than in January and 17.2% of the capacity, against a required minimum of 8.7%. In March, when the capacity falls to 1,461.5 million impressions, the plan reduces the impressions of new creators by about 50%. The swing is a property of the model rather than an allocation chosen for the new creators ([limitations.md](limitations.md) §1.3).

### 7.5 State of a run

The run registry (`GET /api/runs`, the Models page) lists every run of a month with its run and snapshot identifiers, scenario, policy version, solver status, workflow status, who prepared it and when, who decided and when, and who paid and when. The decision log lists every status change. Each plan shows its solver status and workflow status on the Plan page.

### 7.6 Rerun of any month

`POST /api/runs/{id}/rerun` solves a stored run again from its snapshot and policy version, without saving anything, and compares the pay of every creator with the stored result. The answer states whether the run is reproduced exactly, the number of creators and the largest difference in VND. In the demonstration, a rerun of the May DSS run reproduces all 2,530 creators with a difference of 0 VND. One caveat: the rerun reads last month's approved rates q_c as they are at the time of the rerun; if the previous month's approval were changed afterwards, a rerun would use the new rates (see [limitations.md](limitations.md)).
