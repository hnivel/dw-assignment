# Creator Resource Allocation DSS: Specification v2 (simplified)

**Project:** Decision support system on a data warehouse for a short-video platform.

---

## TL;DR

- **What we decide every month:** how much **traffic** (feed impressions) and how much **money** creators get.
- **Traffic (Plan step, before the month).** A small linear program with **4 decision variables**: the number of impressions for each creator segment.
  - Segments: NEW, T3, T2, T1.
  - It maximizes viewers' watch time.
  - It must:
    - keep total traffic fixed,
    - give new creators at least a minimum share,
    - keep every established segment within a band around last month's traffic,
    - keep forecast payout within budget.
- **Money (Pay step, after the month).** The DSS chooses the price per 1,000 qualified views (RPM) for each of the 5 categories, plus a top-up for protected Tier-1 creators. Spend is exactly the budget, and no protected creator drops more than 10%.
- **Why:** traffic drives views, and views drive money. Giving new creators more traffic takes views from established creators. Some of them may fall under their floor, and the platform then pays the gap in cash. The Plan step shows this cost before the month starts. The Pay step settles it after.
- **The decision maker turns two knobs:** the minimum NEW share and the band width. The DSS shows a trade-off table: watch time, income change per segment, top-up, feasibility.
- **Review step:** compare the plan with what actually happened, then recalibrate.

---

## 1. What changed from v1

| Topic                 | v1                                                                                                                                   | v2                                                                                                  |
| --------------------- | ------------------------------------------------------------------------------------------------------------------------------------ | --------------------------------------------------------------------------------------------------- |
| Exposure variables    | About 20 multipliers $\lambda_{g,c}$ (segment × category) + about 130 forecast top-ups + overrun slack $\xi$                         | **4 impressions** $x_g$, one per segment                                                            |
| Exposure constraints  | 7 families (total, NEW share, watch-time guardrail, category demand band, floors with top-up, budget with slack, per-segment bounds) | **4** (total, NEW share, one band for established segments, budget)                                 |
| Exposure parameters   | $I_{tot}, s_{new}, \tau_{new}, \delta, \psi_g$ (×4), $\lambda^{\max}_g$ (×4), $\theta$, $M$, $\epsilon$                              | $s_{new}, \tau_{new}, \psi, \lambda^{\max}$                                                         |
| Category in exposure  | Planned per category                                                                                                                 | Not planned: each segment keeps its category mix                                                    |
| Top-up in exposure LP | Variables with a penalty weight                                                                                                      | Computed after the LP and reported (the Pay step decides it)                                        |
| Payout model          | Simplified (fixed 10% bonus, one-stage LP, no release of held views)                                                                 | Full model (§5): graded engagement bonus, two-stage LP, release of held views, audit adjustment     |
| Modules               | P0, P1, P2, P3, P4                                                                                                                   | Plan (= simplified P1), Pay (= P3), Review (= P4); P0 and P2 moved to later extensions              |
| Queries               | Q1 to Q16                                                                                                                            | Q1 to Q15, all listed in §7                                                                         |

---

## 2. Business problem

### 2.1 Context

- The platform pays creators monthly from a fixed fund. Payout is driven by qualified views.
- The recommender decides who gets impressions. Established creators get most of the traffic, while new creators struggle to be discovered (cold start).
- The platform wants to give new creators a real chance without breaking its promise to Tier-1 creators, without hurting viewers' watch time, and without overspending.

### 2.2 The decision

> Before each month: **how many impressions should each creator segment get?**
> After each month: **which RPM per category and which top-ups?**

### 2.3 Who decides

| Role                      | Decision right                                                 | Uses the DSS to                          |
| ------------------------- | -------------------------------------------------------------- | ---------------------------------------- |
| Head of Creator Ecosystem | **Accountable**: approves the exposure plan and the payout run | Compare scenarios, approve               |
| Finance Controller        | **Veto** on overspend, approves the payout file                | Check budget accuracy                    |
| Content Distribution PM   | Consulted: applies the plan in the recommender                 | Check feasibility, review plan vs actual |
| Trust & Safety lead       | Consulted: fraud audits                                        | Check pending-audit rate                 |
| Content & Partnership     | Consulted: creator relations, tiers                            | Review income change by segment          |
| DSS analyst               | Responsible: runs queries and solvers                          | All queries                              |
| Creators                  | Informed                                                       | Receive payout explanations              |

