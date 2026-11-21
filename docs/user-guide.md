# User Guide

This guide explains the user interface of the Creator Resource Allocation DSS page by page, for each of the three roles, and gives the meaning of every figure on screen. It ends with a complete walk-through of one month. The interface is served at `http://localhost:18080` once the stack is running and the bootstrap has been executed (see the [README](../README.md)).

## 1. Users and roles

| User | Role | Responsibilities (slide 14) |
| --- | --- | --- |
| Lan | Analyst | Prepares the plan and the payouts: sets the policy, calculates, compares scenarios and baselines, runs the month, loads and freezes the data, submits results for approval |
| Minh | Approver | Reviews and explains payouts and plans; approves or rejects them; approves one payout run and one plan per month |
| Hoa | Finance | Pays creators from the approved payout run |

The current user is chosen in the top right corner ("Signed in as"). The choice is remembered by the browser. Buttons that the current user is not allowed to use are not shown; where an action belongs to another user, the page says so (for example "Waiting for Minh (Approver)").

## 2. Layout

![The monthly cycle as a swimlane of the three users](diagrams/monthly-cycle.png)

*Figure 1. The four steps of the month and who acts in each.*

- **Left rail.** The four steps of the monthly cycle, in order: `01 Plan` (before the month), `02 Recommender` (during the month), `03 Pay` (after month close) with its two pages *Month data* and *Payouts*, and `04 Review` (plan against actual). Below them, *Models*. Each page has its own address (`#plan`, `#recommender`, `#pay-data`, `#pay-payouts`, `#review`, `#models`).
- **Month selector** (top left). The month the pages show. On opening, the first month that is not yet paid is selected; after the bootstrap this is June 2026.
- **Progress chips** next to the month: *Plan approved*, *Month run*, *Data loaded*, *Payout approved*, *Paid*. A filled chip means the step is done for the selected month.
- **Pills.** *Calculated* means the model found a solution (or, for a baseline, simply applied its rule); *Not possible* means the linear program is infeasible. Workflow statuses are *Draft*, *Submitted*, *Approved*, *Rejected* and *Paid*.
- **Number formats.** Amounts are in VND; "mn" means million and "bn" billion. "M" after impressions or views means million. Changes are relative to last month (−20.0% means one fifth less).

## 3. Plan (step 01, before the month)

**Purpose.** Decide how many feed impressions each creator group receives in the selected month. Creator groups (segments) are *New creators* (within 90 days of joining), *Tier 1*, *Tier 2* and *Tier 3*. The page requires that the previous month has an approved payout run, because last month's pay per impression comes from it; otherwise it shows the reason in a red notice.

**Actions.**

- *Calculate plan* (Lan): solves the Plan LP with the selected policy version and stores the result as a new plan.
- *Save as new version* (Lan): stores the edited policy as the next version; earlier versions remain unchanged.
- *Submit for approval* (Lan, on a feasible draft plan), *Approve* and *Reject* (Minh, on a submitted plan).

**Figures at the top.**

