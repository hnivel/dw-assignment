# World Simulator

The DSS needs a platform to decide about. Since no real platform data is available, a **world simulator** ([be/app/world.py](../be/app/world.py)) plays the platform and its recommender: month by month it writes into the six source databases what the operational systems of a short-video platform would contain, with the timestamps those systems would give the rows, including the defects that real sources exhibit. This document describes what the simulator writes, the dirty data it injects, the Tết surge, fraud and audits, the response of views to an approved traffic plan, determinism, and the calibration of the resulting data.

## 1. Role in the system

The simulator stands in for the outside world; it is not part of the DSS. It never writes into the warehouse or the application database; it writes only into the sources (decision D2: month-by-month simulation). The ETL then reads the sources as any warehouse would.

The simulation is sequential. Month `m` is simulated **after** month `m`'s plan has been approved, so the traffic of each segment can follow the plan, and **after** month `m − 1` has been loaded by the ETL. The second condition matters because the CRM overwrites rows in place: simulating month `m` updates contract rows with promotion dates in month `m`, and a later ETL of month `m − 1` would no longer find those creators' rows in the state it must see (the as-of filter would exclude the overwritten rows). The API enforces the order (`POST /api/world/{m}/simulate` returns HTTP 409 "Load month m − 1 through the ETL first", and refuses to simulate a month twice).

Two functions form the interface:

- `seed(creators, start, months, prefix="")`: resets the six source databases and writes the world before its first month.
- `simulate_month(month_key, plan=None, prefix="")`: writes everything that happens in the month; `plan` maps each segment to its planned impressions. It returns a summary per segment: active creators, organic and served impressions, organic and actual views, the traffic multipliers, the total qualified views, and the number of new creators who joined during the month. The application stores the summary in the table `month_simulation`, and the Recommender page displays it whenever the month is selected.

The `prefix` lets the tests simulate into separate copies of the sources (for example `world_video_analytics`).

## 2. Seeding the world

`seed` writes:

| Source | Rows written |
| --- | --- |
| S4 CRM | `creators` creators (2,000 by default) with join dates spread uniformly from 1 June 2024 to the start month, at a random time between 08:00 and 20:00. Tier mix 7% Gold (T1), 25% Silver (T2), 68% Bronze (T3). Primary category mix: Entertainment 32%, Music 22%, General 20%, Technology 14%, Education 12%. 3% of contracts `PAUSED` and 2% `ENDED` (stamped on the day before the start month); the rest `ACTIVE`. 15% exclusive contracts, 25% paid by e-wallet. |
| S6 Reference | Category mappings for S1 codes and CRM names; the holiday calendar of 2024 to 2027 (New Year, 30 April, 1 May, 2 September with season index 1.10; the Tết Nguyên Đán days with season index 1.80, in 2026 the five days from 16 February); province and country mappings. |
| S5 Finance | A fund budget for every month of the horizon: 5,000,000,000 VND with reserve `4` (4%), approved by Hoa on the 20th of the previous month. |
| S1 Video Analytics | The catalog rows of the uploads of the month before the start, so the first month already has videos collecting views. |
| S2 Content Distribution | The capacity forecast of the first month, created on the 25th of the previous month. |

## 3. One simulated month

`simulate_month(m, plan)` performs the following steps.

1. **New creators.** A Poisson number of joiners with mean 5% of the active creators joins on random days of the month; 10% receive a Silver contract and the rest Bronze; all are active. Their CRM rows are written with `updated_at` equal to the join time.
2. **Tier changes.** 3% of the active creators who joined before the month change tier: Tier 1 is demoted to Tier 2, Tier 3 promoted to Tier 2, and Tier 2 promoted to Tier 1 or demoted to Tier 3 with equal probability. Each change is an `UPDATE` of the CRM contract row, stamped on a random day of the month between 10:00 and 11:00, which overwrites the previous tier.
3. **Uploads.** Every active creator uploads a number of videos that depends on the creator's tier (Tier 1 12, Tier 2 7, Tier 3 4, plus 0 to 2), on days after joining. 80% of the videos are in the creator's primary category; the category code in the catalog uses legacy variants. Durations are 15 to 180 seconds. The catalog row is written 1 to 10 minutes after the upload.
4. **Organic traffic.** Every video collects views for 21 days from its publication: base views per day by the creator's segment at the start of the month (NEW 2,200, Tier 1 30,000, Tier 2 8,000, Tier 3 2,000), decaying as 1 / (1 + age / 3), multiplied by a noise factor between 0.6 and 1.4 and by the Tết surge (§5). Impressions are views times an impressions-per-view ratio that depends on the segment (NEW 4.0, Tier 1 1.6, Tier 2 2.2, Tier 3 2.8, plus up to 0.4): new creators need more impressions per view.
5. **Plan response** (§6), then **fraud** (§7).
6. **Engagement.** Qualified views (watched at least 5 seconds) are 70% to 90% of views; the average watch percentage is 35% plus 15 points for Education plus up to 30 points, capped at 95%; watch seconds follow from the duration; clicks are 5% to 15% of impressions; likes, comments, shares, saves and follows are fixed shares of views.
7. **Writes to the sources:**

