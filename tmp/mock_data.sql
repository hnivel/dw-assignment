-- Mock core data: 200 creators, August and September 2026.
-- CR000001 reproduces the worked example of the payout model:
--   Sep 1 ENT G = 10,000 FLAGGED 50%, Sep 2 ENT G = 2,000,000 CLEAN 1%  -> net 1,985,000
--   Aug 31 EDU G = 1,000 held in August, audited CLEAN 10% later        -> released 900
--   Aug 30 EDU G = 2,000 paid at 14,520 VND per 1,000, audit revised to 20% -> adjustment -5,808

INSERT INTO dim_category VALUES
    ('EDU',     'Giáo dục',  'Education',     1, 0, 1, '', 1),
    ('TECH',    'Công nghệ', 'Technology',    0, 0, 2, '', 1),
    ('MUSIC',   'Âm nhạc',   'Music',         0, 0, 3, '', 1),
    ('ENT',     'Giải trí',  'Entertainment', 0, 0, 4, '', 1),
    ('GENERAL', 'Tổng hợp',  'General',       0, 1, 5, '', 1);

INSERT INTO dim_segment VALUES
    ('NEW', 'New creators', 'Joined less than the tenure threshold before month start', 1, 1),
    ('T1',  'Tier 1',       'Tier T1 at month start', 2, 1),
    ('T2',  'Tier 2',       'Tier T2 at month start', 3, 1),
    ('T3',  'Tier 3',       'Tier T3 at month start', 4, 1);

INSERT INTO dim_audit_status VALUES
    ('CLEAN', 1, '', 1), ('FLAGGED', 1, '', 1), ('SUSPENDED', 0, '', 1), ('PENDING', 0, '', 1);

INSERT INTO dim_date
SELECT d, toYYYYMMDD(d), toDayOfMonth(d), toDayOfWeek(d),
       ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'][toDayOfWeek(d)],
       toISOWeek(d), toYYYYMM(d), toStartOfMonth(d), toQuarter(d), toYear(d),
       toDayOfWeek(d) >= 6, d = toDate('2026-09-02'), if(d = toDate('2026-09-02'), 'Quốc khánh', ''), 0, 1.0
FROM (SELECT toDate('2026-07-01') + number AS d FROM numbers(92));

INSERT INTO dim_month VALUES
    (202608, '2026-08-01', '2026-08-31', 31, 3, 2026, 0, '2026-09-02', '2026-09-04 00:00:00', 1),
    (202609, '2026-09-01', '2026-09-30', 30, 3, 2026, 0, '2026-10-02', '2026-10-04 00:00:00', 1);

INSERT INTO map_category (source_system, raw_category_code, category_code, valid_from, note, _batch_id, _ingested_at, _version) VALUES
    ('VIDEO_ANALYTICS', '101',       'EDU', '2020-01-01', '', 'mock', now64(3), 1),
    ('VIDEO_ANALYTICS', '101_v2',    'EDU', '2020-01-01', '', 'mock', now64(3), 1),
    ('CRM',             'Education', 'EDU', '2020-01-01', '', 'mock', now64(3), 1);

-- Creators: n % 10 = 0 and n = 1 are T1, n % 3 = 0 are T2, others T3; n > 170 joined in August (NEW).
INSERT INTO dim_creator
    (creator_id, valid_from, valid_to, is_current, crm_internal_id, handle, country_code, province_code,
     joined_at, joined_date, tier, tier_since, contract_id, contract_type, contract_status,
     contract_start_date, contract_end_date, primary_category_code, partner_manager, payout_method,
     payout_provider, is_deleted, source_changed_at, _batch_id, _ingested_at, _version)
SELECT concat('CR', leftPad(toString(n), 6, '0')), jd, toDate('2100-01-01'), 1, n,
       concat('@creator', toString(n)), 'VN', ['79', '01', '48'][n % 3 + 1],
       toDateTime64(jd, 3, 'UTC'), jd, tier, NULL, toString(5000 + n), 'NON_EXCLUSIVE',
       if(n = 199, 'PAUSED', 'ACTIVE'), jd, NULL, ['EDU', 'TECH', 'MUSIC', 'ENT', 'GENERAL'][n % 5 + 1],
       'pm01', 'BANK', '', 0, now64(3), 'mock', now64(3), 1