| Figure | Meaning |
| --- | --- |
| Traffic this month | T: the impressions Content Distribution forecasts for the whole feed this month, in millions |
| Most new creators can get | s_new_max = 1 − Σ max(ψ_s × last month's impressions of tier s, σ_s × T) / T over Tier 1, 2 and 3: the largest share of impressions new creators can receive while every established tier keeps its minimum traffic. A minimum share above this cannot be planned. |
| New creators last month | The share of last month's impressions that went to new creators |
| Forecast top-up | For the displayed plan, the cash the platform is expected to add to keep protected Tier 1 creators at their floor if their pay scales with their group's traffic. Shown in amber when positive. |

**Policy for the month.** The version selector shows which policy version is displayed and who saved it. The fields:

| Field | Meaning |
| --- | --- |
| Monthly fund (VND) | The fund for the month (5,000,000,000 by default) |
| Held back for late fraud | Reserve ρ (4% by default). The month distributes fund × (1 − ρ) plus the reserve held back last month: 4.8 bn VND in the first month and 5.0 bn VND afterwards |
| Protected creators keep at least | Floor φ: a protected creator receives at least this share of the mean pay of the last three months (90%) |
| Impressions per new creator (d_min) | The impressions each new creator should receive to overcome the cold start, set from experience (500,000 at the scale of the simulation). The page derives the minimum share of new creators as d_min × number of new creators at month start / traffic and shows it in the indicator row. |
| Tier table: Keeps at least, of last month | ψ_s per tier: the tier keeps at least this share of its impressions of last month (80% for each tier) |
| Tier table: Reaches at most, of last month | u_s per tier: the tier receives at most this multiple of last month's impressions (120% for each tier) |
| Tier table: Minimum share of all traffic | σ_s per tier: the tier receives at least this share of all impressions of the month (0%, inactive). Unlike ψ_s, this floor does not shrink when the tier loses traffic, so it prevents a tier from losing its traffic over many months. |
| *Payout rules* (collapsed): Videos per month to count as active | n_min: a Tier 1 creator must publish at least this many videos in the month to be protected (8) |
| Education rate vs General, at least × | μ: the Education rate is at least μ times the General rate (1.2) |
| Lowest rate per 1,000 views (VND) | r_min (5,000) |
| Largest engagement bonus | β_max (20%) |
| Bonus starts at completion of / Full bonus at completion of | CR_0 and CR_1: the bonus grows linearly from 0 at CR_0 to β_max at CR_1 average completion (30% and 70%) |
| Extra top-up allowed to keep rates steady | ε: the second stage of the Pay LP may spend up to this much more top-up than the minimum in order to keep rates close to last month (1%) |

**Last month, per creator group.** The starting point of the plan: for each group, last month's impressions (L, millions), watch time per impression in seconds (w) and pay per impression in VND at last month's approved rates (p).

**Plan result.** A selector lists the plans calculated for the month (by calculation time), followed by the result and status pills and the plan's settings. For a feasible plan the table shows, per group: last month's impressions, planned impressions, the change, the forecast pay at last month's rates, and *Top-up risk* (for Tier 1, the forecast top-up when the plan gives Tier 1 less than the floor share of last month's traffic; otherwise *None*). For an infeasible plan, a red notice explains why: either the minimum share for new creators exceeds the limit allowed by ψ, or paying for the planned traffic at last month's rates would exceed the budget.

**Charts.**

- *Watch time against the new-creator share.* Each point is a complete plan at the policy's ψ for a minimum new-creator share from 0% to 50% (in steps of 2%); the vertical axis is total watch time in million hours. The red dashed line marks the limit s_new_max, the grey dotted line the policy's s_new. The flat part of the curve is where the minimum does not bind; beyond the limit no plan exists.
- *Effect of the established tiers' minimum share.* The same curve with ψ = 80% and ψ = 90% for every tier (upper bands and share floors from the policy). A higher ψ protects established creators but ends the curve earlier.

**Retention floors for established tiers.** Choose the retention floor ψ by the watch time it costs:

- Enter the largest acceptable watch-time loss (default 1%) and press *Find common ψ*. The page returns ψ*, the highest floor that every established tier can keep at that loss compared with the plan without floors, and the highest feasible floor. The tier table is filled with ψ*.
- The tier table shows, per tier, the floor (editable), the planned change against last month, the state and the cost of raising that floor by 5 points. *Free* means the floor does not bind and protection costs nothing; *Binding* means the floor holds the tier up; *Not feasible* means the floor exceeds the upper band or no plan exists.
- *Copy floors to the policy* writes the table into the policy form; *Save as new version* keeps them.
- The chart shows watch time as a share of the plan without floors when every tier keeps the same floor, with the loss limit and ψ*.

**Watch time against the budget.** Each point is a complete plan with the budget scaled from 80% to 120%. The slope is the watch time gained per additional VND (the shadow price of the budget); a flat part means that more budget adds nothing.

