# Creator Resource Allocation DSS: Specification v2 (simplified)

**Project:** Decision support system on a data warehouse for a short-video platform.

> **Changelog note (2026-11-09, aligned with the implementation and the slide deck).** The specification now follows the implemented system and slides 6 to 11: (1) the audit adjustment is **inside** the budget, Σ P_i = B_d, and the floor applies to the pay **including** the adjustment; (2) the upper band of the Plan LP is fixed at **1.2** and is no longer a parameter; (3) the NEW threshold is fixed at **90 days** and the segment is stored on every creator version (`dim_creator.segment`); (4) the total traffic T of the Plan LP comes from the **capacity forecast** of Content Distribution, not from last month's total; (5) the Plan LP uses the slide units (million impressions, seconds and VND per impression); (6) three roles use the system: **Analyst, Approver, Finance**; (7) one **versioned policy** holds both the Pay and the Plan settings; (8) the quality gate has the six checks of slide 25. Sections 2.3, 3, 4, 5.1, 5.3, 7 to 9 are updated accordingly. Implementation details: [docs/model-management.md](docs/model-management.md), [docs/data-management.md](docs/data-management.md), [dw-schema.md](dw-schema.md).

---

## TL;DR

- **What we decide every month:** how much **traffic** (feed impressions) and how much **money** creators get.
- **Traffic (Plan step, before the month).** A small linear program with **4 decision variables**: the number of impressions for each creator segment.
  - Segments: NEW, T3, T2, T1.
  - It maximizes viewers' watch time.
  - It must:
    - use exactly the forecast total traffic,
    - give new creators at least a minimum share,
    - keep every established segment within a band around last month's traffic (lower band ψ, upper band 1.2),
    - keep forecast payout within budget.
- **Money (Pay step, after the month).** The DSS chooses the price per 1,000 qualified views (RPM) for each of the 5 categories, plus a top-up for protected Tier-1 creators. Spend is exactly the budget (audit adjustments included), and no protected creator drops more than 10%.
- **Why:** traffic drives views, and views drive money. Giving new creators more traffic takes views from established creators. Some of them may fall under their floor, and the platform then pays the gap in cash. The Plan step shows this cost before the month starts. The Pay step settles it after.
- **The decision maker turns two knobs:** the minimum NEW share s_new and the lower band ψ. The DSS shows a trade-off curve and table: watch time, income change per segment, forecast top-up, feasibility; and it answers questions backwards (goal-seeking).
- **Review step:** compare the plan with what actually happened, then recalibrate.

---

## 1. What changed from v1

| Topic                 | v1                                                                                                                                   | v2                                                                                                  |
| --------------------- | ------------------------------------------------------------------------------------------------------------------------------------ | --------------------------------------------------------------------------------------------------- |
| Exposure variables    | About 20 multipliers $\lambda_{g,c}$ (segment × category) + about 130 forecast top-ups + overrun slack $\xi$                         | **4 impressions** $x_s$, one per segment                                                            |
| Exposure constraints  | 7 families (total, NEW share, watch-time guardrail, category demand band, floors with top-up, budget with slack, per-segment bounds) | **4** (total, NEW share, one band for established segments, budget)                                 |
| Exposure parameters   | $I_{tot}, s_{new}, \tau_{new}, \delta, \psi_g$ (×4), $\lambda^{\max}_g$ (×4), $\theta$, $M$, $\epsilon$                              | $s_{new}, \psi$ (the NEW threshold of 90 days and the upper band 1.2 are fixed)                     |
| Category in exposure  | Planned per category                                                                                                                 | Not planned: each segment keeps its category mix                                                    |
| Top-up in exposure LP | Variables with a penalty weight                                                                                                      | Computed after the LP and reported (the Pay step decides it)                                        |
| Payout model          | Simplified (fixed 10% bonus, one-stage LP, no release of held views)                                                                 | Full model (§5): graded engagement bonus, two-stage LP, release of held views, audit adjustment inside the budget |
| Modules               | P0, P1, P2, P3, P4                                                                                                                   | Plan (= simplified P1), Pay (= P3), Review (= P4); P0 and P2 moved to later extensions              |
| Queries               | Q1 to Q16                                                                                                                            | Q1 to Q15, all listed in §7                                                                         |