| Source table | Content | Timestamp given |
| --- | --- | --- |
| S1 `video_catalog` | The month's uploads | `updated_ts` minutes after upload (three exceptions, §4) |
| S1 `video_daily_stats` | One row per video and day: views, qualified views, watch percentage, watch seconds, engagement counts | `updated_at` 01:00 Vietnam time on the next day |
| S2 `impression_daily` | One row per video and day: impressions and clicks, upper-case video identifier | `updatedAt` 01:00 Vietnam time on the next day |
| S3 `AuditResults` | One audit per creator-day with views, and revisions (§7) | `AuditedAtLocal` one to thirteen days later, revisions fifteen days after the first audit |
| S1 `play_events` | A sample of plays (§4) | `event_ts` within the day |
| S2 `impression` | A sample of impressions with model and experiment JSON (§4) | `servedAt` within the day, Vietnam time |
| S4 `creator`, `contract` | Joiners (inserted) and tier changes (updated in place) | Join time; change time |
| S2 `capacity_forecast` | The forecast of next month's impressions per surface (§8) | The 25th of the month, 10:00 |

## 4. Dirty data injected

The defects are chosen so that every cleaning rule of the ETL ([data-management.md](data-management.md) §3) is exercised.

| Defect | Where | How it is injected |
| --- | --- | --- |
| Three identifier forms for one creator | S1, S3, S4, S5 | `123` in S1 and the CRM, `cr_000123` in audits, `CR000123` in the CRM code and in Finance |
| Two video identifier forms | S1, S2 | `v000123456` in S1, `V000123456` in S2 |
| Legacy and inconsistent category codes | S1 catalog | `101` and `101_v2` for Education, `tech` and `Tech ` (trailing space), `ent` and `ENT `, `music`, `general` |
| Unmapped category code | S1 catalog | 0.5% of uploads carry `zz_legacy`, which the ETL maps to `GENERAL` and flags |
| Dirty reference data | S6 | Source systems written as ` video_analytics` and `crm`; standard categories as `edu`, `Music `, `ent `; province names with leading spaces, double spaces, lower case and decomposed Unicode (NFD); lower-case codes such as `hn` and `vn`; the Tết holiday name in NFD in odd years |
| Free-text location | S4 | Provinces such as `Hà Nội`, `ha noi`, ` HÀ NỘI`, `tp hcm`, ` tp   hcm `; countries `Việt Nam`, `Viet Nam`, `vietnam`, `VIET NAM` |
| Mixed codes and sentinels | S4 | Gender `M`, `Nam`, `F`, `Nữ` or empty; 10% of birth dates `1900-01-01` (unknown); payout method in lower case |
| Duplicate events | S1 `play_events` | 1% of the sampled plays are written twice with the same `event_id` |
| Late catalog rows | S1 | Three videos published on the last day of the month have their catalog row written one day after the month's ETL cut-off; their statistics and impressions are rejected with `NO_CREATOR` in that batch and load in the next one |
| Late and revised audits | S3 | §7 |
| Event samples | S1, S2 | Plays and impressions are written for about 10% of creators (a stable choice per creator), one to five events per creator-day; the full event volume would be hundreds of millions of rows per month. The daily facts use the complete daily rollups instead. |
| Overwritten rows | S4, S5 | Promotions overwrite contract rows; Finance payments replace the whole period |

## 5. Tết

Tết Nguyên Đán 2026 falls on 16 February. Between 10 and 25 February the daily views of every video are multiplied by a category factor: Entertainment 1.8, Music 1.5, General 1.3, Education and Technology 1.0. The integration test `test_tet_surge_lifts_entertainment_views` checks that the average daily views of Entertainment videos during the surge exceed 1.4 times those of 1 to 9 February.

The surge is the source of the February conflict between the budget and the floors (slide 5): at January's rates February's views would cost 119.85% of the budget, and a uniform cut breaks the floors of 44 of the 131 protected creators, whereas the DSS cuts mainly the Entertainment and General rates ([model-management.md](model-management.md) §7.4). The surge also raises the capacity forecast of February about 30% above January's impressions; because the established tiers are limited by their upper bands, the February plan gives the remaining capacity to the new creators.

## 6. Plan response: a saturating curve

When a plan is approved for the month, the recommender serves each segment its planned impressions. The simulator computes the segment's organic impressions O_s (what the segment would earn on its own), the multiplier m_s = x_s / O_s, and then:

- impressions of every video-day of the segment are multiplied by m_s;
- views are multiplied by m_s^α_s, with α_NEW = 0.6, α_T3 = 0.75, α_T2 = 0.8 and α_T1 = 0.9.