### 2.4 Goals

| Goal                                  | Measure                                                              |
| ------------------------------------- | -------------------------------------------------------------------- |
| Stay within budget                    | Total payout / $B_d$ in [99.5%, 100%]                                |
| Keep the Tier-1 promise               | Protected creators below floor = 0                                   |
| Keep payout merit-based               | Merit share ≥ 97%                                                    |
| Give new creators a chance            | NEW impression share ≥ $s_{new}$; 90-day graduation rate             |
| Protect viewers                       | Watch time (maximized in the Plan step, change reported)             |
| Fairness between established segments | Income change of T1, T2, T3 (reported; bounded by $\psi$)            |
| Explainability                        | Every creator's payout and traffic change can be explained (Q7, Q15) |

---

## 3. Monthly cycle

```
 before month m              during month m                after close of m
 ---------------             --------------                ----------------
 PLAN (exposure LP)          recommender applies           PAY (payout LP)           REVIEW
 impressions per    ------>  the plan           ------>    RPM + top-ups   ------>  plan vs actual,
 segment                                                   approved run             KPIs, cohort of NEW
```

| Step       | Question                   | Method                   | Output                                      |
| ---------- | -------------------------- | ------------------------ | ------------------------------------------- |
| **Plan**   | Impressions per segment?   | LP with 4 variables (§4) | Approved exposure plan                      |
| **Pay**    | RPM per category, top-ups? | LP                       | Approved payout run                         |
| **Review** | Did the plan work?         | Queries Q14, Q15         | Dashboard, recalibrated baseline            |

---

## 4. Plan: exposure LP

### 4.1 Segments

| Segment    | Rule (at month start)                                       |
| ---------- | ----------------------------------------------------------- |
| NEW        | Joined less than $\tau_{new}$ days ago (default 90)         |
| T1, T2, T3 | Otherwise, the creator's tier (SCD2 version at month start) |

Segment only matters for **traffic**. Payout protection is decided by the rules alone (Tier-1, active, paid last month). A creator can therefore be NEW for traffic and still protected for payout, and the two rules never conflict.

### 4.2 Data (3 numbers per segment, from last full month, query Q12)

| Symbol  | Meaning                                                                    |
| ------- | -------------------------------------------------------------------------- |
| $x^0_g$ | **Thousand** impressions of segment $g$ last month; $I = \sum_g x^0_g$ is total traffic |
| $w_g$   | Watch time per 1,000 impressions                                           |
| $p_g$   | Payout per 1,000 impressions at last month's approved RPM (merit only)     |

All impression counts in the model ($x^0_g$, $x_g$, $I$) are in **thousands**, the same unit as $w_g$ and $p_g$, so $p_g x_g$ is VND and $w_g x_g$ is watch time.

### 4.3 Model

**Variables:** $x_g$ = thousand impressions of segment $g$ next month, for $g \in \{\text{NEW}, \text{T3}, \text{T2}, \text{T1}\}$.

**Objective:** maximize total watch time

$$
\max \sum_g w_g \, x_g
$$

**Constraints:**

| #   | Constraint                                                                                       | Meaning                                                                      |
| --- | ------------------------------------------------------------------------------------------------ | ---------------------------------------------------------------------------- |
| X1  | $\sum_g x_g = I$                                                                                 | Total traffic is fixed: giving to one segment takes from another             |
| X2  | $x_{\text{NEW}} \ge s_{new} \cdot I$                                                             | New creators get at least the minimum share                                  |
| X3  | $\psi \, x^0_g \le x_g \le \lambda^{\max} x^0_g$ for $g \in \{\text{T1}, \text{T2}, \text{T3}\}$ | Established segments stay within a band around last month (e.g. 80% to 120%) |
| X4  | $\sum_g p_g \, x_g \le B_d$                                                                      | Forecast payout at current RPM fits the budget                               |

**Parameters (set by the decision maker):**

| Symbol           | Meaning                             | Example |
| ---------------- | ----------------------------------- | ------- |
| $s_{new}$        | Minimum NEW share of impressions    | 15%     |
| $\tau_{new}$     | Tenure limit for NEW                | 90 days |
| $\psi$           | Lower band for established segments | 0.8     |
| $\lambda^{\max}$ | Upper band for established segments | 1.2     |