**Goal seeking.** A question that starts from a target outcome and returns the policy setting that achieves it:

- *Maximum new-creator share.* Set the forecast top-up limit (default 50 M VND; replaced by the current plan's forecast top-up once a plan is calculated) and, optionally, the watch-time loss limit against last month (default 5%; leave empty for no limit), then press *Calculate*. The answer is the highest s_new, at the policy's bands, that meets both limits, with the equivalent number of impressions per new creator (d_min). On the worked example with no top-up allowed the answer is 22%.

Each answer also states the watch time, the forecast top-up and the traffic change of every group. When no setting meets the target, the page states "No feasible setting meets this target. Relax the target and recalculate."

## 4. Recommender (step 02, during the month)

**Purpose.** During the month the feed recommender serves each creator group the impressions of the approved plan. In the demonstration, *Run the month* (Lan) simulates the platform's month and writes its data into the six source systems; it can be run once per month, after the previous month's data has been loaded.

**Approved plan.** When a plan is approved, its table shows last month's impressions, the planned impressions and the change per group, with who approved it and when. Without an approved plan, a notice states that the month runs on organic traffic (each group receives what it would earn on its own).

**After running the month** the page shows (only immediately after the run):

| Figure | Meaning |
| --- | --- |
| Impressions served | Impressions delivered in the month, with what organic traffic would have been |
| Views | Views of the month, with the organic figure |
| Qualified views | Views watched for at least 5 seconds, the basis of pay |
| Active creators | Active creators at month start, and how many are new |

The table *What the month delivered* gives, per group, the number of creators, organic impressions, impressions served, the ratio of the two (*vs organic*), organic views and views. Views grow more slowly than impressions when a group receives more traffic than it would earn organically, because the simulated audience saturates ([simulation.md](simulation.md)).

## 5. Pay: Month data (step 03, after month close)

**Purpose.** Load the closed month from the six sources and freeze it, as known on the cut-off date, with the quality checks. Payouts are calculated only on frozen data.

**Actions** (Lan): *Load from sources* (available once the month has run) runs the ETL as of the cut-off, noon UTC three days after month end; *Freeze month and run checks* (available once the month is loaded) creates the snapshot and runs the quality gate. Freezing again creates a new snapshot.

**Figures at the top.**

| Figure | Meaning |
| --- | --- |
| Loaded as of | The cut-off date of the loaded data |
| Quality gate | *Passed* when no check failed, *Failed* otherwise, *Not run* before freezing; with the time of freezing |
| Warnings | The number of checks with a warning, and the number failing |
| Rows set aside | Rows that could not be loaded and are not yet resolved, over all months |

**Quality gate.** The six checks of slide 25, each with the measured value, the limit and the result (*Pass*, *Warning*, *Fail*):

| Check as shown | Measured value | Limit | Severity |
| --- | --- | --- | --- |
| Events whose creator is not known yet | Rows set aside because their video or creator is unknown | 0 | Warning |
| View counts agree between loading layers | Number of disagreements among three layer identities (rows received = accepted + set aside; views per video = views per creator; mart views add up) | 0 | Fail |
| Views on videos without a known category | Share of the month's views on videos with an unknown category code | 2% | Fail |
| The fund for the month is set and reasonable | Number of problems among: no budget, reserve outside 0 to 10%, fund more than 30% away from last month's | 0 | Fail |
| Views still waiting for fraud checks | Share of the month's qualified views held because their day has no audit yet | 10% | Warning |
| Duplicate lines in payout calculations | Creators appearing twice in a payout run | 0 | Fail |

**Rows set aside.** Per source and reason (*Creator not known yet*, *Invalid date*, *Unknown code*, *Invalid amount*), the number of rows waiting for a fix in the source; they are retried automatically by every later load.

**Loaded rows per source.** For the latest load of the month and each source table: rows *Received* from the source, *Set aside*, and *Accepted* into the warehouse. When nothing is lost, received = accepted + set aside. Small tables that did not change since the previous load are not copied again, so they show 0 received.

## 6. Pay: Payouts (step 03, after month close)

**Purpose.** Split the month's fund between creators three ways, compare the three, explain any payout, approve one, and pay it.

**Actions.**

- *Calculate payouts* (Lan): runs the three approaches on the latest snapshot of the month with the latest policy version.
- *Submit for approval* (Lan), *Approve* and *Reject* (Minh), *Pay creators* (Hoa, on the approved run), *Download payout file* (on an approved or paid run), *Reproduce this run* (anyone).

**Figures at the top** (for the recommended approach):

| Figure | Meaning |
| --- | --- |
| Budget used | Total pay / distributable budget; 100.0% means the fund is spent exactly |
| Protected creators below floor | Protected Tier 1 creators paid less than their floor, out of all protected creators; green when zero |
| Paid on views | Share of the pay earned on views; the rest is top-up |
| Status | Workflow status of the recommended run |

**Policy.** The policy version used, read-only (it is edited on the Plan page).

**The three approaches.** The latest calculation of each approach this month:

| Approach | Meaning |
| --- | --- |
| Recommended | The Pay LP: rates per category chosen to spend exactly the budget with no protected creator below the floor, the least top-up, and rates as close as possible to last month |
| Same cut for all | Baseline B2: every rate of last month scaled by one factor so that the total equals the budget |
| Keep last month's rates | Baseline B1: last month's rates unchanged; the total floats |

For each, the result, the status, the available actions, and after *Reproduce this run* the reproduction result ("Reproduced exactly (n creators)" or the largest difference in VND).

**Comparison.** One column per approach. A red value marks a broken rule (budget used above 100.5%, or a protected creator below the floor).

| Row | Meaning |
| --- | --- |
| Budget used | Total pay / budget |
| Protected creators below their floor | Count |
| Share paid on views (not top-up) | 1 − top-up / total pay |
| Largest rate change vs last month | The largest relative change of any category rate |
| Protected creators | Number of protected creators |
| Creators paid | Creators with a positive pay |
| Education rate ÷ General rate | Must be at least μ |

**Rate per 1,000 views.** A bar chart per category: last month's rate and the rate of each approach, in VND.

**How creator income changes.** Per approach and per tier (or per main category): the number of eligible creators paid last month, the median change of pay against last month, the change of the worst 10% of creators, and the number below their floor.

**Creators.** The creators of the selected approach, largest payout first: creator, tier at month start, main category, whether protected, last month's pay, this month's pay, and the change. Clicking a row opens the explanation:

| Figure | Meaning |
| --- | --- |
| Payout | This month's pay, with last month's |
| Earned on views | Merit: the sum over categories of paid views × (1 + engagement bonus) × rate / 1,000 |
| Top-up | Cash added to keep a protected creator at the floor (reason `FLOOR_T1`) |
| Fraud correction | The audit adjustment: a claw-back (negative) or a repayment (positive) for earlier months whose fraud audit changed after payment |

The table *Per category* shows: qualified views; views removed as fraud; views held because their day has not been audited yet; views released from earlier months now that their audit is known; average completion; engagement bonus; the rate per 1,000 views; and the amount earned on views. Payout = earned on views + top-up + fraud correction.

## 7. Review (step 04)

**Purpose.** Compare the month with its plan and look at further analyses. The comparison requires an approved plan and an approved payout run for the month; otherwise a notice explains what is missing.

| Figure | Meaning |
| --- | --- |
| Planned impressions | Total impressions of the approved plan |
| Delivered impressions | Impressions the month actually delivered, per creator group at month start |
| Forecast pay | Pay forecast by the plan at last month's rates |
| Actual pay | Pay earned on views in the approved run, with the forecast error (amber above 15%) |

The table *Plan against actual* gives, per group: planned and delivered impressions, the delivery gap, the forecast and actual pay, and the forecast error. Forecast errors are expected: the plan assumes that views scale proportionally with traffic, whereas the audience saturates, and rates change after the month.

**Insights.** A selector chooses one analysis for the month:

| Insight | Content |
| --- | --- |
| Tier 1 retention | Tier 1 creators at quarter start, how many left or became inactive (contract not active at quarter end, or fewer than 8 videos in the last month), and the churn rate |
| New creators | Creators who joined two months earlier: impressions, videos and income in their first 90 days, and whether they reached the graduation bar (8 videos and 1,000,000 VND in a month) |
| Recommendation tests | Impressions, click rate, median dwell time and creators reached per recommender model version and test group |
| Traffic concentration | Share of impressions of the top 10% of creators, and the Gini coefficient of impressions |
| Viewing quality | Plays, average completion and share of plays over 5 seconds by device and app version |
| Payout by province | Creators, total and median payout per province in the approved run |
| Data freshness | The 95th percentile of the delay between an event and its arrival in the warehouse, per source |

The event-based insights use the event samples of the sources (about 10% of creators).

## 8. Models

**Purpose.** Show the calculations behind each decision and the history of the month.

- **Model cards** (*Recommended payout split*, *Keep last month's rates*, *Same cut for all*, *Traffic plan*): what each model takes in, the policy settings it reads, what it decides, the rules it must respect, what it gives back, and for the traffic plan the questions it can answer.
- **Policy versions** of the month: version, the five plan-level settings and the first payout rules, who saved it and when.
- **Run registry:** every payout calculation of the month with its approach, policy version, result, status, who prepared it and when, who decided, who paid and when, and a *Reproduce* button that recalculates the run from its frozen data and policy and reports whether the payouts are identical.
- **Decision log:** every submission, approval, rejection and payment of the month, with the user and the time.

## 9. Walk-through of one month (June 2026)

After the bootstrap, January to May 2026 are complete and June is open. The following sequence takes June through the whole cycle; the user to select is given for each step.

| # | User | Page | Action | What to observe |
| --- | --- | --- | --- | --- |
| 1 | Lan | Plan | Optionally change the floors or d_min and *Save as new version*; *Calculate plan* | T about 1,664 M impressions, 341 new creators, minimum share 10.2%, limit 31.4%; the plan table, the curves and the retention-floor panel |
| 2 | Lan | Plan | *Submit for approval* | Status *Submitted* |
| 3 | Minh | Plan | *Approve* | Status *Approved*; chip *Plan approved* |
| 4 | Lan | Recommender | *Run the month* | Impressions served against organic per group; chip *Month run* |
| 5 | Lan | Pay, Month data | *Load from sources*, then *Freeze month and run checks* | Rows received, set aside and accepted per source; the six checks, gate *Passed* |
| 6 | Lan | Pay, Payouts | *Calculate payouts* | The three approaches; the comparison (only *Recommended* spends 100% with nobody below the floor); rates per category; income change; open a creator to see the explanation |
| 7 | Lan | Pay, Payouts | *Submit for approval* on *Recommended* | Status *Submitted* |
| 8 | Hoa | Pay, Payouts | (no approval button) | Finance cannot approve |
| 9 | Minh | Pay, Payouts | *Approve* | Status *Approved*; a second approval in June would be refused |
| 10 | Hoa | Pay, Payouts | *Pay creators*; *Download payout file* | Status *Paid*; chip *Paid*; the CSV payout file |
| 11 | anyone | Pay, Payouts or Models | *Reproduce this run* | "Reproduced exactly" with the number of creators |
| 12 | anyone | Review | | Plan against actual for June; insights |

To see the February (Tết) comparison of the proposal, select February 2026 and open Pay, Payouts: keeping January's rates uses 126.58% of the budget, the same cut for all leaves 42 protected creators below their floor, and the recommended split uses 100.00% with none below the floor. On the Plan page, February shows its infeasible plan and the reason.
