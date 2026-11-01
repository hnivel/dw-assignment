# Creator Resource Allocation DSS: Master Specification

**Project:** Decision support system on a data warehouse / lakehouse for a short-video platform (Zalo Video / TikTok style)
**Document status:** v0.1 draft for the team meeting. It extends `step-1.md` (creator payout optimization) and covers Steps 1 to 3 of our plan (problem modeling and query requirements, DSS schema, source-team schemas), plus a first sketch of Step 4 (architecture).
**Language:** English. All numbers in examples are invented for illustration unless a reference is given.

---

## 0. How to read this document

| If you want to know... | Read |
| --- | --- |
| What problem we solve and for whom | §1, §2, §4 |
| Why we designed it this way (industry and literature) | §3 |
| The formulas (what the solver computes) | §6, §7 |
| What the DSS must be able to answer (queries) | §9 |
| What data we need and where it comes from | §10, §13 |
| Warehouse tables | §12 |
| What we still have to decide | §17 |

What is **new** compared with `step-1.md`:

| Item | Status |
| --- | --- |
| Payout optimization (RPM per category + top-up) | **Kept unchanged** (module P3) |
| Exposure (traffic) allocation across creator segments | **New** (module P1) |
| Mid-month projection and early warning | **New** (module P2) |
| Impact review of exposure decisions | **New** (module P4) |
| Audit prioritization under limited audit capacity | **New, optional** (module P0) |

---

## 1. Executive summary

Every month the platform has two scarce resources to give to creators:

1. **Money:** a fixed distributable budget $B_d$, split through RPM per category and a top-up for protected creators.
2. **Traffic:** a limited number of For-You-feed impressions, split across creator segments (new creators, small, mid-tier, top-tier) and categories.

Today these are decided separately, by different teams, with different data. They are tightly coupled:

- A creator's payout is $\sum_c r_c W_{i,c}$, and $W_{i,c}$ (qualified, merit-weighted views) is a *result of the exposure the creator received*.
- Moving traffic to new creators lowers the views of established creators, which can push protected Tier-1 creators below their 90% floor and force a **top-up** (cash).
- Cash and traffic are partly **substitutes** for meeting a creator's floor, and both are distorted by **fraud** and by **audit delays**.