$B_d$ comes from the payout parameters (§5.3); the RPM is that of the last approved payout run.

### 4.4 From segment plan to creator forecast

After solving, every creator's views scale with their segment's traffic, $m_g = x_g / x^0_g$:

- forecast weighted views $\hat W_{i,c} = W^{\text{last month}}_{i,c} \times m_{g(i)}$;
- forecast merit at current RPM, then forecast top-up $= \max(0, F_i - \text{merit}_i)$ for protected creators.

The top-up is **reported, not decided** here. The Pay step decides it after the month, on real views. Two simplifications keep the LP at 4 variables:

1. Views scale proportionally with traffic. This holds near last month's level, which is why X3 has an upper band.
2. Top-up is left out of X4. When protected creators lose traffic, the reported top-up shows the cost.

### 4.5 Feasibility

The LP has no solution when the constraints cannot hold together. The most common case: $s_{new}$ is so high that cutting every established segment to $\psi$ still does not free enough traffic. The maximum feasible NEW share is

$$
s^{\max}_{new} = 1 - \frac{\psi \sum_{g \ne \text{NEW}} x^0_g}{I}
$$

The DSS shows this number next to the $s_{new}$ input, so infeasible scenarios are flagged before solving.

### 4.6 Worked example

One category, three creators (one per segment; T2 empty), RPM 10,000 VND per 1,000 views, $B_d$ = 45 million VND, $I$ = 100 M impressions, $\psi = 0.8$, $\lambda^{\max} = 1.2$. To keep the numbers short, the example counts impressions in **millions** and gives payout and watch time **per million** impressions; the unit cancels in $p_g x_g$ and $w_g x_g$, so the results are the same as with thousands.

| Creator | Segment       | $x^0$ | Payout per M impressions | Watch time per M impressions | Last payout | Floor (90%) |
| ------- | ------------- | ----: | -----------------------: | ---------------------------: | ----------: | ----------: |
| C       | T1, protected |  60 M |                   0.5 mn |                            6 |     30.0 mn |     27.0 mn |
| B       | T3            |  30 M |                   0.4 mn |                            5 |     12.0 mn |        none |
| D       | NEW           |  10 M |                   0.3 mn |                            3 |      3.0 mn |        none |

LP optimum for several $s_{new}$:

| $s_{new}$ | Impressions T1 / T3 / NEW | C payout (+ top-up) | B payout   | D payout | Total |  Watch time | Note                                            |
| --------- | ------------------------- | ------------------- | ---------- | -------- | ----: | ----------: | ----------------------------------------------- |
| 10%       | 60 / 30 / 10              | 30.0 (0%)           | 12.0 (0%)  | 3.0      |  45.0 |    540 (0%) | Budget X4 binds                                 |
| 15%       | 61 / 24 / 15              | 30.5 (+1.7%)        | 9.6 (−20%) | 4.5      |  44.6 | 531 (−1.7%) | T3 cut to its band floor; T1 even gains         |
| 20%       | 56 / 24 / 20              | 28.0 (−6.7%)        | 9.6 (−20%) | 6.0      |  43.6 | 516 (−4.4%) |                                                 |
| 25%       | 51 / 24 / 25              | 25.5 + 1.5 (−10%)   | 9.6 (−20%) | 7.5      |  44.1 | 501 (−7.2%) | C under floor: forecast top-up 1.5              |
| 30%       | infeasible                |                     |            |          |       |             | $s^{\max}_{new} = 1 - 0.8 \times 90/100 = 28\%$ |

Effect of the band at $s_{new}$ = 15%:

| $\psi$ | Impressions T1 / T3 / NEW | C payout     | B payout    | Watch time  |
| ------ | ------------------------- | ------------ | ----------- | ----------- |
| 0.8    | 61 / 24 / 15              | 30.5 (+1.7%) | 9.6 (−20%)  | 531 (−1.7%) |
| 0.9    | 58 / 27 / 15              | 29.0 (−3.3%) | 10.8 (−10%) | 528 (−2.2%) |

What the decision maker reads from this:

1. **Maximizing watch time favors established creators.** T1 converts impressions into watch time best (6 vs 5 per M), so the LP takes traffic from T3 first, down to its band floor, and may even give T1 more. $\psi$ is the fairness knob: raising it from 0.8 to 0.9 halves T3's loss for 0.5% of watch time.
2. **Cash cost appears late.** Up to 20% no top-up is needed. At 25% the protected creator falls under the floor.
3. **Hard limit.** With $\psi = 0.8$, NEW cannot get more than 28%.
4. **Spend falls.** NEW converts impressions into fewer paid views, so total forecast spend drops below $B_d$. In the Pay step, the payout optimizer will raise RPM to spend the full budget, which recovers part of everyone's loss.

---

## 5. Pay: payout optimization

### 5.1 Model in words

- **Net views:** net qualified views (watched ≥ 5 s) per creator and category. Fraud is removed **day by day** with the invalid-traffic ratio of that creator-day, never with a monthly average. Views of days still waiting for audit are held, then paid in a later month once audited.
- **Engagement bonus:** $\beta_{i,c}$ grows linearly from 0 to $\beta_{\max}$ as the view-weighted completion rate goes from $CR_0$ to $CR_1$. Weighted views: $W_{i,c}$ = net thousand views × $(1 + \beta_{i,c})$.
- **Payout:** $P_i$ = merit ($\sum_c r_c W_{i,c}$) + top-up $t_i$ + audit adjustment $A_i$.
  - $A_i$ settles earlier months whose audit changed after payment. It is negative for a claw-back and positive for a repayment.
- **Two-stage LP:**
  1. minimize total top-up;
  2. among almost-equal solutions (within tolerance $\varepsilon$), keep RPM as close as possible to last month.
- **Constraints:**
  - total payout = $B_d$;
  - protected creators get at least their floor $F_i = \lceil \varphi \, P^{\text{prev}}_i \rceil$;
  - $r_{\text{EDU}} \ge \mu \cdot r_{\text{GENERAL}}$;
  - $r_c \ge r_{\min}$.
- **Comparison baselines:**
  - B1: keep last month's RPM.
  - B2: scale last month's RPM by one factor so the total fits $B_d$.

The payout run also records **delivered impressions per segment** (from Content Distribution), so the Review step can compare plan and actual.

### 5.2 Who is paid, who is protected

| Group | Rule |
| --- | --- |
| Paid | Contract ACTIVE at month start and no SUSPENDED day in the month |
| Protected (has a floor) | Paid, Tier-1 at month start, at least $n_{\min}$ videos published in the month, and paid last month |

### 5.3 Payout parameters

| Symbol | Meaning | Example |
| --- | --- | --- |
| $B$ | Monthly fund | 5,000,000,000 VND |
| $\rho$ | Reserve held back for late fraud; $B_d = B(1-\rho)$ | 4% ($B_d$ = 4.8 bn VND) |
| $\varphi$ | Floor as a share of last month's payout | 90% |
| $n_{\min}$ | Videos per month to count as active | 8 |
| $\mu$ | Education priority: $r_{\text{EDU}} \ge \mu \cdot r_{\text{GENERAL}}$ | 1.2 |
| $r_{\min}$ | Minimum RPM of any category | 5,000 VND |
| $\beta_{\max}$ | Maximum engagement bonus | 0.20 |
| $CR_0$, $CR_1$ | Completion-rate range mapped to bonus 0 to $\beta_{\max}$ | 0.30, 0.70 |
| $\varepsilon$ | Top-up tolerance for the second LP stage | 0.01 |

### 5.4 Payout KPIs

| KPI | Formula | Target |
| --- | --- | --- |
| Budget accuracy | Total payout / $B_d$ | 99.5% to 100% |
| Floor violations | Protected creators paid below $F_i$ | 0 |
| Merit share | 1 − total top-up / total payout | ≥ 97% |
| Education priority | $r_{\text{EDU}} / r_{\text{GENERAL}}$ | ≥ $\mu$ |
| Largest RPM change | Largest relative change of any $r_c$ vs last month | Shown |
| Income change | Median and 10th percentile of $P_i / P^{\text{prev}}_i - 1$, by tier and by dominant category | Shown |
| Tier-1 churn (quarterly) | Tier-1 creators at quarter start who become inactive or end their contract / Tier-1 count at quarter start | ≤ 1.5% |
| Decision cycle time | Approval time − month close | < 1 business day |
| Pending-audit share | Held views / gross qualified views | Warn if high |