FROM
(
    SELECT number + 1 AS n,
           if(n > 170, toDate('2026-08-01') + (n % 20), toDate('2025-01-01'))   AS jd,
           multiIf(n % 10 = 0 OR n = 1, 'T1', n % 3 = 0, 'T2', 'T3')             AS tier
    FROM numbers(200)
);

-- SCD2: CR000002 is T3 until 2026-09-15, then T1.
INSERT INTO dim_creator
    (creator_id, valid_from, valid_to, is_current, crm_internal_id, handle, country_code, province_code,
     joined_at, joined_date, tier, tier_since, contract_id, contract_type, contract_status,
     contract_start_date, contract_end_date, primary_category_code, partner_manager, payout_method,
     payout_provider, is_deleted, source_changed_at, _batch_id, _ingested_at, _version)
VALUES
    ('CR000002', '2025-01-01', '2026-09-15', 0, 2, '@creator2', 'VN', '48', '2025-01-01 00:00:00', '2025-01-01',
     'T3', NULL, '5002', 'NON_EXCLUSIVE', 'ACTIVE', '2025-01-01', NULL, 'MUSIC', 'pm01', 'BANK', '', 0, now64(3), 'mock', now64(3), 2),
    ('CR000002', '2026-09-15', '2100-01-01', 1, 2, '@creator2', 'VN', '48', '2025-01-01 00:00:00', '2025-01-01',
     'T1', '2026-09-15', '5002', 'NON_EXCLUSIVE', 'ACTIVE', '2025-01-01', NULL, 'MUSIC', 'pm01', 'BANK', '', 0, now64(3), 'mock', now64(3), 2);

INSERT INTO dim_creator_pii
SELECT concat('CR', leftPad(toString(number + 1), 6, '0')), concat('Creator ', toString(number + 1)),
       ['MALE', 'FEMALE', 'UNKNOWN'][number % 3 + 1], NULL, 'mock', now64(3), 1
FROM numbers(200);

INSERT INTO map_creator_identity VALUES
    ('VIDEO_ANALYTICS', '1',         'CR000001', 1, now64(3), now64(3), 1),
    ('TRUST_SAFETY',    'cr_000001', 'CR000001', 1, now64(3), now64(3), 1),
    ('FINANCE',         'CR000001',  'CR000001', 1, now64(3), now64(3), 1);

-- Videos: T1 creators have 10 (9 published in September), others 3. Video v000000070 is unmapped.
INSERT INTO dim_video
SELECT concat('v', leftPad(toString(n * 10 + k), 9, '0')), concat('CR', leftPad(toString(n), 6, '0')),
       'mock video', if(n = 7 AND k = 0, 'zz_unknown', '101'),
       if(n = 7 AND k = 0, 'GENERAL', ['EDU', 'TECH', 'MUSIC', 'ENT', 'GENERAL'][(n + k) % 5 + 1]),
       n = 7 AND k = 0, 30000 + (n * 37 + k * 11) % 60000, 'vi',
       toDateTime64(pub, 3, 'UTC'), pub, 'PUBLIC', 1, NULL, now64(3), 'mock', now64(3), 1
FROM
(
    SELECT intDiv(number, 10) + 1 AS n, number % 10 AS k,
           n % 10 = 0 OR n = 1 AS is_t1,
           if(is_t1 AND k >= 1, toDate('2026-09-01') + k * 2, toDate('2026-08-01') + (n * 7 + k * 11) % 50) AS pub
    FROM numbers(2000)
    WHERE k < if(is_t1, 10, 3)
);

