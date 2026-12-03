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
- **Month selector** (top left). The month the pages show; each month in the list is marked *Open*, *Payout approved* or *Paid*. On opening, the first month that is not yet paid is selected; after the bootstrap this is June 2026.
- **Progress chips** next to the month: *Plan approved*, *Month run*, *Data loaded*, *Payout approved*, *Paid*. A filled chip means the step is done for the selected month.
- **Pills.** *Calculated* means the model found a solution (or, for a baseline, simply applied its rule); *Not possible* means the linear program is infeasible. Workflow statuses are *Draft*, *Submitted*, *Approved*, *Rejected* and *Paid*.
- **Decisions.** *Reject* opens a dialog that requires a reason; the reason is stored with the rejection in the decision log. Once a plan or a payout run of the month is approved, the other plans or runs of the month show "Another plan is approved for this month" (or run) instead of *Approve* and *Reject*, because the database allows one approved item per month.
- **Closed months.** A month whose payout is paid is closed: the pages show a notice *Month closed*, and every action that would add data or results to the month (running the month, loading, freezing, calculating, trials, saving a policy version, submitting) is unavailable. The results of the month remain visible and can still be explained and reproduced.
- **Number formats.** Amounts are in VND; "mn" means million and "bn" billion. "M" after impressions or views means million. Changes are relative to last month (−20.0% means one fifth less).

## 3. Plan (step 01, before the month)

**Purpose.** Decide how many feed impressions each creator group receives in the selected month. Creator groups (segments) are *New creators* (within 90 days of joining), *Tier 1*, *Tier 2* and *Tier 3*. The page requires that the previous month has an approved payout run, because last month's pay per impression comes from it; otherwise it shows the reason in a red notice.

**Actions.**

- *Calculate plan* (Lan): solves the Plan LP with the selected policy version and stores the result as a new plan.
- *Save as new version* (Lan): stores every field of the form, Plan and Pay settings alike, as the next policy version; earlier versions remain unchanged.
- *Try* (Lan): solves the Plan LP with the unsaved values of the form (only the edited Plan fields and the fund, the reserve and the floor apply, because the payout rules do not enter the Plan LP) and adds a row *Trial (not saved)* to the plan result, next to the displayed plan. The trial is not stored and cannot be submitted or approved.
- *Submit for approval* (Lan, on a feasible draft plan), *Approve* and *Reject* (Minh, on a submitted plan).

**Figures at the top.**