---

## 6. Review

| Metric             | Meaning                                                                                          |
| ------------------ | ------------------------------------------------------------------------------------------------ |
| Plan compliance    | Delivered vs planned impressions per segment                                                     |
| Forecast error     | Forecast vs actual payout and watch time per segment                                             |
| Baseline update    | Actual $w_g$, $p_g$ per segment become next month's data                                         |
| Graduation rate    | Share of a NEW cohort reaching ≥ $n_{\min}$ videos per month and a minimum income within 90 days |
| Concentration      | Traffic share of the top 10% creators                                                            |
| Cost of the policy | Forecast top-up per percentage point of $s_{new}$ above last month                               |

---

## 7. Queries

| ID | Question | Result grain | When |
| --- | --- | --- | --- |
| Q1 | Monthly input per creator × category: gross qualified views, views removed as fraud, views held (pending audit), views released from earlier months, net views, completion-rate sums | creator × category | Once after month close |
| Q2 | Monthly input per creator: tier and contract at month start, suspended or not, videos published, last month's payout, dominant category | creator | Once after month close |
| Q3 | Solver input for one parameter set: bonus $\beta$, weighted views $W$, protected creators and their floors, last month's RPM | category; protected creator × category | Every parameter change |
| Q4 | Evaluate a payout run (DSS, B1, B2): payout and top-up per creator, all payout KPIs | run; creator | Every parameter change |
| Q5 | Compare payout runs side by side: KPI table and RPM table | run × KPI; run × category | Review meeting |
| Q6 | Income change by tier and by dominant category: median, 10th percentile, count below floor | run × tier; run × category | Review meeting |
| Q7 | Explain one creator's payout: views, fraud removed, held views, bonus, merit per category, top-up reason, audit adjustment | creator × category | On request |
| Q8 | Audit adjustments $A_i$ from audits revised after payment | creator (× day for detail) | Once after month close |
| Q9 | Data-quality gate: unmapped categories > 2%, pending-audit share, per-mille unit check, budget sum, sentinel values | check | Before every approval |
| Q10 | Tier-1 churn per quarter | quarter | Quarterly |
| Q11 | Approve a payout run and export the payout file to Finance | creator | Monthly |
| Q12 | Exposure baseline per segment: $x^0_g$, $w_g$, $p_g$, creators, NEW share, $s^{\max}_{new}$ | segment × month | Before Plan |
| Q13 | Exposure plan and trade-off table for several $s_{new}$ and $\psi$: impressions, income change per segment, forecast top-up, watch time, feasibility | scenario × segment | Before Plan |
| Q14 | Plan vs actual: planned vs delivered impressions; forecast vs actual payout per segment | segment × month | Review |
| Q15 | New-creator cohort: impressions received, videos posted, income, graduated or not | creator × month | Review |

Q3 to Q7 and Q13 are interactive (under 2 seconds). They read only monthly pre-aggregated data, never row-level events.

---

## 8. Data

### 8.1 Data requirements (input for the source-team schemas)

| Needed for | Field | Source | Grain | Note |
| --- | --- | --- | --- | --- |
| Gross qualified views | `qualified_views_gt_5s` | Video Analytics | video × day | ICT day; frozen at month close |
| Engagement bonus | `avg_completion_rate`, `raw_views` | Video Analytics | video × day | Store sum of rate × views and sum of views; never average averages |
| Category | `creator_id`, `raw_category_id`, mapping table `raw_category_id` → standard category | Video Analytics, Reference | video × day | Unmapped goes to GENERAL |
| Videos published | `video_id`, `creator_id`, `published_at` | Video Analytics | video | **Missing in the current source** |
| Fraud and suspension | `account_status`, `invalid_traffic_ratio` | Trust & Safety | creator × day | No row means not audited yet |
| Audit revisions | `recorded_at` per audit version | Trust & Safety | creator × day × version | **Missing**: needed for held-view release and audit adjustment |
| Tier and contract | `tier`, `contract_status`, `valid_from`, `valid_to` | Creator CRM | creator × version (SCD2) | Version valid at month start |
| NEW segment | `joined_date` | Creator CRM | creator | |
| Last month's payout | `payout_vnd`, `topup_vnd` | Finance | creator × month | NULL = new creator |
| RPM history | `rpm_vnd` per category of every approved run | DSS | run × category | **Missing at Finance**: the DSS keeps it |
| Paid views and bonus per run | net views paid and $\beta_{i,c}$ applied | DSS | run × creator × category × day | For audit adjustment |
| Parameters | All parameters of §4.3 and §5.3, who set them | DSS UI | parameter version | Immutable once used |
| $x^0_g$ | `impressions`, `clicks` | Content Distribution | video × day | |
| $w_g$ | `qualified_watch_seconds` | Video Analytics | video × day | |
| Plan vs actual | `planned_impressions`, `delivered_impressions` | Content Distribution | segment × day | |

