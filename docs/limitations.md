# Known Limitations

This document lists the known limitations of the current implementation. For each, it states what the limitation is, its impact, and a suggested remedy. The two gaps of slide 28 and the scale test were deliberately left for later; the remaining items were found while building and testing the system.

## 1. Models

### 1.1 Gap 1: the Plan assumes proportional response (slide 28)

**Limitation.** The Plan LP and its forecast of pay and top-up assume that a segment's views and pay scale proportionally with its impressions: 10% more traffic gives 10% more views. The simulated world, like a real audience, saturates: views grow as m_s^α_s with α between 0.6 (NEW) and 0.9 (Tier 1) ([simulation.md](simulation.md) §6).

**Impact.** When a plan moves traffic far from last month, the forecast overstates the views (and pay) of segments that gain traffic and understates the loss of segments that give it up; the forecast top-up of protected creators is therefore biased. The Review page shows the resulting forecast error per segment, but no correction is applied.

**Remedy.** Fit a saturating curve (for example views = a · impressions^α per segment) on the history of past months, use it in the forecast of pay and top-up (and, with a piecewise-linear approximation, in the LP), and keep it only if the measured forecast error drops against the proportional assumption.

### 1.2 Gap 2: the floor after a surge month (slide 28)

**Limitation.** A protected creator's floor is 90% of the mean pay of the last three months. The mean dampens a surge month but does not remove it: after Tết, the floors of the following months still include the February pay.

**Impact.** Top-ups remain. In the demonstration, the DSS pays about 141 million VND of top-up in February, 91 million in March, 393 million in April and 165 million in May (budget 5.0 bn VND). The April top-up is large because the plan lowered Tier 1 traffic: the Plan LP reports the forecast top-up but does not charge it to the budget. The top-up is cash not earned on views and reduces the rates of all other creators, because the total is fixed.

**Remedy.** Charge the forecast top-up to the Plan LP budget (per protected creator, u_i ≥ F_i − m_i · x_T1 / L_T1; tested and set aside because it makes the plan assign the remaining traffic to new creators), cap the total top-up (for example by the reserve carried in), or exclude months marked as seasonal from the mean, comparing the KPIs of the variants over the replayed history.

### 1.3 The February plan is infeasible under the slide model

**Limitation.** The Plan LP's budget constraint prices next month's impressions at last month's pay per impression p_s. In a surge month the capacity forecast T is much larger than last month's traffic: for February, T = 1,621.0 million impressions against 1,245.1 million in January (+30%).

**Impact.** No plan satisfies the budget at ψ = 0.8; a plan exists only for ψ ≤ about 0.64. The February plan stays a draft and February runs on organic traffic. This is the intended behaviour of the model as written on slide 9 and a discussion point: the Pay LP will lower the rates after the surge, but the Plan LP cannot anticipate it.

**Remedy.** Anticipate the rate cut in the budget constraint, for example by scaling every p_s by Σ_s L_s / T (the cut that spends the same budget on the larger traffic); or drop the budget constraint in surge months and rely on the Pay LP to spend exactly the budget; or lower ψ for surge months by policy.

### 1.4 Plans swing to band edges

**Limitation.** The Plan LP is linear, so its optimum lies at a vertex of the feasible region: segments with the highest watch time per impression go to the upper band (`upper_band_ratio` × last month, 1.2 by default) and the others to the lower band (ψ_s × last month).

**Impact.** From one month to the next, a segment can jump between +20% and −20% of its traffic, which is hard to explain to creators and amplifies tier drift (§3.2).

Because the lower band is relative to last month, a tier held at its lower band every month compounds its loss: 0.8^6 ≈ 26% of its traffic remains after six months.

**Remedy.** The per-tier minimum share σ_s (constraint C5) bounds this loss: it is relative to the month's total traffic and does not compound. Further options are a penalty on the change against last month in the objective, narrower per-tier bands, or a multi-month plan with a cumulative share per tier, which would let the model choose the months in which the tiers with low watch time receive more traffic.

### 1.5 Goal-seek on s_new with a zero top-up target is often unreachable

**Limitation.** The forecast top-up compares each protected creator's forecast merit (last month's merit scaled by the segment's traffic) with 90% of last month's pay, which includes last month's top-up. A creator who needed a top-up of more than 10% of pay last month is below the floor in the forecast even when the plan keeps the segment's traffic unchanged.

**Impact.** On real data, "the largest s_new with no forecast top-up" usually has no answer. The user interface therefore pre-fills the top-up target with the current plan's forecast top-up instead of zero. On the worked example of slide 10 the question is answered (22%).

**Remedy.** Express the target as an increase of the top-up over the plan that keeps every segment at last month's traffic, or exclude structural top-ups from the forecast.

### 1.6 Rerun uses the previous month's rates as they are now

**Limitation.** A rerun recomputes a run from its snapshot and policy, but reads last month's approved rates q_c from the currently approved run of the previous month instead of storing them with the run.

**Impact.** If the approval of the previous month were ever changed (a different run approved), a rerun of the following month would use different q_c and could differ from the stored result. In the normal workflow approvals are final and reruns match exactly (May: 2,530 creators, 0 VND difference).

**Remedy.** Store q_c (the previous run identifier) in `payout_run` or freeze it in the snapshot, as is already done for the audit adjustment.

### 1.7 First month without history

**Limitation.** The first month of data has no approved previous run; every category's last-month rate defaults to 10,000 VND (marked as a shortcut in `payout.py`), and no creator is protected because nobody was paid the month before.