The DSS gives one decision maker, the **Head of Creator Ecosystem**, a single monthly workflow: plan traffic, project spend, optimize payout, and review impact, with explicit trade-off views (what does giving new creators X% more traffic cost in watch time, in top-up, in other creators' income?).

---

## 2. Business problem definition

### 2.1 Organizational context

- The platform is a video-sharing service inside a super-app (Zalo Video is the reference). Its supply of content comes from creators; its demand is viewers. Creator supply is concentrated: established creators capture most traffic and most payout, new creators struggle to be discovered (the cold-start and "rich get richer" problem).
- The platform runs a **monthly creator reward program**: payout is computed from qualified views and RPM (revenue per 1,000 qualified views), with a fixed budget, a protection rule for top creators, and an education-priority policy.
- The recommendation and distribution system decides who gets impressions. It is owned by a different team (Content Distribution) from the one that owns creator money (Content & Partnership with Finance).
- Fraudulent traffic is audited by Trust & Safety, with limited capacity. Unaudited traffic cannot be paid in the current month.

### 2.2 Decision makers and stakeholders

See §4 for the full table. In short: the **Head of Creator Ecosystem** decides; Content Distribution, Finance, Trust & Safety, and Content & Partnership are consulted and execute.

### 2.3 The decision

> For the coming month, given a fixed budget and limited traffic, **how much traffic and how much money should each creator segment and category receive**, so that content supply and viewer value are maximized, established creators are protected as promised, new creators get a real chance, and spend stays within budget?

Decision outputs (what humans approve):

| Output | Unit |
| --- | --- |
| Exposure plan: impressions (or share) per segment × category | impressions |
| RPM per category | VND per 1,000 qualified views |
| Top-up per protected creator | VND |
| Policy parameters used (and who set them) | various |

### 2.4 Expected goals

| Goal | How we measure it |
| --- | --- |
| G1. Stay within budget | Total payout / $B_d$ between 99.5% and 100% |
| G2. Keep promises to protected creators | Number of protected creators below floor = 0 |
| G3. Keep payout merit-based | Merit share $1-\sum t_i/\sum P_i \ge 97\%$ |
| G4. Give new creators a real chance | New-creator exposure share, 90-day graduation rate |
| G5. Protect viewer experience | Qualified Watch Time per Viewer change $\ge -\delta$ |
| G6. Support education content | $r_{EDU}/r_{GENERAL} \ge \mu$ |
| G7. Make decisions explainable | Every payout and exposure change can be explained per creator (Q5) |

### 2.5 Scope

**In scope:** monthly planning cycle; five categories (EDU, TECH, MUSIC, ENT, GENERAL); four creator segments (NEW, T3, T2, T1); the data warehouse, the solver service, KPI dashboards, scenario comparison.
**Out of scope:** building the actual recommender, building a fraud-detection model (we use a simple risk score), per-viewer personalization, real-time bidding, taxes and payment execution.

---

## 3. Research notes and design rationale

This section records what we looked at and what we took from it. Public figures are secondary (blogs, news); treat them as design inspiration, not ground truth.

### 3.1 Creator reward programs (TikTok Creator Rewards Program)

- Payout is built from **qualified views × RPM**. A secondary "Additional Reward" depends on engagement and content quality. Public explanations describe the standard reward as qualified views ÷ 1,000 × displayed RPM; the official documentation does not publish a standard RPM, and RPM varies by video and over time. (stackinfluence.com; influencermarketinghub.com)
- Rewards weigh four factors: originality, play duration, search value, audience engagement. (phonearena.com)
- A video starts collecting rewards only after 1,000 qualified For-You-feed views, and qualified views are often much fewer than total views (an example of 250,000 qualified out of 500,000 total is common in explainers).
- **What we take:** (a) qualified views ≠ raw views, so our $G$ and $f$ definitions are standard; (b) RPM as the "exchange rate" is the right decision variable; (c) engagement bonus ($\beta$) in `step-1.md` is a simplified version of the "additional reward" idea.

### 3.2 Exposure, cold start, and fairness in recommender systems

- Cold-start items must receive traffic to be evaluated, but over-exploration degrades user experience and wastes impressions. Forced exploration can guarantee minimum exposure, and dynamic priors control the exploration rate with bounded waste (Dynamic Prior Thompson Sampling, arXiv 2602.00943).
- Recommenders show rich-get-richer effects for creators; exposure decisions feed back into data that reshapes future exposure (feedback loops), and fairness can be treated as a long-term control objective (survey summary of "Recommender Systems as Control Systems").
- Fairness of exposure trades off with utility; hybrid strategies mix balanced exposure with quality-weighted exposure (TWIX, SBBD).
- Structured exploration can overcome the new-community cold-start problem in a fair way (arXiv 2510.20698).
- **What we take:** our P1 uses *explicit policy constraints* (minimum new-creator share, QWT guardrail, per-segment multiplier bounds). These are the managerial equivalents of "guaranteed exploration with bounded waste". We do not implement a bandit; the DSS sets quotas that a recommender could consume.

### 3.3 Zalo Video job descriptions (the user-side view of the need)

- Content Distribution: "deliver distribution outputs ... based on agreed quality metrics and guardrails, such as Qualified Watch Time per Viewer", diagnose gaps across "algorithms, signals, and content supply", and work with Content & Partnership to expand supply. This is the origin of our **QWT per viewer guardrail** and of the idea that distribution and supply/partnership decisions are linked.
- Video Ads & Innovation: pricing, rate cards, revenue. Not in our scope now, but it is where $B$ comes from in reality (possible future extension).
- View Experiences: player quality and engagement. Not in scope.

### 3.4 Take-aways that shaped the design

1. One decision maker, one monthly cycle, shared entities and shared metrics (qualified views, QWT, fraud ratio).
2. Money and traffic are coupled through $W$; the coupling is bilinear ($r_c \times$ exposure), so we solve **sequentially** and expose trade-offs through scenarios (§6.8).
3. Guardrails and floors, not a single magic objective, are how real programs control risk. Humans pick the policy parameters; the DSS shows consequences.

---

## 4. Participants and decision rights

| Role | Who | Decision right | Uses the DSS to |
| --- | --- | --- | --- |
| **Decision maker** | Head of Creator Ecosystem | Approves policy parameters, the exposure plan, RPM table, top-up list | Compare scenarios, approve a run |
| Consulted | Content Distribution PM | Owns recommender logic; implements the exposure plan; owns QWT guardrail | Check feasibility of quotas, review P4 |
| Consulted | Finance | Owns the monthly budget $B$ and $\rho$; releases payment | Check budget accuracy, review payout |
| Consulted | Trust & Safety lead | Owns audit capacity $K$ and fraud ratios $f$ | See pending audit rate, audit queue (P0) |
| Consulted | Content & Partnership | Owns creator relations, tiers, contract status, supply targets | Review income changes by tier and category; handle creator escalations |
| Operator | DSS analyst (our team in the project) | Runs queries and solver, prepares decision pack | Q1 to Q16 |
| Affected | Creators | None | Receive explanations (Q5) |

**Source data owners** (also see §13): Video Analytics, Content Distribution (recommendation logs), Trust & Safety, Creator CRM, Finance, Reference data (category map, holiday calendar).

---

## 5. Monthly decision cycle and modules

```
Month m-1 close         Month m starts                 Mid-month               Month m closes            Next month
     |                        |                            |                          |                        |
  P3(m-1) payout   -->   P1: exposure plan    -->    P2: projection     -->    audits finish   -->   P3(m): payout
  (RPM, top-up)          for month m                 + early warning            (P0 runs all           P4: impact review
                         (re-run mid-month                                       month long)           of month m
                          if needed)
```

| Module | Question | Type | Run when |
| --- | --- | --- | --- |
| **P0** Data trust (optional) | Which creator-days should be audited first? | Selection under capacity | Continuously; at least weekly |
| **P1** Exposure plan | How much traffic should each segment × category get? | Linear program | Before the month; re-run mid-month for the remaining days |
| **P2** Projection and alert | Will we stay within budget? How much top-up? | Forecast + P3 solver in projection mode | About day 15; then weekly |
| **P3** Payout optimization | Which RPM per category and which top-up? | Linear program (`step-1.md`) | After close and audit |
| **P4** Impact review | Did the plan work? What should we recalibrate? | Analytics | After P3 |

**Data availability caveat for P1.** At planning time the prior month is not closed. P1 therefore uses (a) the latest approved RPM $r_c^{ref}$, (b) the projected prior-month payout $\hat P_i$ from P2 to compute floors $\hat F_i = \varphi \hat P_i$, and (c) the prior month's video counts as a proxy for the protected rule. Real floors are recomputed in P3 from actuals.

---

## 6. Mathematical model

### 6.1 Notation

Symbols from `step-1.md` are unchanged ($P_i$, $r_c$, $W_{i,c}$, $t_i$, $B$, $B_d$, $\rho$, $\varphi$, $F_i$, $n_{\min}$, $\mu$, $r_{\min}$, $G$, $f$, $\beta$, $Q$).

| Symbol | Meaning | Unit | Who decides |
| --- | --- | --- | --- |
| $c \in \{EDU, TECH, MUSIC, ENT, GENERAL\}$ | Category | | |
| $g \in \{NEW, T3, T2, T1\}$ | Creator segment. $g(i)=NEW$ if tenure of $i$ at month start $< \tau_{new}$ days, otherwise the creator's tier at month start | | Rule |
| $x^0_{g,c}$ | Baseline (organic) impressions of segment $g$ in category $c$ for the planning window | impressions | Data (Q7) |
| $x_{g,c} = \lambda_{g,c}\, x^0_{g,c}$ | Planned impressions; $\lambda$ is the **exposure multiplier** | impressions | **DSS (P1)** |
| $\hat W^0_{i,c}$ | Forecast merit-weighted thousand views of creator $i$ in $c$ under baseline exposure | thousand views | Data (Q8) |
| $W_{i,c}(\lambda) = \lambda_{g(i),c}\,\hat W^0_{i,c}$ | Forecast under the plan (proportional response) | thousand views | Model |
| $q^0_{g,c}$ | Baseline qualified watch time of segment $g$, category $c$ | hours | Data (Q7) |
| $U$ | Active viewers in the window | viewers | Data (Q9) |
| $d_c$ | Viewer demand share of category $c$ (share of qualified watch time) | fraction | Data (Q9) |
| $I_{tot}$ | Total impression capacity in the window | impressions | Data (Distribution forecast) |
| $\xi$ | Forecast budget overrun slack | VND | DSS (diagnostic) |
| $K$ | Audit capacity (creator-days per month) | count | Trust & Safety |

### 6.2 Policy parameters (humans set in the DSS)

All parameters of `step-1.md` §2.1 remain. New ones:

| Symbol | Name | Sample value |
| --- | --- | --- |
| $I_{tot}$ | Impression capacity (from Distribution forecast, shown for approval) | 1.5 billion |
| $s_{new}$ | Minimum share of impressions for NEW creators | 12% |
| $\tau_{new}$ | Tenure limit for NEW | 90 days |
| $\delta$ | QWT guardrail: allowed drop of total qualified watch time versus baseline | 2% |
| $\psi_g$ | Minimum multiplier per segment (exposure floor) | NEW 1.0, T3 0.9, T2 0.9, T1 0.8 |
| $\lambda^{\max}_g$ | Maximum multiplier per segment (trust region of the linear response) | NEW 3.0, others 1.2 |
| $\theta$ | Band around viewer demand per category | 15% |
| $K$ | Audit capacity | set by T&S |
| $\gamma$ | Provisional unlock weight for audits (P0) | 0.2 |

Every run stores the full parameter set and who set it (auditability).

### 6.3 Shared computations (from `step-1.md`, unchanged)

- $Q_{i,c}$: daily fraud deduction, unaudited days excluded and logged as pending, divided by 1,000.
- $W_{i,c} = Q_{i,c}(1+\beta_{i,c})$ with $\beta = 0.10$ if the view-weighted average completion rate $\ge 0.5$.
- Paid creators: ACTIVE contract and not SUSPENDED any day of the month.
- Protected creators: paid, Tier-1 at month start, at least $n_{\min}$ videos in the month, and paid last month. Floor $F_i = \varphi P_i^{prev}$.
- New-creator note: creators in segment NEW are normally not protected (no prior payout, usually not Tier-1). They are paid on merit.

### 6.4 P1: Exposure plan

**Idea.** Choose, per segment and category, how much to scale baseline exposure. Assume each creator's views scale proportionally with the multiplier of their segment-category cell. This keeps the model **linear**.

**Variables:** $\lambda_{g,c}$, $t_i \ge 0$ for protected creators, $\xi \ge 0$.

**Derived:** $\hat P_i = \sum_c r^{ref}_c\, W_{i,c}(\lambda) + t_i$.

**Objective:** maximize total expected qualified watch time, with a heavy penalty on forecast overspend and a tiny penalty on cash top-up.

$$
\max \;\; \sum_{g,c} \lambda_{g,c}\, q^0_{g,c} \;-\; M\,\xi \;-\; \epsilon \sum_i t_i
$$

**Constraints:**

| # | Constraint | Meaning |
| --- | --- | --- |
| E1 | $\sum_{g,c} \lambda_{g,c}\, x^0_{g,c} = I_{tot}$ | Traffic is fixed; moving to one cell takes from another |
| E2 | $\sum_{c} \lambda_{NEW,c}\, x^0_{NEW,c} \ge s_{new}\, I_{tot}$ | Minimum exposure for new creators |
| E3 | $\sum_{g,c} \lambda_{g,c}\, q^0_{g,c} \ge (1-\delta)\sum_{g,c} q^0_{g,c}$ | QWT per viewer guardrail ($U$ held constant in the window) |
| E4 | $(1-\theta)\, d_c\, I_{tot} \le \sum_g \lambda_{g,c}\, x^0_{g,c} \le (1+\theta)\, d_c\, I_{tot}$ | Categories follow viewer demand |
| E5 | $t_i \ge \hat F_i - \sum_c r^{ref}_c\, W_{i,c}(\lambda)$ for every protected $i$ | Floor met by merit or top-up |
| E6 | $\sum_i \hat P_i \le B_d + \xi$ | Affordable at current RPM, otherwise report the gap $\xi$ |
| E7 | $\psi_g \le \lambda_{g,c} \le \lambda^{\max}_g$ | Exposure floors and trust region |

This is a linear program with about 20 multipliers and about 130 top-ups. Solvable by HiGHS (`scipy.optimize.linprog`), PuLP, or OR-Tools GLOP in milliseconds.

**Outputs:** exposure plan $x_{g,c}$, forecast payout and top-up under current RPM, forecast gap $\xi$, KPI forecast (Q11).

**Key modelling choices (to defend in the report):**

- *Proportional response* is valid only near the baseline, hence E7. The generator (§14) knows the true response, so we can measure the error.
- *Segment-level multipliers*, not per-creator quotas: simple to operate, easy to explain, and implementable as quotas in a recommender.
- *Why not maximize new-creator share directly?* Because it is a policy, not an outcome we can prove is good. We expose it as a parameter $s_{new}$ and show the cost curve instead (§7).

### 6.5 P2: Mid-month projection and early warning

For day $d_0$ of the month, project end-of-month merit-weighted views:

$$
\hat W^{EOM}_{i,c} = W^{MTD}_{i,c} + \sum_{d > d_0} \bar w_{i,c}\, \frac{S_d}{\bar S}
$$

where $\bar w_{i,c}$ is the average daily $W$ over the last 7 audited days, $S_d$ is a seasonal index from the holiday calendar, and $\bar S$ its average. Days still pending audit use a **provisional** fraud ratio equal to the creator's trailing 7-day mean.

Then run the P3 solver on $\hat W^{EOM}$ (projection mode) and report B1, B2 and DSS: projected RPM, top-up, KPIs.

**Alerts** (thresholds are policy parameters): projected B1 overspend above 5%, projected top-up above 3% of budget, pending audit rate above 10%, any protected creator needing top-up above a limit. Suggested responses: re-run P1 for the remaining days, request a budget change from Finance, or accept.

### 6.6 P3: Payout optimization (unchanged from `step-1.md` §4)

Variables $r_c$, $t_i$. Minimize $\sum_i t_i$ subject to C1 to C4 ($\sum P_i = B_d$; $P_i \ge F_i$ for protected creators; $r_{EDU}\ge \mu\, r_{GENERAL}$; $r_c \ge r_{\min}$). Baselines B1 (keep RPM) and B2 (scale RPM uniformly).

New in this document: P3 additionally stores the *exposure actually delivered* per segment-category (from Distribution logs), so P4 can compare plan versus actual.

### 6.7 P4: Impact review

| Metric | Definition |
| --- | --- |
| Plan compliance | Delivered impressions / planned impressions per cell |
| Forecast error | MAPE of $\hat W$ per segment-category and of total payout |
| Response yield | Realized merit-views per impression per cell (recalibrates $\hat W^0$ and the response assumption) |
| Graduation rate | Share of NEW creators of a cohort reaching $n_{\min}$ videos and $W \ge w_{grad}$ within 90 days |
| Concentration | Traffic share of the top 10% creators; Gini of impressions |
| Cost of the policy | Top-up (VND) per percentage point of traffic moved to NEW |

### 6.8 Why sequential and not one joint optimization

Money and traffic interact through the product $r_c \cdot \lambda_{g,c}\, \hat W^0$, which is bilinear and non-convex. Options:

| Option | Pros | Cons |
| --- | --- | --- |
| **Sequential (chosen):** P1 with reference RPM, then P3 on realized $W$ | LP, fast, explainable, what-if friendly | Not jointly optimal |
| Alternating optimization | Approaches joint optimum | More code, convergence argument needed |
| Joint non-convex solver | Mathematically tidy | Hard to explain, solver risk |

We can add alternating optimization later as an experiment (§15).

### 6.9 P0 (optional): Audit prioritization

Limited capacity: only $K$ creator-days can be audited. Each creator-day $(i,d)$ has an estimated fraud probability $p_{i,d}\in[0,1]$ and a money-at-risk $V_{i,d} = r^{ref}_c\, G_{i,c,d}/1000$ (VND).

$$
\max_{a_{i,d}\in\{0,1\}} \; \sum_{i,d} a_{i,d}\, V_{i,d}\,(p_{i,d} + \gamma) \quad \text{s.t.} \quad \sum_{i,d} a_{i,d} \le K
$$

The $p$ term values catching fraud; the $\gamma$ term values unlocking honest creators' pending money. Because all items cost one audit, the optimum is **sort by $V(p+\gamma)$ and take the top $K$**.

$p_{i,d}$ is a simple heuristic score (spike versus own history, abnormal completion rate, past fraud rate). We do not build a fraud model.

Small example ($K=2$, $\gamma=0$):

| Creator-day | $p$ | $V$ (million VND) | $p \cdot V$ |
| --- | ---: | ---: | ---: |
| a | 0.6 | 10 | 6.0 |
| b | 0.1 | 50 | 5.0 |
| c | 0.8 | 4 | 3.2 |
| d | 0.3 | 30 | 9.0 |

Choose d and a. "Audit the riskiest first" would pick c and a and miss the large amounts.

---

## 7. Worked example (P1 then P3)

One category (ENT), $r^{ref} = 10{,}000$ VND per 1,000 views, no fraud, $\beta = 0$. Each segment has one creator. Budget $B_d = 45$ million VND. Units: impressions in millions (M); merit-weighted views in thousand views; QWT in thousand hours.

| Creator | Segment | Baseline impressions $x^0$ | Merit-views per M impressions | QWT per M impressions | Last month payout | Floor (90%) |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| C | T1 (protected) | 60 M | 50 | 6 | 30 M VND | 27 M VND |
| B | T3 | 30 M | 40 | 5 | 12 M VND | none |
| D | NEW | 10 M | 30 | 3 | 3 M VND | none |

Policy: $I_{tot}=100$ M, $\delta = 8\%$ (large because the example is small), bounds on impressions: T1 in [48, 72], T3 in [27, 33], NEW in [$s_{new}$ target, 30].
Payout per M impressions at 10,000 VND: C = 0.5 million VND, B = 0.4, D = 0.3. Baseline QWT = $60\cdot6 + 30\cdot5 + 10\cdot3 = 540$.

Result of P1 for four values of the policy $s_{new}$ (solved by hand, the LP optimum):

| Scenario | $x$ (T1, T3, NEW) | QWT (vs baseline) | C payout (merit + top-up) | B payout | D payout | Total at current RPM | Remark |
| --- | --- | --- | --- | --- | --- | --- | --- |
| $s_{new}=10\%$ (baseline) | 60, 30, 10 | 540 (0%) | 30.0 + 0 (0%) | 12.0 (0%) | 3.0 (0%) | 45.0 | Affordability is exactly tight |
| $s_{new}=15\%$ | 58, 27, 15 | 528 (−2.2%) | 29.0 + 0 (−3.3%) | 10.8 (−10%) | 4.5 (+50%) | 44.3 | T3 absorbs most of the shift |
| $s_{new}=20\%$ | 53, 27, 20 | 513 (−5.0%) | 26.5 + 0.5 (−10%) | 10.8 (−10%) | 6.0 (+100%) | 43.8 | Floor of C starts to bind: top-up 0.5 |
| $s_{new}=25\%$ | 48, 27, 25 | 498 (−7.8%) | 24.0 + 3.0 (−10%) | 10.8 (−10%) | 7.5 (+150%) | 45.3 | **Overrun 0.3 M VND** at current RPM; P3 must lower RPM |

**What the decision maker learns:**

1. Up to about 15% the policy is cheap (small QWT loss, no top-up), but the shift is financed mostly by the **unprotected** mid-tier (T3 loses 10% income, the limit set by $\psi_{T3}=0.9$). This is a fairness issue the KPI "income change by tier" exposes. Without $\psi_{T3}$ the LP would drain T3 further.
2. Around 20% the protection promise begins to cost cash (top-up).
3. At 25% the plan is not affordable at current RPM and costs 7.8% of QWT, so the QWT guardrail is almost binding.
4. Cash and traffic are substitutes for protection: giving C more traffic reduces the top-up needed. P1 finds this automatically through E5.

P3 then runs on actual $W$ at month end, exactly as in `step-1.md`.

---

## 8. KPIs

Existing KPIs of `step-1.md` §6 remain. New or extended KPIs:

| KPI | Formula | Target |
| --- | --- | --- |
| New-creator exposure share | New-creator impressions / total impressions | $\ge s_{new}$ |
| QWT per viewer change | Plan versus baseline | $\ge -\delta$ |
| 90-day graduation rate | See §6.7 | Report, target to calibrate |
| Traffic concentration | Share of top 10% creators; Gini | Report |
| Income change by segment | Median and 10th percentile of $P_i/P_i^{prev}-1$ by segment and main category | Show to decision maker |
| Forecast error | MAPE of $\hat W$ and of payout (P2 vs actual) | To calibrate |
| Pending audit rate | Pending creator-days / total | $\le$ 10% (policy) |
| Audit coverage of money at risk | Money at risk in audited days / total money at risk | Report |
| Cost of policy | Top-up per percentage point of traffic moved to NEW | Report |
| Solver time and query latency | Seconds | Report (evaluation) |

---

## 9. Queries the DSS must answer

Q1 to Q6 are from `step-1.md` (Q5 and Q6 are extended). Q7 to Q16 are new.

| ID | Question | Grain of result | When |
| --- | --- | --- | --- |
| Q1 | Per creator × category: gross views, fraud-deducted, pending-audit, net $Q$, bonus-eligible $W$ | creator × category × month | After close |
| Q2 | Per creator: tier at month start, videos published, suspended?, last month payout, protected? | creator × month | After close |
| Q3 | For this parameter set, which RPM and top-up are optimal? (solver input pack) | creator, category | Every parameter change |
| Q4 | Compare B1, B2, DSS on the KPI table | scenario × KPI | Every parameter change |
| Q5 | **Explain one creator's payout and exposure change:** views, fraud deduction, bonus, RPM, top-up, plus exposure received versus baseline and the segment multiplier | one creator | On request |
| Q6 | **Data quality:** unmapped category rate, pending audit rate, budget total check, impression coverage (videos with views but no impression row), late-arriving data | table × day | Before decisions |
| Q7 | Baseline exposure and yield per segment × category over the trailing $K$ months: impressions $x^0$, merit-views per impression, QWT per impression $q^0$ | segment × category | Before P1 |
| Q8 | Baseline forecast $\hat W^0_{i,c}$ per creator × category with seasonal index | creator × category | Before P1 and P2 |
| Q9 | Viewer demand: active viewers $U$ and category demand shares $d_c$ | category | Before P1 |
| Q10 | **P1 input pack:** segments, bounds, protected creators with $\hat F_i$, $r^{ref}_c$, $B_d$, parameters | mixed | Every parameter change |
| Q11 | **P1 scenario comparison:** for several $s_{new}$ and $\delta$, show QWT change, top-up, forecast gap, income change by segment (trade-off curve) | scenario × KPI | Every parameter change |
| Q12 | **Mid-month projection:** month-to-date actuals, projected EOM $W$, B1/B2/DSS cost, alert flags | category, KPI | Day 15 and weekly |
| Q13 | New-creator cohort tracking: exposure received, videos posted, $W$, graduation status | creator × week | Weekly; P4 |
| Q14 | Plan versus actual exposure and forecast error | segment × category | After close |
| Q15 | Audit queue ranking by $V(p+\gamma)$ with coverage statistics | creator × day | Weekly (P0) |
| Q16 | Run history: which parameters, who set them, which solver status, which decision was approved | run | On demand |

---

## 10. Data requirements derived from the formulas

Rows 1 to 8 are as in `step-1.md` §7 (still valid). New rows are marked **new**.

| Needed for | Field | Source | Grain | Note |
| --- | --- | --- | --- | --- |
| $G$ | `qualified_views_gt_5s` | Video Analytics | video × day | ICT day |
| $\beta$ | `avg_completion_rate`, `raw_views` | Video Analytics | video × day | View-weighted |
| Category | `raw_category_id`, `map_category` | Video Analytics, Reference | video | Unmapped goes to GENERAL |
| $f$, SUSPENDED | `invalid_traffic_ratio`, `account_status` | Trust & Safety | creator × day | Missing row means not audited |
| Videos in month | `video_id`, `published_at` | Video Analytics | video | **Gap in current source: needs adding** |
| Tier, contract | `tier`, `contract_status`, `valid_from`, `valid_to` | Creator CRM | creator × version (SCD2) | Version at month start |
| $P^{prev}$ | `payout_vnd`, `topup_vnd` | Finance | creator × month | NULL means new |
| RPM history | `rpm_vnd` | DSS | category × month | Approved results |
| Policy parameters | $B,\rho,\varphi,n_{\min},\mu,r_{\min}$ and new ones | DSS UI | month | Store the setter |
| **new** Impressions, clicks | `impressions`, `clicks`, `surface` | Content Distribution | video × surface × day | Basis of $x^0$, yield |
| **new** Watch time | `watch_seconds`, `qualified_watch_seconds` | Video Analytics | video × day | Basis of $q^0$ and QWT |
| **new** Viewers | `active_viewers`, `watch_seconds` by category | Content Distribution or Viewer analytics | category × day | $U$, $d_c$ |
| **new** Tenure | `join_date` | Creator CRM | creator | Defines NEW |
| **new** Seasonality | `holiday_calendar` (Tết etc.), `season_index` | Reference | day | P2 projection |
| **new** Audit capacity | `audit_capacity_k`, audit case log | Trust & Safety | month | P0 |
| **new** Approved budget | `approved_budget_vnd` | Finance | month | Check against DSS $B$ |
| **new** Quota applied | `exposure_quota_applied` | Content Distribution | segment × category × day | Plan versus actual (Q14) |

**Known gaps and data requests** (carry over from `step-1.md` and new):

1. Video Analytics lacks `published_at`: request.
2. Finance holds no RPM table: DSS owns it.
3. We need a `join_date` in CRM to define NEW.
4. Impression logs must be keyed by the same `video_id` and ICT day as video analytics.
5. Distribution must be able to **consume** the quota (otherwise the plan is advisory). In the project this is simulated.

---

## 11. Architecture sketch (for Step 4)

*Adapt to the technology topic required by the course; this layering holds for a warehouse, a lake or a lakehouse.*

```
Sources (6 teams)
  Video Analytics | Content Distribution | Trust & Safety | Creator CRM | Finance | Reference
        |                  |                    |              |           |         |
        v                  v                    v              v           v         v
  [ Ingestion: batch files / CDC, daily; ICT time zone; data contracts (§13) ]
        |
  RAW / BRONZE      immutable copies, load_id, loaded_at, source file
        |
  STAGING / SILVER  typed, deduplicated, late rows merged, category mapped, quality flags
        |
  CORE WAREHOUSE    conformed dimensions + facts (§12.1)
        |
  DSS MARTS / GOLD  creator-category-month (Q, W), creator-month (protected, floor),
                    segment baseline (x0, yield, q0), projections (§12.2)
        |
  SOLVER SERVICE    P1 / P2 / P3 / P0; reads marts, writes results (§12.3)
        |
  DSS STORE         policies, runs, plans, results, KPIs, approvals
        |
  DASHBOARD         policy form, scenario comparison, creator explanation, data quality
```

Principles: ICT day everywhere; immutable raw; idempotent loads (re-running a day replaces that day); every DSS result carries `run_id` and `policy_id`; marts are rebuildable from core.

---

## 12. DSS warehouse schema (proposal for Step 2)

Naming: `dim_*`, `fact_*`, `mart_*`, `dss_*`. Types are indicative. `*_key` are surrogate keys. All dates are ICT.

### 12.1 Core warehouse

**Conformed dimensions**

```
dim_date            (date_key PK, date, day_of_week, month_key, month_start, month_end,
                     is_holiday, holiday_name, season_index)
dim_category        (category_key PK, category_code {EDU,TECH,MUSIC,ENT,GENERAL}, category_name)
dim_category_map    (raw_category_id PK, category_key FK, valid_from, valid_to)
dim_surface         (surface_key PK, surface_code {FORYOU, SEARCH, EXPLORE, PROFILE, LIVE})
dim_segment         (segment_key PK, segment_code {NEW,T3,T2,T1}, rule_text)
dim_creator         (creator_key PK, creator_id, join_date, tier, contract_status,
                     valid_from, valid_to, is_current)            -- SCD Type 2
dim_video           (video_key PK, video_id, creator_id, category_key, published_at,
                     duration_sec, is_deleted)
```

**Facts**

```
fact_video_day            grain: video x date
  date_key, video_key, creator_key, category_key,
  raw_views, qualified_views_gt_5s, watch_seconds, qualified_watch_seconds,
  avg_completion_rate, loaded_at

fact_impression_day       grain: video x surface x date
  date_key, video_key, creator_key, category_key, surface_key,
  impressions, clicks, unique_viewers, loaded_at

fact_viewer_category_day  grain: category x date
  date_key, category_key, active_viewers, watch_seconds, qualified_watch_seconds

fact_invalid_traffic_day  grain: creator x date    (row exists only when audited)
  date_key, creator_key, invalid_traffic_ratio, audited_at

fact_account_status_day   grain: creator x date
  date_key, creator_key, account_status {ACTIVE, SUSPENDED}

fact_payout_month         grain: creator x month
  month_key, creator_key, payout_vnd, merit_vnd, topup_vnd, paid_at

fact_budget_month         grain: month
  month_key, approved_budget_vnd, approved_by

fact_exposure_quota_day   grain: segment x category x date    -- delivered/applied by recommender
  date_key, segment_key, category_key, quota_impressions, delivered_impressions

fact_audit_capacity_month grain: month
  month_key, capacity_k
```

### 12.2 DSS marts (rebuildable)

```
mart_creator_category_month   (month_key, creator_key, category_key,
    gross_views_k, fraud_deducted_k, pending_views_k, net_q_k, avg_completion_w,
    beta, w_k)                                                  -- answers Q1

mart_creator_month            (month_key, creator_key, tier_at_start, segment_key, tenure_days,
    videos_published, was_suspended, is_paid, payout_prev_vnd, is_protected, floor_vnd)   -- Q2

mart_segment_baseline         (month_key, segment_key, category_key,
    impressions_x0, merit_views_per_impr, qwt_hours_q0, creators_n)                     -- Q7

mart_creator_baseline         (month_key, creator_key, category_key, w0_hat_k, season_factor) -- Q8

mart_demand_month             (month_key, category_key, demand_share_d, active_viewers_u)   -- Q9

mart_creator_day_risk         (date_key, creator_key, category_key, money_at_risk_vnd,
    risk_score_p, is_audited, is_pending)                                                  -- P0, Q15

mart_dq_daily                 (date_key, check_name, value, threshold, status)             -- Q6
```

### 12.3 DSS store (written by the app)

```
dss_policy        (policy_id PK, month_key, set_by, set_at, params_json,
                   B, rho, phi, n_min, mu, r_min, s_new, tau_new, delta, theta, k_audit)
dss_run           (run_id PK, policy_id FK, module {P0,P1,P2,P3}, mode {plan,projection,final},
                   solver, solver_status, objective_value, started_at, finished_at, approved_by)
dss_exposure_plan (run_id, segment_key, category_key, x0, lambda, x_planned)
dss_rpm_result    (run_id, category_key, rpm_vnd)
dss_topup_result  (run_id, creator_key, floor_vnd, merit_vnd, topup_vnd)
dss_payout_result (run_id, creator_key, category_key, w_k, rpm_vnd, merit_vnd, topup_vnd, payout_vnd)
dss_kpi_result    (run_id, scenario {B1,B2,DSS,E0,E1,E2}, kpi_name, segment_key, value)
dss_audit_plan    (run_id, creator_key, date_key, value_score, rank, selected)
dss_alert         (alert_id, run_id, alert_type, severity, message, created_at)
```

Design notes: SCD2 on `dim_creator` gives tier and contract at month start; `fact_invalid_traffic_day` absence encodes "not audited"; every `dss_*` result carries `run_id` for traceability (Q16).

---

## 13. Source team schemas (proposal for Step 3)

Each team delivers daily files or tables with the following contracts. Keys use native IDs; the warehouse maps them to surrogate keys.

### 13.1 Video Analytics team

| Table | Columns | Grain / key |
| --- | --- | --- |
| `video` | `video_id` PK, `creator_id`, `raw_category_id`, `published_at` (**to be added**), `duration_sec`, `is_deleted` | one row per video |
| `video_daily_stats` | `video_id`, `date_ict`, `raw_views`, `qualified_views_gt_5s`, `watch_seconds`, `qualified_watch_seconds`, `avg_completion_rate`, `updated_at` | PK (`video_id`, `date_ict`) |

Cadence daily by 06:00 ICT for the previous day; corrections possible for 7 days (late-arriving updates keyed by `updated_at`).

### 13.2 Content Distribution team (recommendation logs)

| Table | Columns | Grain / key |
| --- | --- | --- |
| `impression_daily` | `video_id`, `date_ict`, `surface`, `impressions`, `clicks`, `unique_viewers` | PK (`video_id`, `date_ict`, `surface`) |
| `viewer_category_daily` | `date_ict`, `raw_category_id`, `active_viewers`, `watch_seconds`, `qualified_watch_seconds` | PK (`date_ict`, `raw_category_id`) |
| `exposure_quota_applied` | `date_ict`, `segment_code`, `category_code`, `quota_impressions`, `delivered_impressions` | PK (`date_ict`, `segment_code`, `category_code`) |
| `capacity_forecast` | `month`, `surface`, `impressions_forecast` | PK (`month`, `surface`) |

Cadence daily; the capacity forecast monthly. This is the largest source by volume.

### 13.3 Trust & Safety team

| Table | Columns | Grain / key |
| --- | --- | --- |
| `invalid_traffic_daily` | `creator_id`, `date_ict`, `invalid_traffic_ratio`, `audited_at` | PK (`creator_id`, `date_ict`); **row exists only if audited** |
| `account_status_history` | `creator_id`, `status`, `valid_from`, `valid_to` | SCD2 |
| `audit_capacity` | `month`, `capacity_k` | PK `month` |
| `risk_signal_daily` (P0) | `creator_id`, `date_ict`, `spike_ratio`, `completion_anomaly`, `past_fraud_rate` | PK (`creator_id`, `date_ict`) |

Audits finish with a delay of up to several days; late rows appear later with `audited_at` after the day.

### 13.4 Creator CRM team

| Table | Columns | Grain / key |
| --- | --- | --- |
| `creator` | `creator_id` PK, `join_date`, `display_name`, `country` | one row per creator |
| `creator_contract_version` | `creator_id`, `tier`, `contract_status`, `valid_from`, `valid_to` | SCD2 |

### 13.5 Finance team

| Table | Columns | Grain / key |
| --- | --- | --- |
| `payout_monthly` | `creator_id`, `month`, `payout_vnd`, `merit_vnd`, `topup_vnd`, `paid_at` | PK (`creator_id`, `month`) |
| `budget_monthly` | `month`, `approved_budget_vnd`, `reserve_ratio`, `approved_by` | PK `month` |

### 13.6 Reference data (data governance)

| Table | Columns | Grain / key |
| --- | --- | --- |
| `category_map` | `raw_category_id`, `category_code`, `valid_from`, `valid_to` | SCD2 |
| `holiday_calendar` | `date_ict`, `holiday_name`, `season_index` | PK `date_ict` |

### 13.7 Data contracts summary

| Source | Owner | Cadence | Late data | Format |
| --- | --- | --- | --- | --- |
| Video Analytics | Video Analytics | Daily | Corrections up to 7 days | Parquet/CSV |
| Content Distribution | Content Distribution | Daily | Up to 3 days | Parquet/CSV |
| Trust & Safety | T&S | Daily | Audits up to ~7 days late | CSV |
| Creator CRM | Content & Partnership | Daily snapshot / change feed | None | CSV |
| Finance | Finance | Monthly | None | CSV |
| Reference | Data governance | On change | None | CSV |

---

## 14. Synthetic data plan

Because there is no access to real platform data, we generate data with known ground truth. Suggested scale (adjust for hardware): about 2,000 creators, 6 months of history plus one planning month, 5 categories, 3 surfaces, about 10^6 to 10^7 fact rows; a 10x scale run for scalability tests.

| Knob | Purpose |
| --- | --- |
| Creator mix: about 130 protected T1 creators, 15% NEW creators (joined within 90 days) | Make floors and cold start relevant |
| Power-law traffic across creators (head heavy) | Rich-get-richer baseline |
| Known response: views = impressions × yield × (saturation for NEW) | Measure the error of the proportional-response assumption |
| Tết surge in ENT (and another dip) | Reproduce the budget-overrun story |
| Fraud injection in about 3% of creators, spikes in views | Test $f$ and P0 |
| Late audits: about 10% of creator-days unaudited at close | Pending audit logic |
| Category map defects: about 1% unmapped raw categories | Data quality query |
| Missing `published_at` in a first version | Show the data-request story |

Fix the random seed so results are reproducible.

---

## 15. Evaluation plan (feeds report §5)

**Baselines**

| Dimension | Baselines | Proposed |
| --- | --- | --- |
| Payout | B1 keep RPM; B2 scale RPM | P3 DSS |
| Exposure | E0 organic (no change); E1 flat boost (take $s\%$ proportionally from every segment) | P1 DSS |

**Experiments**

1. **Backtest** over rolling synthetic months: compare B1/B2/DSS and E0/E1/DSS on the KPI table (§8).
2. **Trade-off curve:** sweep $s_{new}$ and $\delta$; plot QWT change versus top-up and graduation.
3. **Forecast quality:** MAPE of P2 projection at day 10, 15, 20; sensitivity to the response assumption (inject saturation).
4. **Data trust:** with and without P0, compare pending rate, fraud money paid, audit coverage.
5. **Scalability:** time of Q1, Q5, Q7, Q11 and of the solvers at 1x and 10x data; effect of mart pre-aggregation versus querying facts.
6. **Data quality:** run Q6 on injected defects; report detection rate.
7. *(Optional)* Alternating optimization of RPM and exposure versus the sequential method.

**Success criteria** (to calibrate): all G1 to G7 goals met in backtest; zero protected creators below floor; DSS dominates E1 on at least one of QWT, top-up or graduation without worsening the others by more than a tolerance.

---

## 16. Assumptions, limitations, risks

| Item | Note |
| --- | --- |
| Proportional response | Views scale linearly with exposure inside a bounded range; real behavior is saturating. Mitigated by E7 and measured in P4 |
| Segment-level quotas | Cannot target individual creators; a real recommender would also personalize per viewer |
| Planning uses a proxy for prior-month payout | Floors in P1 are estimates; P3 uses actuals |
| Fraud score is heuristic | Good enough to demonstrate P0; not a detection model |
| Unprotected tiers can absorb shifts | A design caution: set $\psi_g$ for all tiers deliberately (§7) |
| Public reward-program numbers are secondary sources | Used only as inspiration |
| Scope risk | P0 and the alternating-optimization experiment are optional |
| Synthetic data | Conclusions hold for the generator's assumptions; state clearly in the report |

---

## 17. Open decisions for the team meeting

1. **Course technology topic.** What is the required topic (data warehouse, lake, lakehouse, or a specific technology)? Section 11 must match it.
2. Is **P0** in scope or a stretch goal?
3. Segments: are four (NEW, T3, T2, T1) enough, and is "NEW = tenure below 90 days" acceptable?
4. Default values and meaning of $\delta$, $\psi_g$, $\lambda^{\max}_g$, $s_{new}$.
5. Stack for storage, ETL, solver, and dashboard (fits Step 4).
6. Scale of synthetic data and who builds the generator.

**Suggested work split (to adjust):**

| Area | Member 1 (payout side owner) | Member 2 (exposure side owner) |
| --- | --- | --- |
| Modeling | P3, P0 | P1, P2, P4 |
| Source schemas | Finance, CRM, Trust & Safety | Video Analytics, Content Distribution, Reference |
| Data generator | Payout, fraud, audits | Impressions, viewers, seasonality |
| Shared | DSS schema, architecture, dashboard, evaluation, report |

For the final report each member records their contribution; keep a simple log (date, task, owner) from now on.

---

## 18. Mapping to the final report

| Report section | Source in this document |
| --- | --- |
| 1. Introduction | §1, §3 |
| 2. Business problem definition | §2, §4 |
| 3. Proposed solution | §5, §6, §7, §11 |
| 4. Application development | §12, §13, §14, implementation |
| 5. Evaluation | §8, §15 |
| 6. Conclusion | Findings, limitations (§16) |
| Teamwork and contributions | §17 table and log |

---

## References

- Influencer Marketing Hub, "TikTok Creator Rewards Program: RPM and Additional Reward Math" (influencermarketinghub.com/tiktok-creator-rewards-program/).
- PhoneArena, "TikTok launches new Creator Rewards Program" (phonearena.com).
- Stack Influence, "TikTok pay per view: what creators earn in 2026" (stackinfluence.com/blog/tiktok-pay-per-view-what-creators-earn-in-2026).
- Zhao et al., "Dynamic Prior Thompson Sampling for Cold-Start Exploration in Recommender Systems", arXiv:2602.00943.
- "The Order of Recommendation Matters: Structured Exploration for Improving the Fairness of Content Creators", arXiv:2510.20698.
- "TWIX: Balancing Fairness and Utility in Item Exposure", SBBD (sol.sbc.org.br).
- "Enhancing New-item Fairness in Dynamic Recommender Systems" (FairAgent), arXiv:2504.21362.
- Zalo job descriptions: Senior Product Specialist (View Experiences), Product Specialist (Content Distribution), Senior Product Specialist (Video Ads & Innovation Solutions) (provided by the team).