### 8.2 DSS tables for the exposure part

The creator dimension must carry `joined_date`. Tables for the Plan and Review steps:

| Table                        | Grain           | Main columns                                                                                                                                                                                |
| ---------------------------- | --------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `dim_segment`                | segment         | `segment_sk`, `segment_code` (NEW, T1, T2, T3), `rule_text`                                                                                                                                 |
| `fact_impression_daily`      | creator × day   | `date_sk`, `creator_dk`, `impressions`, `clicks`, `qualified_watch_ms`                                                                                                                      |
| `fact_segment_month`         | segment × month | `month_sk`, `segment_sk`, `creators`, `impressions`, `watch_hours`, `merit_vnd`, `watch_per_k_impr`, `payout_per_k_impr` (answers Q12)                                                      |
| `exposure_plan`              | plan            | `plan_sk`, `month_sk`, `s_new`, `tenure_days`, `psi`, `lambda_max`, `total_impressions`, `solver_status`, `status`, `created_by`, `approved_by`, `approved_ts`                              |
| `fact_exposure_plan_segment` | plan × segment  | `plan_sk`, `segment_sk`, `baseline_impressions`, `planned_impressions`, `multiplier`, `forecast_merit_vnd`, `forecast_topup_vnd`, `forecast_watch_hours`, `income_change_pct` (answers Q13) |
| `fact_exposure_delivered`    | segment × day   | `date_sk`, `segment_sk`, `planned_impressions`, `delivered_impressions` (answers Q14)                                                                                                       |

Segment is computed per month from `joined_date` and the tier at month start. It is not stored on the creator dimension, because $\tau_{new}$ is a parameter.

---

## 9. Synthetic data and evaluation (short)

- **Data:** about 2,000 creators, 6 months, 5 categories, about 15% NEW, power-law traffic, a Tết surge in ENT, fraud in about 3% of creators, about 10% of creator-days still pending audit at close, about 1% unmapped categories. Fixed random seed.
- **Known truth:** the generator uses a saturating response (views grow slower than impressions, more so for NEW). This lets us measure the error of the proportional assumption in §4.4.
- **Experiments:**
  1. Payout: B1 / B2 / DSS on the payout KPIs (§5.4) over several months.
  2. Exposure: LP plan vs two baselines.
     - E0: keep last month's split.
     - E1: take the extra NEW traffic from every segment in proportion.

     Compare on watch time, top-up and income change per segment.

  3. Trade-off curves: sweep $s_{new}$ (10% to $s^{\max}_{new}$) and $\psi$ (0.7 to 0.95).
  4. Forecast error per segment (plan vs generator truth).
  5. Data quality: detection rate of injected defects (Q9).
  6. Scalability: query and solver time at 1x and 10x data.

---

## 10. Out of scope (later extensions)

| Extension                                                                 | Why later                                                                    |
| ------------------------------------------------------------------------- | ---------------------------------------------------------------------------- |
| Per-category traffic (segment × category variables, category demand band) | 20 variables instead of 4; needs viewer demand per category                  |
| Separate bands per segment ($\psi_g$, $\lambda^{\max}_g$)                 | One band is easier to review; per-segment bands are a direct extension of X3 |
| Top-up inside the exposure LP                                             | Needs one variable per protected creator and a penalty weight                |
| Mid-month projection and alerts                                           | Needs a forecasting model                                                    |
| Audit prioritization under capacity                                       | Needs a fraud-risk score; the sort-by-value rule from v1 is ready if added   |
| Joint optimization of money and traffic                                   | Bilinear; v2 links them sequentially (Plan, then Pay)                        |