-- Daily video stats from publication to Sep 30 (CR000001 is added by hand below).
INSERT INTO fact_video_daily
SELECT d, video_id, creator_id, category_code,
       raw, intDiv(raw * 8, 10), toDecimal64(raw * (0.3 + (h % 50) / 100), 4),
       raw * 20000, intDiv(raw * 8, 10) * 25000, intDiv(raw, 2), raw * 3, intDiv(raw * 3, 10),
       intDiv(raw, 20), intDiv(raw, 100), intDiv(raw, 50), intDiv(raw, 80), intDiv(raw, 200),
       now64(3), 'mock', now64(3), 1
FROM
(
    SELECT days.d AS d, v.video_id AS video_id, v.creator_id AS creator_id, v.category_code AS category_code,
           cityHash64(v.video_id, days.d) AS h, 500 + h % 5000 AS raw
    FROM dim_video AS v
    CROSS JOIN (SELECT toDate('2026-08-01') + number AS d FROM numbers(61)) AS days
    WHERE days.d >= v.published_date AND v.creator_id != 'CR000001'
);

INSERT INTO fact_creator_category_daily
SELECT date, creator_id, category_code, uniqExact(video_id), sum(raw_views), sum(qualified_views),
       sum(completion_weighted_sum), sum(watch_ms), sum(qualified_watch_ms), sum(impressions), sum(clicks),
       sum(likes), sum(comments), sum(shares), sum(saves), sum(new_followers), 'mock', now64(3), 1
FROM fact_video_daily FINAL
GROUP BY date, creator_id, category_code;

INSERT INTO fact_creator_category_daily VALUES
    ('2026-09-01', 'CR000001', 'ENT', 1,   12000,   10000,    7200, 0, 0,    30000,  3000, 0, 0, 0, 0, 0, 'mock', now64(3), 1),
    ('2026-09-02', 'CR000001', 'ENT', 1, 2400000, 2000000, 1440000, 0, 0,  6000000, 600000, 0, 0, 0, 0, 0, 'mock', now64(3), 1),
    ('2026-08-30', 'CR000001', 'EDU', 1,    2500,    2000,    1500, 0, 0,     6000,   600, 0, 0, 0, 0, 0, 'mock', now64(3), 1),
    ('2026-08-31', 'CR000001', 'EDU', 1,    1200,    1000,     700, 0, 0,     3000,   300, 0, 0, 0, 0, 0, 'mock', now64(3), 1);

-- Audits: n % 10 = 3 have Sep 25-30 still pending; n % 17 = 0 FLAGGED; CR000150 SUSPENDED on Sep 10;
-- n % 23 = 0 get a second revision for Sep 5.
INSERT INTO fact_fraud_audit_version
SELECT date, creator_id, toDateTime64(date + 2, 3, 'UTC'), 1, concat('TS-', creator_id, '-', toString(date)),
       status, multiIf(status = 'CLEAN', 'OK', status = 'FLAGGED', 'SUSPICIOUS', 'BANNED'),
       toDecimal32(ratio, 6), 0, if(status = 'CLEAN', '', 'bot_farm'), 'ts.mock', 'mock', now64(3)
FROM
(
    SELECT DISTINCT date, creator_id, toUInt32(substring(creator_id, 3)) AS n,
           multiIf(creator_id = 'CR000150' AND date = toDate('2026-09-10'), 'SUSPENDED',
                   n % 17 = 0, 'FLAGGED', 'CLEAN')                                AS status,
           if(status = 'FLAGGED', 0.3, (cityHash64(creator_id, date) % 5) / 100)  AS ratio
    FROM fact_creator_category_daily FINAL
    WHERE creator_id != 'CR000001'
      AND NOT (n % 10 = 3 AND date >= toDate('2026-09-25'))
);

INSERT INTO fact_fraud_audit_version
SELECT date, creator_id, toDateTime64(date + 6, 3, 'UTC'), 2, concat('TS-', creator_id, '-', toString(date)),
       'FLAGGED', 'SUSPICIOUS', 0.5, 0, 'view_loop', 'ts.mock', 'mock', now64(3)
FROM (SELECT DISTINCT date, creator_id FROM fact_creator_category_daily FINAL
      WHERE date = toDate('2026-09-05') AND toUInt32(substring(creator_id, 3)) % 23 = 0);