Because every α is below 1, views grow more slowly than impressions: doubling the impressions of new creators multiplies their views by 2^0.6 ≈ 1.52 only (test `test_plan_doubles_new_impressions_with_saturating_views`, which also checks that the other segments are unaffected). The response saturates most for new creators, whose audience is least proven.

This curve is the simulator's **truth**. The Plan LP, as written on slide 9, assumes that views and pay scale proportionally with traffic. The difference between the two is Gap 1 of slide 28: fitting a saturating curve on past months and measuring the forecast error is future work ([limitations.md](limitations.md)). The Review page already reports the forecast error of pay per segment.

## 7. Fraud and audits

**Fraud.** 3% of creators are fraudulent (a stable trait per creator). On 25% of their days (again a stable choice per creator-day) their views are tripled: a spike.

**Audits.** Trust & Safety audits every creator-day with views:

| Case | Verdict | Invalid traffic | Reason |
| --- | --- | --- | --- |
| Normal day | `OK` | 0% to 3% | `none` |
| Spike day of a fraudulent creator | `SUSPICIOUS` | 30% to 60% | `bot_farm` |
| Creators whose identifier is a multiple of 997, on 15 March 2026 (the 15th of the third simulated month) | `BANNED` | 90% | `policy` |

The first revision is recorded 24 to 96 hours after the traffic day for 90% of creator-days and 96 to 312 hours (four to thirteen days) after it for the other 10%. 1% of audits (never a ban) receive a second revision fifteen days after the first: `SUSPICIOUS`, invalid traffic raised by 20 points, reason `view_loop`. Because the ETL cut-off is three days after month end, the audits of the last days of a month are usually still missing at the payout: those days are held and paid the following month, and the revisions of already paid days produce audit adjustments. A banned day makes the creator suspended for the month and therefore not eligible.

## 8. Capacity forecast

At the end of each simulated month (on the 25th, 10:00) Content Distribution publishes the forecast of next month's impressions: the simulator computes the organic impressions next month would produce (the videos still collecting views plus next month's expected uploads, with the tiers after this month's changes) and multiplies them by a random factor between 0.98 and 1.02. The forecast is split over surfaces: `FOR_YOU` 70%, `EXPLORE` 15%, `SEARCH` 10%, `PROFILE` 5%. The Plan LP uses the sum as T. The forecast does not include the effect of a plan, so T measures organic capacity.

## 9. Determinism

Every random draw comes from `numpy.random.default_rng([SEED, month, crc32(stream)])`, with `SEED = 20260101` and one named stream per purpose (`joiners`, `tiers`, `videos`, `views`, `audits`, `engagement`, `plays`, and so on). Traits that must not change from one month to the next (whether a creator is fraudulent, whether a creator is in the event sample, whether a creator-day is a spike) come from a stable hash of the creator or creator-day (splitmix64) instead of a stream. The state of the world (creators, contracts, recent videos) is read back from the source databases at the start of every month, so no hidden state survives between calls. Seeding twice and simulating the same month gives identical sources (test `test_deterministic`); the bootstrap therefore always produces the same history.

## 10. Calibration of the demonstration data

The bootstrap (2,000 creators, January to May 2026 replayed, default policy) produces the following monthly volumes in the warehouse:

| Month | Views (M) | Qualified views (M) | Impressions (M) | Watch time (M hours) | NEW share of impressions | Creators in the snapshot |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| January 2026 | 555.3 | 443.9 | 1,245.2 | 7.78 | 10.2% | 2,081 |
| February 2026 | 688.6 | 550.7 | 1,621.0 | 9.58 | 17.2% | 2,181 |
| March 2026 | 639.2 | 511.2 | 1,461.5 | 8.95 | 9.4% | 2,290 |
| April 2026 | 694.2 | 555.0 | 1,551.3 | 9.78 | 9.3% | 2,410 |
| May 2026 | 732.6 | 585.9 | 1,591.9 | 10.34 | 10.3% | 2,530 |

These volumes are of the order of slide 3 (about 600 million plays and 1.5 billion feed impressions per month). Further calibration facts:

- About 2% of gross qualified views are held for pending audits at each payout, and about 2.6% are removed as invalid traffic.
- The number of creators grows by about 5% per month through joiners. Between 383 and 449 creators are NEW at each month start.
- Tier 1 traffic grows by about 10% per month (Tier 1 impressions rise from 490 M in January to 707 M in May). Tier 1 creators graduating from NEW, promotions, and approved plans that place Tier 1 at the upper band edge all contribute; the simulator does not hold the tier mix stationary ([limitations.md](limitations.md)).
- For June 2026, the open month, the baseline gives a NEW share of 10.3% in May, T = 1,664.3 M impressions and s_new_max = 31.4% at ψ = 0.8.

One simulated month takes about 9 seconds and one ETL batch 3 to 4 seconds; the whole bootstrap takes about 75 seconds.