| Figure | Meaning |
| --- | --- |
| Traffic this month | T: the impressions Content Distribution forecasts for the whole feed this month, in millions, with last month's total and the change. The Analyst can type another T (for example to show a holiday surge); the curves, Try and Calculate plan then use it, the plan stores it, and *Use forecast* restores the forecast |
| Budget B | The budget of the month, with its calculation: fund × (1 − reserve) + the reserve carried in from last month. The budget constraint of the Plan LP and the budget curve depend on it. |
| Most new creators can get | s_new_max = 1 − Σ max(ψ_s × last month's impressions of tier s, σ_s × T) / T over Tier 1, 2 and 3: the largest share of impressions new creators can receive while every established tier keeps its minimum traffic. A minimum share above this cannot be planned. |
| Minimum share for new creators | s_new = d_min × number of new creators at month start / T, with the share new creators received last month |
| Planned watch time | Total watch time of the selected plan, in million hours |
| Forecast top-up | For the selected plan, the cash the platform is expected to add to keep protected creators at their floor if their pay scales with their group's traffic; the plan result shows it per group. Shown in amber when positive. |

**Policy for the month.** The policy version is the commitment of the month, so the Plan page and the Payouts page show the same editor with every policy field, and either page saves a complete new version. The version selector shows which policy version is displayed and who saved it. The editor groups the fields by the model that uses them: *Budget and floor* (fund, reserve and floor, used by both the Plan and the Payouts), *Traffic plan* (d_min and the tier table, used by the Plan) and *Payout rules* (the category priorities and the remaining payout fields, used by the Payouts). Lan edits the fields; other users, and every user in a month whose payout is paid, see them read-only. The fields:

| Field | Meaning |
| --- | --- |
| Monthly fund (VND) | The fund for the month (5,000,000,000 by default) |
| Held back for late fraud | Reserve ρ (4% by default). The month distributes fund × (1 − ρ) plus the reserve held back last month: 4.8 bn VND in the first month and 5.0 bn VND afterwards |
| Protected creators keep at least | Floor φ: a protected creator receives at least this share of the mean pay of the last three months (90%) |
| Impressions per new creator (d_min) | The impressions each new creator should receive to overcome the cold start, set from experience (500,000 at the scale of the simulation). The page derives the minimum share of new creators as d_min × number of new creators at month start / traffic and shows it in the indicator row. |
| Tier table: Keeps at least, of last month | ψ_s per tier: the tier keeps at least this share of its impressions of last month (80% for each tier) |
| Tier table: Reaches at most, of last month | u_s per tier: the tier receives at most this multiple of last month's impressions (120% for each tier) |
| Tier table: Minimum share of all traffic | σ_s per tier: the tier receives at least this share of all impressions of the month (0%, inactive). Unlike ψ_s, this floor does not shrink when the tier loses traffic, so it prevents a tier from losing its traffic over many months. |
| Videos per month to count as active | n_min: a Tier 1 creator must publish at least this many videos in the month to be protected (8) |
| Category priorities: rules "Category at least × of another category" | Each rule keeps the rate of one category at least a multiple of another category's rate (default: Education at least 1.2 × General). Rules can be added for any pair of categories or removed; with no rule, no category is favoured |
| Lowest rate per 1,000 views (VND) | r_min (5,000) |
| Largest engagement bonus | β_max (20%) |
| Bonus starts at completion of / Full bonus at completion of | CR_0 and CR_1: the bonus grows linearly from 0 at CR_0 to β_max at CR_1 average completion (30% and 70%) |
| Extra top-up allowed to keep rates steady | ε: the second stage of the Pay LP may spend up to this much more top-up than the minimum in order to keep rates close to last month (1%) |

**Last month, per creator group.** The starting point of the plan: for each group, last month's impressions (L, millions), watch time per impression in seconds (w) and pay per impression in VND at last month's approved rates (p).

**Plan result.** A selector lists the plans calculated for the month by policy version and calculation time; it opens on the approved plan when one exists, otherwise on the latest plan. The result and status pills and the plan's settings follow, starting with the policy version the plan used. For a feasible plan the table shows, per group: last month's impressions, planned impressions, the change, *Limit reached* (*Upper band*, *Lower band*, *Minimum share*, *New-creator minimum* or *None*), the forecast watch time, the forecast pay at last month's pay per impression scaled by last month's traffic / T, and the forecast top-up of the group (*None* when zero). A total row adds up the groups; its *Limit reached* is *Budget* when the forecast pay reaches the budget B, and its forecast pay states the share of B. For an infeasible plan, a red notice explains why: either the minimum share for new creators exceeds the limit allowed by ψ, or paying for the planned traffic, at last month's rates adjusted for the change in capacity, would exceed the budget.

**Trial.** After *Try*, a table compares the displayed plan with the row *Trial (not saved)*: the result, the watch time in million hours with three decimals and its difference to the plan, the forecast top-up, the minimum and the largest share of new creators, and the impressions per group. An infeasible trial states its reason as for a plan.

**Charts.**

- *Watch time against the new-creator share.* Each point is a complete plan at the policy's ψ for a minimum new-creator share from 0% to 50% (in steps of 2%); the vertical axis is total watch time in million hours. The red dashed line marks the limit s_new_max, the grey dotted line the policy's s_new. The flat part of the curve is where the minimum does not bind; beyond the limit no plan exists.

**Watch time against the budget.** Each point is a complete plan with the budget scaled from 80% to 120%; a dotted line marks the current budget. The slope is the watch time gained per additional VND (the shadow price of the budget); a flat part means that more budget adds nothing. Budgets at which no plan exists are shaded as *No plan possible* and listed below the chart, because the minimum traffic of the policy would cost more than the budget.

## 4. Recommender (step 02, during the month)

**Purpose.** During the month the feed recommender serves each creator group the impressions of the approved plan. In the demonstration, *Run the month* (Lan) simulates the platform's month and writes its data into the six source systems; it can be run once per month, after the previous month's data has been loaded.

**Approved plan.** When a plan is approved, its table shows last month's impressions, the planned impressions and the change per group, with who approved it and when. Without an approved plan, a notice states that the month runs on organic traffic (each group receives what it would earn on its own).

**After running the month** the page shows the summary of the run, which the application stores, so the summary remains available whenever the month is selected again:

| Figure | Meaning |
| --- | --- |
| Impressions served | Impressions delivered in the month, with what organic traffic would have been |
| Views | Views of the month, with the organic figure |
| Qualified views | Views watched for at least 5 seconds, the basis of pay |
| Active creators | Active creators of the month, and how many are new: those new at month start plus those who joined during the month (the Plan page counts only the former) |

The table *What the month delivered* gives, per group, the number of creators, organic impressions, impressions served, the ratio of the two (*Impressions vs organic*), organic views, views and their ratio (*Views vs organic*). Views grow more slowly than impressions when a group receives more traffic than it would earn organically, because the simulated audience saturates ([simulation.md](simulation.md)).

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

**Quality gate.** The six checks of slide 25 in the order 1 to 6, each with its number, the measured value, the limit, and the result (*Pass*, *Warning*, *Fail*). For check 4 the measured value shows the reserve and the change of the fund against last month, and the limit shows the reserve and fund-change limits of the version used:

| Check as shown | Measured value | Limit | Severity |
| --- | --- | --- | --- |
| Events whose creator is not known yet | Rows set aside because their video or creator is unknown | 0 | Warning |
| View counts agree between loading layers | Number of disagreements among three layer identities (rows received = accepted + set aside; views per video = views per creator; mart views add up) | 0 | Fail |
| Views on videos without a known category | Share of the month's views on videos with an unknown category code | Business limit (2%) | Fail |
| The fund for the month is set and reasonable | Number of problems among: no budget, reserve above its business limit (10%), fund further from last month's than its business limit (30%) | 0 | Fail |
| Views still waiting for fraud checks | Share of the month's qualified views held because their day has no audit yet | Business limit (10%) | Warning |
| Duplicate lines in payout calculations | Creators appearing twice in a payout run | 0 | Fail |

**Business limits of the quality gate.** The limits of the three business checks (unknown category share, reserve, change of the fund, views waiting for audits), saved as versions. Minh (Approver) or Hoa (Finance) edits them and presses *Save as new version*; the new version applies the next time a month is frozen, and the gate table shows which version each limit came from. When a newer version exists than the one the displayed freeze used, a notice says so and asks to freeze the month again to apply it. The technical checks (1, 2 and 6) keep fixed limits.

**Rows set aside.** Per source and reason (*Creator not known yet*, *Invalid date*, *Unknown code*, *Invalid amount*), the number of rows waiting for a fix in the source; they are retried automatically by every later load.

**Loaded rows per source.** For the latest load of the month and each source table: rows *Received* from the source, *Set aside*, and *Accepted* into the warehouse. When nothing is lost, received = accepted + set aside. Small tables that did not change since the previous load are not copied again, so they show *Unchanged*.

## 6. Pay: Payouts (step 03, after month close)

**Purpose.** Split the month's fund between creators three ways, compare the three, explain any payout, approve one, and pay it.

**Actions.**

- *Calculate payouts* (Lan): runs the three approaches on the latest snapshot of the month with the latest policy version.
- *Try*, *Reset* and *Save as new version* (Lan), in the policy editor described below.
- *Submit for approval* (Lan), *Approve* and *Reject* (Minh), *Pay creators* (Hoa, on the approved run), *Download payout file* (on an approved or paid run), *Reproduce this run* (anyone).

**Figures at the top** (for the recommended approach):

| Figure | Meaning |
| --- | --- |
| Budget used | Total pay / distributable budget; 100.0% means the fund is spent exactly |
| Protected creators below floor | Protected Tier 1 creators paid less than their floor, out of all protected creators; green when zero |
| Paid on views | Share of the pay earned on views; the note gives the total top-up and the number of creators topped up |
| Status | Workflow status of the recommended run |

**Policy for the month.** The same editor as on the Plan page, with every policy field in the groups *Budget and floor*, *Traffic plan* and *Payout rules* and the meanings given there. A version selector opens on the policy version used by the payouts on screen (the latest version when no payouts exist yet). Lan can edit the fields; other users, and every user once the month is paid, see them read-only. A notice appears when a newer policy version exists than the one the payouts used, because only *Calculate payouts* applies the newer version.

- *Try* solves the Pay LP on the frozen month data with the edited values; only the edited fields of *Budget and floor* and *Payout rules* apply, because the traffic plan settings do not enter the Pay LP. The result appears as a column *Trial (not saved)* in the comparison and as a bar in the rate chart, and a notice states the trial's budget and total top-up. A trial is not stored: it does not count as a run of the month and cannot be submitted, approved, exported or paid. When no split exists, for example because the floors exceed the budget, the notice states the reason.
- *Reset* restores the values of the policy version and removes the trial.
- *Save as new version* stores every field of the form, Plan and Pay settings alike, as the next policy version. An official run with these settings then requires *Calculate payouts*.

When the frozen month failed the quality gate, a notice names the failed checks; payouts can then be calculated for review but not approved.

**The three approaches.** The latest calculation of each approach this month:

| Approach | Meaning |
| --- | --- |
| Recommended | The Pay LP: rates per category chosen to spend exactly the budget with no protected creator below the floor, the least top-up, and rates as close as possible to last month |
| Same cut for all | Baseline B2: every rate of last month scaled by one factor so that the total equals the budget |
| Keep last month's rates | Baseline B1: last month's rates unchanged; the total floats |

For each, the result, the status, the available actions, and after *Reproduce this run* the reproduction result ("Reproduced exactly (n creators in the snapshot)" or the largest difference in VND).

**Comparison.** One column per approach. A red value marks a broken rule (budget used above 100.5%, or a protected creator below the floor).

| Row | Meaning |
| --- | --- |
| Budget used | Total pay / budget |
| Protected creators below their floor | Count |
| Share paid on views (not top-up) | 1 − top-up / total pay |
| Total top-up (VND) | Cash added to keep protected creators at their floor |
| Creators topped up | Number of creators who receive a top-up |
| Largest rate cut vs last month | The largest relative decrease of any category rate |
| Largest rate rise vs last month | The largest relative increase of any category rate |
| Protected creators | Number of protected creators |
| Creators paid | Creators with a positive pay |
| Category priority rules broken | Number of the policy's priority rules that the approach's rates break; 0 for the recommended split |

**Rate per 1,000 views.** A bar chart per category: last month's rate and the rate of each approach, in VND.

**Weighted views by category.** Per category, the weighted views (paid views × (1 + engagement bonus), on which the rates are paid) of this month and of last month, and the change. A category whose views grew more than the others tends to receive the larger rate cut, because the budget is fixed.

**Goal seeking.** Shown once the recommended run is calculated. Two questions start from a target and return the setting that reaches it, solved on the month's frozen data with the run's policy:

- *Highest floor within a top-up limit.* Enter the top-up Finance accepts (default 50 M VND) and press *Calculate*. The answer is the highest floor ratio (share of the mean pay of the last three months) whose minimal top-up stays within the limit, with the resulting top-up and largest rate cut; an answer of 100.0% is marked as the upper end of the search. In February 2026 (Tết), a 50 M VND limit gives a floor of 77.4% instead of 90%.
- *Budget that limits the rate cut.* Enter the largest acceptable rate cut against last month (default 15%) and press *Calculate*. The answer is the smallest budget for which no category rate falls by more than that share, searched up to twice the current budget. When the current budget already keeps every cut within the limit, the answer says so instead of suggesting a smaller budget. In February 2026, keeping every cut within 15% needs about 5.85 bn VND instead of 5.0 bn VND.

Each answer has a *Try this value* button (Lan) that writes the answer into the policy editor and runs a trial. For the floor, the form receives the floor ratio. For the budget, the form receives the fund that yields that budget, fund = (B − reserve carried in) / (1 − reserve), because the budget includes the reserve held back last month. The trial's top-up may exceed the goal-seeking answer by up to the tolerance ε, because goal seeking reports the minimal top-up of stage 1. To make a tried value official, save the settings as a new policy version and calculate the payouts again.

**How creator income changes.** Per approach and per tier (or per main category): the number of eligible creators paid last month, the median change of pay against last month, the change of the worst 10% of creators, and the number below their floor.

**Creators.** The creators of the selected approach, largest payout first: creator, tier at month start, main category, whether protected, last month's pay, this month's pay, and the change. A search field finds a creator by identifier. Clicking a row opens the explanation:

| Figure | Meaning |
| --- | --- |
| Payout | This month's pay, with last month's |
| Earned on views | Merit: the sum over categories of paid views × (1 + engagement bonus) × rate / 1,000 |
| Floor | For a protected creator, the floor F_i = floor ratio × the mean pay of the paid months among the last three, with that mean; otherwise *Not protected* |
| Top-up | Cash added to keep a protected creator at the floor (reason *Kept at the floor*) |
| Fraud correction | The audit adjustment: a claw-back (negative) or a repayment (positive) for earlier months whose fraud audit changed after payment |

The table *Per category* shows: qualified views; views removed as fraud; views held because their day has not been audited yet; views released from earlier months now that their audit is known; the paid views (qualified − removed − held + released); the engagement bonus; the weighted views (paid views × (1 + bonus)); the rate per 1,000 views; and the amount earned on views (weighted views × rate / 1,000). Payout = earned on views + top-up + fraud correction.

## 7. Review (step 04)

**Purpose.** Compare the month with its plan and look at further analyses. The comparison requires an approved plan and an approved payout run for the month; otherwise a notice explains what is missing.

| Figure | Meaning |
| --- | --- |
| Planned impressions | Total impressions of the approved plan |
| Delivered impressions | Impressions the month actually delivered, per creator group at month start |
| Forecast pay | Pay forecast by the plan at last month's rates |
| Actual pay | Pay earned on views in the approved run, with the forecast error (amber above 15%) |
| Top-up paid | Top-up of the approved run, with the plan's forecast top-up |

The table *Plan against actual* names the approved plan and its policy version, and gives, per group: planned and delivered impressions, the delivery gap, the forecast and actual pay, the forecast error, the forecast top-up and the top-up paid. Forecast errors are expected: the plan assumes that views scale proportionally with traffic, whereas the audience saturates, and rates change after the month.

**Insights.** A selector chooses one analysis for the month:

| Insight | Content |
| --- | --- |
| Tier 1 retention | Tier 1 creators at quarter start, how many left or became inactive (contract not active at quarter end, or fewer than 8 videos in the last month), and the churn rate |
| New creators | Creators who joined two months earlier: impressions, videos and income in their first 90 days, and whether they reached the graduation bar (8 videos and 1,000,000 VND in a month) |
| Recommendation tests | Impressions, click rate, median dwell time and creators reached per recommender model version and test group |
| Traffic concentration | Share of impressions of the top 10% of creators, and the Gini coefficient of impressions |
| Viewing quality | Plays, average completion and share of plays over 5 seconds by device and app version |
| Payout by province | Creators, total and median payout per province (by name) in the approved run |
| Data freshness | For the events of the month, the 95th percentile of the delay between an event and the cut-off of the batch that loaded it (for fraud audits, the time the audit was recorded), per source |

The event-based insights use the event samples of the sources (about 10% of creators).

## 8. Models

**Purpose.** Show the calculations behind each decision and the history of the month.

- **Model cards** (*Recommended payout split*, *Keep last month's rates*, *Same cut for all*, *Traffic plan*): in business terms with the symbols in parentheses, what each model takes in, the policy settings it reads, what it decides, the rules it must respect, what it gives back, and the questions it can answer.
- **Policy versions** of the month: version, the fields changed from the previous version, the plan-level settings, the first payout rule and the category priorities, who saved it and when.
- **Run registry:** every payout calculation of the month with its run and snapshot identifiers, approach, policy version, result, status, who prepared it and when, who decided, who paid and when, and a *Reproduce* button that recalculates the run from its frozen data and policy and reports whether the payouts are identical.
- **Decision log:** every submission, approval, rejection and payment of the month, with the user, the time and the comment (the reason of a rejection).

## 9. Walk-through of one month (June 2026)

After the bootstrap, January to May 2026 are complete and June is open. The following sequence takes June through the whole cycle; the user to select is given for each step.

| # | User | Page | Action | What to observe |
| --- | --- | --- | --- | --- |
| 1 | Lan | Plan | Optionally change the bands or d_min, *Try*, and *Save as new version*; *Calculate plan* | T about 1,664 M impressions (+4.5% on May), budget B 5.0 bn VND, 341 new creators, minimum share 10.2%, limit 31.4%; the plan table with the limit reached per group, and the curves |
| 2 | Lan | Plan | *Submit for approval* | Status *Submitted* |
| 3 | Minh | Plan | *Approve* | Status *Approved*; chip *Plan approved* |
| 4 | Lan | Recommender | *Run the month* | Impressions and views served against organic per group; chip *Month run* |
| 5 | Lan | Pay, Month data | *Load from sources*, then *Freeze month and run checks* | Rows received, set aside and accepted per source; the six checks, gate *Passed* |
| 6 | Lan | Pay, Payouts | *Calculate payouts* | The three approaches; the comparison (only *Recommended* spends 100% with nobody below the floor); rates per category; income change; open a creator to see the explanation |
| 7 | Lan | Pay, Payouts | *Submit for approval* on *Recommended* | Status *Submitted* |
| 8 | Hoa | Pay, Payouts | (no approval button) | Finance cannot approve |
| 9 | Minh | Pay, Payouts | *Approve* | Status *Approved*; the other runs of June show "Another run is approved for this month" |
| 10 | Hoa | Pay, Payouts | *Pay creators*; *Download payout file* | Status *Paid*; chip *Paid*; notice *Month closed*; the CSV payout file |
| 11 | anyone | Pay, Payouts or Models | *Reproduce this run* | "Reproduced exactly" with the number of creators |
| 12 | anyone | Review | | Plan against actual for June; insights |

To see the February (Tết) comparison of the proposal, select February 2026 and open Pay, Payouts: keeping January's rates uses 119.85% of the budget, the same cut for all leaves 44 of 131 protected creators below their floor, and the recommended split uses 100.00% with none below the floor. On the Plan page, February shows its approved plan: every tier at its upper band and the remaining capacity, 278.9 M impressions (+120%), given to new creators.