INSERT INTO fact_fraud_audit_version VALUES
    ('2026-08-30', 'CR000001', '2026-08-31 03:00:00', 1, 'c1', 'CLEAN',   'OK',         0,    0,     '',         'x', 'mock', now64(3)),
    ('2026-08-30', 'CR000001', '2026-09-20 03:00:00', 2, 'c1', 'FLAGGED', 'SUSPICIOUS', 0.2,  400,   'bot_farm', 'x', 'mock', now64(3)),
    ('2026-08-31', 'CR000001', '2026-09-05 03:00:00', 1, 'c2', 'CLEAN',   'OK',         0.1,  100,   '',         'x', 'mock', now64(3)),
    ('2026-09-01', 'CR000001', '2026-09-02 03:00:00', 1, 'c3', 'FLAGGED', 'SUSPICIOUS', 0.5,  5000,  'bot_farm', 'x', 'mock', now64(3)),
    ('2026-09-02', 'CR000001', '2026-09-03 03:00:00', 1, 'c4', 'CLEAN',   'OK',         0.01, 20000, '',         'x', 'mock', now64(3));

-- Two revisions of the same creator-day recorded at the same time: revision 2 (FLAGGED) must win.
INSERT INTO fact_fraud_audit_version VALUES
    ('2026-09-03', 'CR000004', '2026-09-05 00:00:00', 2, 'c5', 'FLAGGED', 'SUSPICIOUS', 0.4, 0, 'bot_farm', 'x', 'mock', now64(3));

-- Events for September: 20 impressions and 10 plays per creator-day, on the creator's first video.
INSERT INTO fact_impression_event
SELECT date, toDateTime64(date, 3, 'UTC') + toIntervalSecond(i * 3600), concat(creator_id, '-', toString(date), '-', toString(i)),
       concat('r-', toString(i)), concat('v', leftPad(toString(toUInt32(substring(creator_id, 3)) * 10), 9, '0')),
       creator_id, category_code, lower(hex(cityHash64(creator_id, i))),
       ['FOR_YOU', 'SEARCH', 'EXPLORE', 'PROFILE'][i % 4 + 1], i % 10, i % 7 = 0, 1000 + i * 150,
       'ranker', if(i % 2 = 0, '2026.09.1', '2026.08.3'), if(i % 2 = 0, 'B', 'A'), 'mock', now64(3)
FROM (SELECT date, creator_id, any(category_code) AS category_code
      FROM fact_creator_category_daily FINAL WHERE date >= toDate('2026-09-01')
      GROUP BY date, creator_id) AS cd
ARRAY JOIN range(20) AS i;

INSERT INTO fact_play_event
SELECT date, toDateTime64(date, 3, 'UTC') + toIntervalSecond(i * 3000), concat(creator_id, '-', toString(date), '-p', toString(i)),
       concat('v', leftPad(toString(toUInt32(substring(creator_id, 3)) * 10), 9, '0')), creator_id, 'ENT',
       lower(hex(cityHash64(creator_id, i))), 'FOR_YOU', ['android', 'ios', 'web'][i % 3 + 1],
       ['1.9.4', '1.10.2'][i % 2 + 1], [10904, 11002][i % 2 + 1], 'VN',
       1000 + i * 900, 30000, (1000 + i * 900) / 30000, 1000 + i * 900 >= 5000, i % 3 = 0, 'mock', now64(3)
FROM (SELECT DISTINCT date, creator_id FROM fact_creator_category_daily FINAL WHERE date >= toDate('2026-09-01'))
ARRAY JOIN range(10) AS i;

-- One impression of a video not yet in dim_video: kept in staging, not in core.
INSERT INTO stg_rejected (source_table, rule_id, reason, raw_row, _batch_id) VALUES
    ('raw_cd_impression', 'NO_CREATOR', 'videoId V999999999 not in dim_video', '{"videoId":"V999999999"}', 'mock');

-- Finance: August payout = August qualified views x 10 VND (CR000001 = 18,000,000).
INSERT INTO fact_finance_payout_month
SELECT 202608, creator_id, gross, 0, 0, round(gross * 0.1), gross - round(gross * 0.1),
       toDate('2026-09-10'), 'PAID', '', 'RUN-202608-001', 'mock', now64(3), 1