---

## 2. Business problem

### 2.1 Context

- The platform pays creators monthly from a fixed fund (5 bn VND; 4% held back for late fraud, 4.8 bn VND distributed). Payout is driven by qualified views (watched at least 5 seconds).
- The recommender decides who gets impressions. Established creators get most of the traffic, while new creators struggle to be discovered (cold start).
- The platform wants to give new creators a real chance without breaking its promise to Tier-1 creators, without hurting viewers' watch time, and without overspending.

### 2.2 The decision

> Before each month: **how many impressions should each creator segment get?**
> After each month: **which RPM per category and which top-ups?**

### 2.3 Who decides

Three roles use the system (slide 14):

| Role | Decision right | Uses the DSS to |
| --- | --- | --- |
| Analyst (Lan) | **Responsible**: prepares plans and payouts | Set the policy, run the Plan and Pay models, try scenarios and goal-seeking, check the baselines, run the month, load and freeze the data, submit results |
| Approver (Minh) | **Accountable**: approves one exposure plan and one payout run per month | Compare runs side by side, explain any payout, approve or reject |
| Finance (Hoa) | Pays creators from the approved file | Pay the approved run, download the payout file |

The approver cannot decide on an item they created, and a payout run can be approved only when its data passed the quality gate. Other stakeholders stay outside the system: the Content Distribution team applies the approved plan in the recommender; Trust & Safety produces the fraud audits; Content & Partnership manages creator relations and tiers; creators receive payout explanations.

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
 PLAN (exposure LP)          RECOMMENDER applies           PAY (payout LP)           REVIEW
 impressions per    ------>  the approved plan  ------>    RPM + top-ups   ------>  plan vs actual,
 segment                                                   approved, paid           KPIs, cohort of NEW