**Impact.** January's baselines and rate changes are measured against an arbitrary reference.

**Remedy.** Take the reference rates from a policy field, or seed the history with a real previous month.

### 1.8 Audit adjustment inside the budget

**Limitation.** Following slide 7 literally (decision D4), the audit adjustment a_i is part of the distributed budget, and the floor includes it.

**Impact.** A claw-back from one creator is redistributed to the other creators of the same month through higher rates, and a protected creator who is clawed back receives a larger top-up. This is consistent with the slides but differs from an accounting view in which corrections are settled outside the month's fund (as in the earlier `step-1.md`).

**Remedy.** If required, add a policy switch that settles a_i outside B (the budget equality becomes Σ merit + Σ u = B and the floor applies to merit + u).

## 2. Data management

### 2.1 Late CRM changes do not re-key loaded facts

**Limitation.** The `creator_key` of a fact is resolved when the fact is loaded. A CRM change that arrives after the fact, but is dated on the fact's day or earlier, corrects or splits the creator version, yet the fact keeps the key of the version it was loaded with.

**Impact.** Rare misattribution of a few days of traffic to the previous tier or segment, which persists until the affected facts are loaded again (for example when the source sends a new version of the same video-day).

**Remedy.** When a version is corrected or split retroactively, re-resolve the keys of the affected creator's facts from the change day onwards (the monthly partition rebuild of `fact_creator_category_daily` already offers the mechanism).

### 2.2 A month deleted entirely by Finance keeps its old rows

**Limitation.** `fact_finance_payout_month` is rebuilt for every month present in the latest Finance copy. If Finance deletes a whole month, the month is absent from the copy and is not rebuilt.

**Impact.** The warehouse keeps the deleted month's payouts, and the next month's floors would use them.

**Remedy.** Also rebuild (as an empty partition) every month present in the warehouse but absent from the latest Finance copy.

### 2.3 Category mapping validity dates are ignored, and a remap does not rebuild videos

**Limitation.** The category of a raw code is the mapping with the latest `valid_from`, regardless of the video's date; `dim_video` is loaded when the catalog row arrives and is not recomputed when the mapping changes.

**Impact.** A remapped code applies only to videos loaded after the change, and historical periods cannot have a different mapping.

**Remedy.** Join the mapping on the publication date within `[valid_from, valid_to)`, and when the mapping changes, recompute `dim_video` for the affected codes and rebuild the affected months of `fact_video_daily` and `fact_creator_category_daily`.

### 2.4 Untracked CRM attributes change only with the next tracked change

**Limitation.** A new creator version opens only when a tracked attribute changes (tier, contract identifier, type and status, province, country, payout method, deletion flag, primary category). Other attributes (handle, partner manager, contract dates) are copied into the version that is created, but a change of only those attributes opens no version.

**Impact.** Such attributes can be stale in `dim_creator` until the next tracked change.

**Remedy.** Track every business attribute, or keep the untracked ones in a Type 1 (overwrite) companion table.

### 2.5 Event tables are samples

**Limitation.** The simulated sources hold plays and impressions for about 10% of creators only (one to five events per creator-day).

**Impact.** The analyses based on events (recommender experiment X1, viewing quality X4, data freshness X6) describe the sample, not the platform. The payout and plan models are not affected: they use the complete daily rollups.

**Remedy.** At production scale, load the full event logs (partitioned by month) and keep the daily rollups as the model input.

## 3. Simulation and scale

### 3.1 No scale test at 10 times the data (slide 28, step 5)

**Limitation.** The ETL and solve times have been measured only at the demonstration size (2,000 creators: about 3 to 4 seconds per ETL batch, milliseconds per LP, about 75 seconds for the whole bootstrap).

**Impact.** The behaviour at production volume is not demonstrated.

**Remedy.** Run the bootstrap with 20,000 creators and full event samples, and measure ETL time per layer, query time of Q1 to Q3 and Q13, and solve time of both LPs.

### 3.2 Simulator tier drift

**Limitation.** The simulator does not keep the tier mix stationary: Tier 1 traffic grows by about 10% per month in the replayed history (from 490 million impressions in January to 693 million in May), driven by graduations of Tier 1 creators from NEW, promotions, and plans that place Tier 1 at the upper band edge.

**Impact.** Month-to-month comparisons mix the effect of the policy with the drift of the world.

**Remedy.** Calibrate the promotion and demotion rates so that the tier shares stay constant without a plan, and compare policies on the same simulated months.

## 4. Operations and security

### 4.1 Integration tests share the source databases

**Limitation.** The integration tests create their own source databases (with prefixes such as `check_`, `world_`) but all attach them under the same ClickHouse names `src_<database>`.

**Impact.** Two integration test files running in parallel overwrite each other's attachments; the files must be run one at a time. The API flow test also resets the demonstration databases (it runs a small bootstrap), so the bootstrap must be run again afterwards.

**Remedy.** Make the ClickHouse database names of the sources configurable per test run.

### 4.2 Demonstration security

**Limitation.** The demo users have no passwords; the user is chosen in the interface and sent in a header. PostgreSQL uses trust authentication and MySQL an empty root password.

**Impact.** Suitable for a local demonstration only.

**Remedy.** Put real authentication (for example single sign-on) in front of the API, derive the role from the authenticated identity, and set database passwords through the environment variables (`PG_PASSWORD`, `MYSQL_PASSWORD`, `CH_PASSWORD`).