FROM
(
    SELECT creator_id, if(creator_id = 'CR000001', toDecimal64(18000000, 0), toDecimal64(sum(qualified_views) * 10, 0)) AS gross
    FROM fact_creator_category_daily FINAL
    WHERE date BETWEEN toDate('2026-08-01') AND toDate('2026-08-31')
    GROUP BY creator_id
);

INSERT INTO fact_fund_budget_month VALUES (202609, 5000000000, 0.04, 'finance.controller', '2026-08-25', 'mock', now64(3), 1);

-- August: an approved payout run with RPM 10,000 everywhere and its ledger.
INSERT INTO dss_payout_policy VALUES
    ('POL-2026-08', 1, 202608, 'August', 5000000000, 0.04, 4800000000, 0.9, 8, 1.2, 5000, 0.2, 0.3, 0.7, 0.01, 0.97, 'ops', now64(3), ''),
    ('POL-2026-09', 1, 202609, 'September', 5000000000, 0.04, 4800000000, 0.9, 8, 1.2, 5000, 0.2, 0.3, 0.7, 0.01, 0.97, 'ops', now64(3), '');

INSERT INTO dss_payout_run VALUES
    ('RUN-202608-001', 'SNAP-202608-01', 202608, 'POL-2026-08', 1, 'DSS_LP', 'stub', 'OPTIMAL', 0, 0, [], 5, 'analyst', now64(3));

INSERT INTO dss_run_category_rpm
SELECT 'RUN-202608-001', category_code, 10000, 10000, 0, 0, 0 FROM dim_category;

INSERT INTO dss_run_creator_payout
SELECT 'RUN-202608-001', 202608, f.creator_id, 'T3', 'ENT', 1, 0, NULL, f.gross_payout_vnd, 0,
       f.gross_payout_vnd, 0, 0, f.gross_payout_vnd, 0, NULL, NULL, ''
FROM fact_finance_payout_month AS f FINAL
WHERE f.month_key = 202608;

INSERT INTO dss_decision_status_event VALUES
    ('PAYOUT_RUN', 'RUN-202608-001', 202608, 'DRAFT',    'analyst', '2026-09-01 08:00:00', ''),
    ('PAYOUT_RUN', 'RUN-202608-001', 202608, 'APPROVED', 'finance', '2026-09-02 02:00:00', '');

INSERT INTO dss_settlement_ledger VALUES
    ('RUN-202608-001', 'CR000001', 'EDU', '2026-08-30', 'PAID', 2000, 2000, 14520, 29040, '2026-09-02 02:00:00'),
    ('RUN-202608-001', 'CR000001', 'EDU', '2026-08-31', 'HELD', 0,    1000, NULL,  0,     '2026-09-02 02:00:00');

-- September: an approved exposure plan (s_new = 15%).
INSERT INTO dss_exposure_plan VALUES
    ('EXP-202609-01', 202609, 202608, 0.15, 90, 0.8, 1.2, 0, 0.28, 4800000000, 'stub', 'OPTIMAL', 0, 3, 'analyst', now64(3), '');

INSERT INTO dss_exposure_plan_segment VALUES
    ('EXP-202609-01', 'NEW', 0, 0, 0, 3000,  1.5, 0, 0, 0, 1000000000, 0, 0.5),
    ('EXP-202609-01', 'T1',  0, 0, 0, 10000, 1.0, 0, 0, 0, 2500000000, 0, 0),
    ('EXP-202609-01', 'T2',  0, 0, 0, 20000, 0.9, 1, 0, 0, 900000000,  0, -0.1),
    ('EXP-202609-01', 'T3',  0, 0, 0, 40000, 0.9, 1, 0, 0, 400000000,  0, -0.1);

INSERT INTO dss_decision_status_event VALUES
    ('EXPOSURE_PLAN', 'EXP-202609-01', 202609, 'APPROVED', 'head.ecosystem', '2026-08-28 03:00:00', '');