```

| Step            | Question                   | Method                   | Output                                      |
| --------------- | -------------------------- | ------------------------ | ------------------------------------------- |
| **Plan**        | Impressions per segment?   | LP with 4 variables (§4) | Approved exposure plan                      |
| **Recommender** | Serve the plan             | Recommender (simulated in the demonstration) | Delivered traffic in the sources |
| **Pay**         | RPM per category, top-ups? | Two-stage LP (§5)        | Approved payout run, paid by Finance        |
| **Review**      | Did the plan work?         | Queries Q14, Q15         | Dashboard, recalibrated baseline            |

---

## 4. Plan: exposure LP

### 4.1 Segments

| Segment    | Rule (at month start)                                       |
| ---------- | ----------------------------------------------------------- |
| NEW        | Joined less than 90 days ago (fixed threshold)              |
| T1, T2, T3 | Otherwise, the creator's tier (SCD2 version at month start) |

The segment is stored on every version of `dim_creator`; when a creator reaches day 90 the ETL opens a graduation version, so the segment of any day is a lookup. Segment only matters for **traffic**. Payout protection is decided by the rules alone (Tier-1 at month start, active, at least $n_{\min}$ videos, paid last month). A creator can therefore be NEW for traffic and still protected for payout, and the two rules never conflict.

### 4.2 Data (3 numbers per segment from the last full month, queries Q12 and Q13)

| Symbol  | Meaning                                                                    | Unit |
| ------- | -------------------------------------------------------------------------- | ---- |
| $L_s$   | Impressions of segment $s$ last month                                     | million impressions |
| $w_s$   | Watch time per impression last month                                     | seconds |
| $p_s$   | Payout per impression at last month's approved RPM (merit only)           | VND |
| $T$     | This month's total impressions: Content Distribution's capacity forecast, summed over surfaces | million impressions |
| $B$     | Distributable budget                                                       | million VND |

With impressions in millions and $p_s$ in VND per impression, $p_s x_s$ is in million VND and $w_s x_s$ in million seconds, the units of slides 9 and 10.

### 4.3 Model

**Variables:** $x_s$ = million impressions of segment $s$ this month, for $s \in \{\text{NEW}, \text{T3}, \text{T2}, \text{T1}\}$.

**Objective:** maximize total watch time

$$
\max \sum_s w_s \, x_s
$$

**Constraints:**

| #   | Constraint                                                                                       | Meaning                                                                      |
| --- | ------------------------------------------------------------------------------------------------ | ---------------------------------------------------------------------------- |
| C1  | $\sum_s x_s = T$                                                                                 | Total traffic is fixed: giving to one segment takes from another             |
| C2  | $x_{\text{NEW}} \ge s_{new} \cdot T$                                                             | New creators get at least the minimum share                                  |
| C3  | $\psi \, L_s \le x_s \le 1.2 \, L_s$ for $s \in \{\text{T1}, \text{T2}, \text{T3}\}$            | Established segments stay within a band around last month (e.g. 80% to 120%) |
| C4  | $\sum_s p_s \, x_s \le B$                                                                        | Forecast payout at last month's RPM fits the budget                          |

**Parameters (set by the decision maker in the policy):**

| Symbol           | Meaning                             | Default |
| ---------------- | ----------------------------------- | ------- |
| $s_{new}$        | Minimum NEW share of impressions    | 10%     |
| $\psi$           | Lower band for established segments | 0.8     |

The NEW threshold (90 days) and the upper band (1.2) are fixed. $B$ comes from the policy (§5.3); the RPM is that of the last approved payout run.

### 4.4 From segment plan to creator forecast

After solving, every creator's views are assumed to scale with their segment's traffic, $m_s = x_s / L_s$:

- forecast merit of a protected creator $i$ = last month's merit × $m_{s(i)}$;
- forecast top-up $= \sum_i \max(0, F_i - \text{forecast merit}_i)$ over last month's protected creators, with $F_i = \varphi \cdot$ last month's pay;
- a **top-up risk** flag is raised when $x_{\text{T1}} < \varphi \, L_{\text{T1}}$.

The top-up is **reported, not decided** here. The Pay step decides it after the month, on real views. Two simplifications keep the LP at 4 variables:

1. Views scale proportionally with traffic. This holds near last month's level, which is why C3 has an upper band. The simulated world saturates instead (views grow as $m_s^{\alpha_s}$ with $\alpha_s$ from 0.6 to 0.9); fitting a saturating curve and measuring the forecast error is future work (Gap 1 of slide 28).
2. Top-up is left out of C4. When protected creators lose traffic, the reported top-up shows the cost.

### 4.5 Feasibility

The LP has no solution when the constraints cannot hold together. Two cases occur:

- $s_{new}$ is so high that cutting every established segment to $\psi$ still does not free enough traffic. The maximum feasible NEW share is

$$
s^{\max}_{new} = 1 - \frac{\psi \sum_{s \ne \text{NEW}} L_s}{T}
$$

  The DSS shows this number next to the $s_{new}$ input, so such scenarios are flagged before solving.
- The forecast traffic $T$ is so much larger than last month's that paying for it at last month's rates exceeds the budget even with every established segment at its band floor. This happens in the Tết month of the demonstration: February's $T$ is 1,621.0 M impressions against January's 1,245.1 M (+30%), and a plan exists only for $\psi \le$ about 0.64. The February plan stays a draft and the month runs on organic traffic.

### 4.6 Worked example (slides 10 and 11)

Three segments, one creator each: A, Tier 1 and protected (last month 6.0 M impressions, last pay 30.0 mVND, floor 27.0 mVND); B, Tier 2 (3.0 M impressions, last pay 12.0 mVND); C, NEW (1.0 M impressions). $T$ = 10 M impressions, $B$ = 45 mVND, $\psi = 0.8$, upper band 1.2.

| Segment | $L_s$ (M) | $w_s$ (s per impression) | $p_s$ (VND per impression) | Last pay (mVND) | Floor (90%) |
| ------- | --------: | -----------------------: | -------------------------: | --------------: | ----------: |
| T1 (A)  | 6.0       | 6                        | 5                          | 30.0            | 27.0        |
| T2 (B)  | 3.0       | 5                        | 4                          | 12.0            | none        |
| NEW (C) | 1.0       | 3                        | 3                          | 3.0             | none        |

LP optimum for several $s_{new}$:

| $s_{new}$ | Impressions T1 / T2 / NEW (M) | A payout (+ top-up) | B payout   | C payout | Total | Watch time (M s) | Note                                            |
| --------- | ----------------------------- | ------------------- | ---------- | -------- | ----: | ---------------: | ----------------------------------------------- |
| 10%       | 6.0 / 3.0 / 1.0               | 30.0 (0%)           | 12.0 (0%)  | 3.0      |  45.0 |      54.0 (0%)   | Budget C4 binds                                 |
| 15%       | 6.1 / 2.4 / 1.5               | 30.5 (+1.7%)        | 9.6 (−20%) | 4.5      |  44.6 |   53.1 (−1.7%)   | T2 cut to its band floor; T1 even gains         |
| 20%       | 5.6 / 2.4 / 2.0               | 28.0 (−6.7%)        | 9.6 (−20%) | 6.0      |  43.6 |   51.6 (−4.4%)   |                                                 |
| 25%       | 5.1 / 2.4 / 2.5               | 25.5 + 1.5 (−10%)   | 9.6 (−20%) | 7.5      |  44.1 |   50.1 (−7.2%)   | A under floor: forecast top-up 1.5              |
| 30%       | infeasible                    |                     |            |          |       |                  | $s^{\max}_{new} = 1 - 0.8 \times 9/10 = 28\%$   |

Effect of the band at $s_{new}$ = 15%:

| $\psi$ | Impressions T1 / T2 / NEW (M) | A payout     | B payout    | Watch time (M s) |
| ------ | ----------------------------- | ------------ | ----------- | ---------------- |
| 0.8    | 6.1 / 2.4 / 1.5               | 30.5 (+1.7%) | 9.6 (−20%)  | 53.1 (−1.7%)     |
| 0.9    | 5.8 / 2.7 / 1.5               | 29.0 (−3.3%) | 10.8 (−10%) | 52.8 (−2.2%)     |

What the decision maker reads from this:

1. **Maximizing watch time favors established creators.** T1 converts impressions into watch time best (6 vs 5 seconds per impression), so the LP takes traffic from T2 first, down to its band floor, and may even give T1 more. $\psi$ is the fairness knob: raising it from 0.8 to 0.9 halves T2's loss for 0.5% of watch time.
2. **Cash cost appears late.** Up to 20% no top-up is needed. At 25% the protected creator falls under the floor.
3. **Hard limit.** With $\psi = 0.8$, NEW cannot get more than 28%.
4. **Spend falls.** NEW converts impressions into fewer paid views, so total forecast spend drops below $B$. In the Pay step, the payout optimizer will raise RPM to spend the full budget, which recovers part of everyone's loss.
5. **Asked backwards.** The smallest $\psi$ that keeps T2's loss at −10% with $s_{new}$ = 15% is **0.90**; the largest $s_{new}$ with no forecast top-up at $\psi$ = 0.8 is **22%** (T1 / T2 / NEW = 5.4 / 2.4 / 2.2, A's forecast merit exactly 27.0).

All numbers of this example are reproduced by the tests `be/tests/test_solver.py` and `be/tests/test_modeling.py`.

---

## 5. Pay: payout optimization

### 5.1 Model in words

- **Net views:** net qualified views (watched ≥ 5 s) per creator and category. Fraud is removed **day by day** with the invalid-traffic ratio of that creator-day as known at the snapshot cut-off τ, never with a monthly average. Views of days still waiting for audit are held, then paid in a later month once audited. Days of a suspended account are blocked.
- **Engagement bonus:** $\beta_{i,c}$ grows linearly from 0 to $\beta_{\max}$ as the view-weighted completion rate goes from $CR_0$ to $CR_1$. Weighted views: $W_{i,c}$ = net thousand views × $(1 + \beta_{i,c})$.
- **Payout:** $P_i$ = merit ($\sum_c r_c W_{i,c}$) + top-up $t_i$ + audit adjustment $A_i$.
  - $A_i$ settles earlier months whose audit changed after payment. It is negative for a claw-back and positive for a repayment. It is computed when the month is frozen and stored in the snapshot.
  - Following slide 7, $A_i$ is **inside** the budget: $\sum_i P_i = B_d$, and every creator of the snapshot receives $A_i$, eligible or not.
- **Two-stage LP:**
  1. minimize total top-up $U$;
  2. among almost-equal solutions ($U \le (1 + \varepsilon) U^*$), minimize $\delta$, the largest relative change of any RPM against last month: $|r_c - q_c| \le \delta \, q_c$.
- **Constraints:**
  - total payout = $B_d$ (audit adjustments included);
  - protected creators get at least their floor $F_i = \lceil \varphi \, P^{\text{prev}}_i \rceil$, where the pay compared with the floor **includes** $A_i$;
  - $r_{\text{EDU}} \ge \mu \cdot r_{\text{GENERAL}}$;
  - $r_c \ge r_{\min}$.
- **Rounding:** pay is rounded to whole VND by the largest-remainder method, so the total equals $B_d$ to the VND.
- **Comparison baselines:**
  - B1: keep last month's RPM; the total floats.
  - B2: scale last month's RPM by one factor $(B_d - \sum_i A_i) / \sum_c q_c V_c$ so the total fits $B_d$.

$P^{\text{prev}}_i$ is last month's gross pay as recorded by Finance: when Finance pays an approved run, the payslips are written into the Finance source and return to the warehouse through the ETL.

### 5.2 Who is paid, who is protected

| Group | Rule |
| --- | --- |
| Paid | Contract ACTIVE at month start and no SUSPENDED day in the month |
| Protected (has a floor) | Paid, Tier-1 at month start, at least $n_{\min}$ videos published in the month, and paid last month |

### 5.3 Policy parameters

One versioned policy per month holds the Pay and the Plan parameters. A version is immutable; every change is saved as a new version, and every run and plan records the version it used.

| Symbol | Meaning | Default |
| --- | --- | --- |
| fund | Monthly fund | 5,000,000,000 VND |
| $\rho$ | Reserve held back for late fraud; $B_d$ = fund × $(1-\rho)$ | 4% ($B_d$ = 4.8 bn VND) |
| $\varphi$ | Floor as a share of last month's payout | 90% |
| $n_{\min}$ | Videos per month to be protected | 8 |
| $\mu$ | Education priority: $r_{\text{EDU}} \ge \mu \cdot r_{\text{GENERAL}}$ | 1.2 |
| $r_{\min}$ | Minimum RPM of any category | 5,000 VND |
| $\beta_{\max}$ | Maximum engagement bonus | 0.20 |
| $CR_0$, $CR_1$ | Completion-rate range mapped to bonus 0 to $\beta_{\max}$ | 0.30, 0.70 |
| $\varepsilon$ | Top-up tolerance for the second LP stage | 0.01 |
| $\psi$ | Lower band of the Plan LP | 0.8 |
| $s_{new}$ | Minimum NEW share of the Plan LP | 10% |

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
| Pending-audit share | Held views / gross qualified views | Warn above 10% |

The first five are stored per run (Q4, with the counts of protected creators and creators paid); income change comes from Q6, Tier-1 churn from Q10 and the pending-audit share from the quality gate (Q9). The decision cycle time can be read from the decision log; it is not computed as a KPI.

In the demonstration history the merit share of the DSS run is 96.1% in February (189 mVND of top-up after the Tết surge) and between 91.0% and 98.3% in March to May.

---

## 6. Review

| Metric             | Meaning                                                                                          |
| ------------------ | ------------------------------------------------------------------------------------------------ |
| Plan compliance    | Delivered vs planned impressions per segment (Q14)                                               |
| Forecast error     | Forecast vs actual payout per segment (Q14)                                                      |
| Baseline update    | Actual $L_s$, $w_s$, $p_s$ per segment become next month's data (Q12)                            |
| Graduation rate    | Share of a NEW cohort reaching ≥ $n_{\min}$ videos per month and a minimum income within 90 days (Q15) |
| Concentration      | Traffic share of the top 10% creators and Gini of impressions (X2)                               |
| Cost of the policy | Forecast top-up per percentage point of $s_{new}$ (what-if sweep on the Plan page)               |

---

## 7. Queries

| ID | Question | Result grain | When |
| --- | --- | --- | --- |
| Q1 | Monthly input per creator × category: gross qualified views, views removed as fraud, views held (pending audit), views blocked (suspended), views released from earlier months, net views, completion-rate sums | creator × category | Once after month close (snapshot) |
| Q2 | Monthly input per creator: tier, segment and contract at month start, suspended or not, videos published, last month's payout, dominant category, audit adjustment $A_i$ frozen at τ | creator | Once after month close (snapshot) |
| Q3 | Solver input for one parameter set: bonus $\beta$, weighted views $W$, eligible and protected creators and their floors, last month's RPM, audit adjustments | creator × category; category; creator | Every parameter change |
| Q4 | KPIs of a payout run (DSS, B1, B2) | run × KPI | After every run |
| Q5 | Compare payout runs side by side: KPI table and RPM table | run × KPI; run × category | Review meeting |
| Q6 | Income change by tier and by dominant category: median, 10th percentile, count below floor | run × tier; run × category | Review meeting |
| Q7 | Explain one creator's payout: views, fraud removed, held and released views, bonus, merit per category, top-up reason, audit adjustment | creator × category | On request |
| Q8 | Audit adjustments $A_i$ from audits revised after payment (explanation of the frozen value) | creator | On request |
| Q9 | Data-quality gate, six checks: events without a known creator, view counts consistent between layers, unmapped categories over 2%, reasonable budget, pending-audit share over 10%, duplicate run identifiers | check | When the month is frozen; required before approval |
| Q10 | Tier-1 churn per quarter | quarter | Quarterly |
| Q11 | Export the payout file of an approved run (the approval itself is recorded in the application database) | creator | Monthly |
| Q12 | Exposure baseline per segment: creators, impressions, watch time, merit at the approved rates | segment × month | Before Plan |
| Q13 | Plan inputs ($L_s$, $w_s$, $p_s$, $T$, $s^{\max}_{new}$) and the segment rows of saved plans | segment; plan × segment | Before Plan |
| Q14 | Plan vs actual: planned vs delivered impressions; forecast vs actual payout per segment | segment × month | Review |
| Q15 | New-creator cohort: impressions received, videos posted, income, graduated or not | creator | Review |

Q3 to Q7 and Q13 are interactive (under 2 seconds). They read only monthly pre-aggregated data, never row-level events. The SQL of every query is in [dw-schema.md](dw-schema.md) §5.

---

## 8. Data

### 8.1 Data requirements (input for the source-team schemas)

| Needed for | Field | Source | Grain | Note |
| --- | --- | --- | --- | --- |
| Gross qualified views | `views_5s` | Video Analytics (`video_daily_stats`) | video × day | Vietnam day; frozen at the cut-off |
| Engagement bonus | `avg_watch_pct`, `views_total` | Video Analytics | video × day | Stored as sum of rate × views and sum of views; never average averages |
| Category | `category_id` of the video, mapping table raw code → standard category | Video Analytics, Reference | video | Unmapped goes to GENERAL (flagged) |
| Videos published | `video_id`, `owner_id`, `upload_ts` | Video Analytics (`video_catalog`) | video | Present |
| Fraud and suspension | `Verdict`, `IvtPct` | Trust & Safety | creator × day | No row means not audited yet |
| Audit revisions | `Revision`, `AuditedAtLocal` per audit version | Trust & Safety | creator × day × revision | Present: needed for held-view release and audit adjustment |
| Tier and contract | `tier_name`, `status` | Creator CRM | creator (overwritten) | History built by the warehouse (SCD2) |
| NEW segment | `joined_at` | Creator CRM | creator | NEW for 90 days |
| Last month's payout | `gross_amount`, `topup_amount` | Finance | creator × month | Written by Finance when it pays an approved run |
| Fund | `fund_amount`, `reserve_pct` | Finance (`fund_budget`) | month | Checked by the quality gate |
| RPM history | `rpm_vnd` per category of every approved run | DSS | run × category | Kept by the DSS |
| Paid views and rate per run | net views settled and rate including $\beta_{i,c}$ | DSS (settlement ledger) | run × creator × category × day | For release and audit adjustment |
| Parameters | All parameters of §5.3, who set them | DSS (policy) | policy version | Immutable once saved |
| $L_s$ | `impressions` | Content Distribution (`impression_daily`) | video × day | |
| $w_s$ | `watch_sec_total` | Video Analytics | video × day | |
| $T$ | `forecastImpr` | Content Distribution (`capacity_forecast`) | month × surface | |
| Plan vs actual | planned impressions (DSS), delivered impressions (Content Distribution) | DSS, Content Distribution | segment × month | Delivered traffic aggregated by segment at month start |

### 8.2 DSS tables for the exposure part

| Table | Grain | Main columns |
| --- | --- | --- |
| `dim_creator` | creator version | `creator_key`, `tier`, `segment` (NEW for 90 days, then the tier), `joined_date`, `valid_from`, `valid_to` |
| `fact_creator_category_daily` | creator version × category × day | `impressions`, `watch_time`, views |
| `mart_segment_month` | segment × month | `creators`, `impressions`, `watch_time`, `merit_vnd`; $L_s$, $w_s$, $p_s$ in slide units (answers Q12) |
| `fact_capacity_forecast_month` | month × surface | `forecast_impressions` ($T$) |
| `exposure_plan` (application database) | plan | `plan_id`, `month_key`, policy version, `s_new`, `psi`, `total_impressions_m`, `s_new_max`, `solver_status`, `watch_time_s`, `forecast_topup_vnd`, `status`, who created and decided |
| `dss_exposure_plan_segment` | plan × segment | $L_s$, $w_s$, $p_s$, planned $x_s$, change, band flags, forecast watch time, last and forecast pay, forecast top-up, top-up risk (answers Q13) |

Delivered traffic for Q14 is computed from `fact_creator_category_daily` with the segment at month start; no separate delivered-traffic table is needed.

---

## 9. Synthetic data and evaluation (short)

- **Data:** 2,000 creators at the start, about 5% joiners per month, 6 months (January to June 2026), 5 categories, about 10% of impressions to NEW, a Tết surge between 10 and 25 February (Entertainment × 1.8, Music × 1.5, General × 1.3), fraud spikes for 3% of creators, audits one to thirteen days late with 1% revised fifteen days later, about 2% of qualified views pending audit at the cut-off, 0.5% unmapped category codes. Fixed random seed. Details: [docs/simulation.md](docs/simulation.md).
- **Known truth:** the generator uses a saturating response (views grow slower than impressions, more so for NEW). This lets us measure the error of the proportional assumption in §4.4.
- **Experiments:**
  1. Payout: B1 / B2 / DSS on the payout KPIs (§5.4) over several months. **Done** (bootstrap, January to May; February: B1 131.85% of budget, B2 50 creators below the floor, DSS 100.00% and 0).
  2. Exposure: LP plan vs two baselines.
     - E0: keep last month's split.
     - E1: take the extra NEW traffic from every segment in proportion.

     Compare on watch time, top-up and income change per segment. *Not implemented.*

  3. Trade-off curves: sweep $s_{new}$ and $\psi$. **Done** (Plan page, what-if sweep).
  4. Forecast error per segment (plan vs generator truth). Reported on the Review page; fitting a saturating curve is future work (Gap 1).
  5. Data quality: detection of injected defects. **Done** through `stg_rejected` and the six-check gate (Q9).
  6. Scalability: query and solver time at 1x and 10x data. 1x measured (ETL 3 to 4 s per month, LPs in milliseconds); 10x is future work.

---

## 10. Out of scope (later extensions)

| Extension                                                                 | Why later                                                                    |
| ------------------------------------------------------------------------- | ---------------------------------------------------------------------------- |
| Per-category traffic (segment × category variables, category demand band) | 20 variables instead of 4; needs viewer demand per category                  |
| Separate bands per segment ($\psi_s$, upper band per segment)             | One band is easier to review; per-segment bands are a direct extension of C3 |
| Top-up inside the exposure LP                                             | Needs one variable per protected creator and a penalty weight                |
| Saturating response in the forecast (Gap 1)                               | Needs a curve fitted on past months and a measured forecast error            |
| Floor on a 3-month average, top-ups capped by the reserve (Gap 2)         | Needs a comparison of both floor rules over the replayed history             |
| Mid-month projection and alerts                                           | Needs a forecasting model                                                    |
| Audit prioritization under capacity                                       | Needs a fraud-risk score; the sort-by-value rule from v1 is ready if added   |
| Joint optimization of money and traffic                                   | Bilinear; v2 links them sequentially (Plan, then Pay)                        |

The complete list of known limitations is in [docs/limitations.md](docs/limitations.md).
