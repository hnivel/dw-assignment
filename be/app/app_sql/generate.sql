-- Mock warehouse data (spec v2 section 9). Parameters: creators (UInt32), start (Date, first day of a month),
-- months (UInt8). Deterministic: every random choice is a hash of the row's keys.
-- Creators: ~7% T1, ~25% T2, rest T3; ~22% joined during the period (start as T3); ~3% inflate views
-- (fraud, flagged by audits); ~8% of T2 are promoted to T1 after 75 days (SCD2).
-- Tet 2026 (Feb 10-25): ENT x1.8, MUSIC x1.5, GENERAL x1.3. ~10% of creator-days are audited 4-13 days late.
-- Impressions needed per view: T1 ~1.6, T2 ~2.2, T3 ~2.8, new creators ~4.0 (they convert traffic worst).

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

INSERT INTO dim_surface VALUES
    ('FOR_YOU', 'For You feed', 1, 1), ('SEARCH', 'Search', 0, 1), ('PROFILE', 'Profile', 0, 1), ('EXPLORE', 'Explore', 1, 1);

INSERT INTO map_category (source_system, raw_category_code, category_code, valid_from, note, _batch_id, _ingested_at, _version) VALUES
    ('VIDEO_ANALYTICS', '101',     'EDU',     '2020-01-01', '', 'gen', now64(3), 1),
    ('VIDEO_ANALYTICS', '101_v2',  'EDU',     '2020-01-01', '', 'gen', now64(3), 1),
    ('VIDEO_ANALYTICS', 'tech',    'TECH',    '2020-01-01', '', 'gen', now64(3), 1),
    ('VIDEO_ANALYTICS', 'music',   'MUSIC',   '2020-01-01', '', 'gen', now64(3), 1),
    ('VIDEO_ANALYTICS', 'ent',     'ENT',     '2020-01-01', '', 'gen', now64(3), 1),
    ('VIDEO_ANALYTICS', 'general', 'GENERAL', '2020-01-01', '', 'gen', now64(3), 1);

INSERT INTO dim_date
SELECT d, toYYYYMMDD(d), toDayOfMonth(d), toDayOfWeek(d),
       ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'][toDayOfWeek(d)],
       toISOWeek(d), toYYYYMM(d), toStartOfMonth(d), toQuarter(d), toYear(d),
       toDayOfWeek(d) >= 6,
       d BETWEEN toDate('2026-02-14') AND toDate('2026-02-22') OR d IN (toDate('2026-04-30'), toDate('2026-05-01'), toDate('2026-09-02')),
       multiIf(d BETWEEN toDate('2026-02-14') AND toDate('2026-02-22'), 'Tết Nguyên Đán',
               d = toDate('2026-04-30'), 'Ngày Thống nhất', d = toDate('2026-05-01'), 'Quốc tế Lao động',
               d = toDate('2026-09-02'), 'Quốc khánh', ''),
       d BETWEEN toDate('2026-02-10') AND toDate('2026-02-25'),
       if(d BETWEEN toDate('2026-02-10') AND toDate('2026-02-25'), 1.5, 1.0)
FROM (SELECT addDays({start:Date}, -120) + number AS d FROM numbers(dateDiff('day', addDays({start:Date}, -120), addMonths({start:Date}, {months:UInt8} + 2))));

INSERT INTO dim_month
SELECT toYYYYMM(m), m, addMonths(m, 1) - 1, toDayOfMonth(addMonths(m, 1) - 1), toQuarter(m), toYear(m),
       toYYYYMM(m) = 202602, addMonths(m, 1) + 1, toDateTime64(addMonths(m, 1) + 3, 3, 'UTC'), 1
FROM (SELECT addMonths({start:Date}, number) AS m FROM numbers({months:UInt8}));

INSERT INTO fact_fund_budget_month
SELECT toYYYYMM(addMonths({start:Date}, number)), 5000000000, 0.04, 'finance.controller',
       addMonths({start:Date}, number) - 5, 'gen', now64(3), 1
FROM numbers({months:UInt8});

INSERT INTO dim_creator
    (creator_id, valid_from, valid_to, is_current, crm_internal_id, handle, country_code, province_code,
     joined_at, joined_date, tier, tier_since, contract_id, contract_type, contract_status,
     contract_start_date, contract_end_date, primary_category_code, partner_manager, payout_method,
     payout_provider, is_deleted, source_changed_at, _batch_id, _ingested_at, _version)
SELECT concat('CR', leftPad(toString(n), 6, '0')), joined, toDate('2100-01-01'), 1, n,
       concat('@creator', toString(n)), 'VN', ['79', '01', '48', '92', '31'][n % 5 + 1],
       toDateTime64(joined, 3, 'UTC'), joined, tier, NULL, toString(5000 + n), 'NON_EXCLUSIVE',
       if(cityHash64('paused', n) % 100 = 0, 'PAUSED', 'ACTIVE'), joined, NULL, primary_category,
       concat('pm', toString(n % 12)), if(n % 4 = 0, 'EWALLET', 'BANK'),
       if(n % 4 = 0, ['MOMO', 'ZALOPAY'][n % 2 + 1], ''), 0, now64(3), 'gen', now64(3), 1
FROM
(
    SELECT number + 1 AS n,
           cityHash64('new', n) % 100 < 22 AS is_new,
           if(is_new,
              addDays({start:Date}, toInt32(cityHash64('joined', n) % (60 + 30 * {months:UInt8})) - 60),
              addDays(toDate('2023-01-01'), toInt32(cityHash64('joined', n) % 700)))                    AS joined,
           if(is_new, 'T3', multiIf(cityHash64('tier', n) % 100 < 7, 'T1', cityHash64('tier', n) % 100 < 32, 'T2', 'T3')) AS tier,
           multiIf(cityHash64('cat', n) % 100 < 12, 'EDU', cityHash64('cat', n) % 100 < 26, 'TECH',
                   cityHash64('cat', n) % 100 < 48, 'MUSIC', cityHash64('cat', n) % 100 < 80, 'ENT', 'GENERAL') AS primary_category
    FROM numbers({creators:UInt32})
);

-- Promotions: the open version is closed on promo day and a T1 version starts (same key, higher _version replaces).
INSERT INTO dim_creator
SELECT creator_id, valid_from, addDays({start:Date}, 75), 0, crm_internal_id, handle, country_code, province_code,
       joined_at, joined_date, tier, tier_since, contract_id, contract_type, contract_status, contract_start_date,
       contract_end_date, primary_category_code, partner_manager, payout_method, payout_provider, is_deleted,
       now64(3), 'gen', now64(3), 2
FROM dim_creator
WHERE tier = 'T2' AND cityHash64('promo', crm_internal_id) % 100 < 8 AND joined_date < addDays({start:Date}, 75)
UNION ALL
SELECT creator_id, addDays({start:Date}, 75), toDate('2100-01-01'), 1, crm_internal_id, handle, country_code,
       province_code, joined_at, joined_date, 'T1', addDays({start:Date}, 75), contract_id, contract_type,
       contract_status, contract_start_date, contract_end_date, primary_category_code, partner_manager,
       payout_method, payout_provider, is_deleted, now64(3), 'gen', now64(3), 2
FROM dim_creator
WHERE tier = 'T2' AND cityHash64('promo', crm_internal_id) % 100 < 8 AND joined_date < addDays({start:Date}, 75);

INSERT INTO dim_creator_pii
SELECT creator_id, concat('Creator ', toString(crm_internal_id)), ['MALE', 'FEMALE', 'UNKNOWN'][crm_internal_id % 3 + 1],
       if(crm_internal_id % 7 = 0, NULL, toUInt16(1985 + crm_internal_id % 20)), 'gen', now64(3), 1
FROM dim_creator FINAL WHERE is_current;

INSERT INTO map_creator_identity
SELECT source_system, source_key, creator_id, 1, now64(3), now64(3), 1
FROM dim_creator FINAL
ARRAY JOIN ['VIDEO_ANALYTICS', 'TRUST_SAFETY', 'CRM', 'FINANCE'] AS source_system,
           [toString(crm_internal_id), lower(concat('cr_', substring(creator_id, 3))), toString(crm_internal_id), creator_id] AS source_key
WHERE is_current;

-- Videos: per creator and month, T1 ~12, T2 ~7, T3 ~4 (+0..2); 80% in the creator's main category; 0.5% unmapped.
INSERT INTO dim_video
SELECT concat('v', leftPad(toString(n * 1000 + m * 20 + k), 9, '0')), creator_id, concat('Video ', toString(k + 1)),
       raw_code, category, raw_code = 'zz_unknown', 15000 + cityHash64('dur', n, m, k) % 165000, 'vi',
       toDateTime64(published, 3, 'UTC') + toIntervalSecond(cityHash64('sec', n, m, k) % 86400),
       published, 'PUBLIC', 1, NULL, now64(3), 'gen', now64(3), 1
FROM
(
    SELECT c.creator_id AS creator_id, c.crm_internal_id AS n, c.joined_date AS joined, v.m AS m, v.k AS k,
           addMonths({start:Date}, v.m) + toInt32(cityHash64('day', n, v.m, v.k) % 28)                    AS published,
           multiIf(cityHash64('unmapped', n, v.m, v.k) % 1000 < 5, 'GENERAL',
                   cityHash64('other', n, v.m, v.k) % 100 < 80, c.primary_category_code,
                   ['EDU', 'TECH', 'MUSIC', 'ENT', 'GENERAL'][cityHash64('pick', n, v.m, v.k) % 5 + 1])       AS category,
           multiIf(cityHash64('unmapped', n, v.m, v.k) % 1000 < 5, 'zz_unknown', category = 'EDU', '101', lower(category)) AS raw_code,
           multiIf(c.tier = 'T1', 12, c.tier = 'T2', 7, 4) + cityHash64('count', n, v.m) % 3                AS videos_this_month
    FROM dim_creator AS c FINAL
    CROSS JOIN (SELECT intDiv(number, 20) AS m, number % 20 AS k FROM numbers(20 * {months:UInt8})) AS v
    WHERE c.is_current
)
WHERE k < videos_this_month AND published >= joined
  AND published < addMonths({start:Date}, {months:UInt8});

-- Daily stats: each video is watched for 21 days after publication, decaying.
INSERT INTO fact_video_daily
SELECT d, video_id, creator_id, category_code,
       raw, qualified, toDecimal64(raw * completion, 4),
       toUInt64(raw * duration_ms * completion), toUInt64(qualified * duration_ms * completion),
       toUInt64(raw * 0.8), toUInt64(raw * impressions_per_view), toUInt64(raw * impressions_per_view * 0.1),
       toUInt64(raw * 0.05), toUInt64(raw * 0.01), toUInt64(raw * 0.02), toUInt64(raw * 0.012), toUInt64(raw * 0.003),
       now64(3), 'gen', now64(3), 1
FROM
(
    SELECT addDays(v.published_date, a) AS d, v.video_id AS video_id, v.creator_id AS creator_id,
           v.category_code AS category_code, v.duration_ms AS duration_ms,
           cityHash64('views', v.video_id, a) AS h,
           cityHash64('fraud', c.crm_internal_id) % 100 < 3 AND cityHash64('spike', v.creator_id, d) % 4 = 0 AS spike,
           dateDiff('day', c.joined_date, d) < 90 AS is_new_creator,
           multiIf(c.tier = 'T1', 30000, c.tier = 'T2', 8000, is_new_creator, 4000, 2000) AS base,
           multiIf(c.tier = 'T1', 1.6, c.tier = 'T2', 2.2, is_new_creator, 4.0, 2.8) + (h % 5) / 10 AS impressions_per_view,
           if(d BETWEEN toDate('2026-02-10') AND toDate('2026-02-25'),
              multiIf(v.category_code = 'ENT', 1.8, v.category_code = 'MUSIC', 1.5, v.category_code = 'GENERAL', 1.3, 1.0), 1.0) AS tet,
           toUInt64(base / (1 + a / 3) * tet * (0.6 + (h % 80) / 100) * if(spike, 3, 1))                AS raw,
           toUInt64(raw * (0.7 + (h % 20) / 100))                                                       AS qualified,
           least(0.95, 0.35 + if(v.category_code = 'EDU', 0.15, 0) + (h % 30) / 100)                   AS completion
    FROM dim_video AS v FINAL
    ARRAY JOIN range(21) AS a
    INNER JOIN (SELECT creator_id, crm_internal_id, tier, joined_date FROM dim_creator FINAL WHERE is_current) AS c
        ON c.creator_id = v.creator_id
    WHERE addDays(v.published_date, a) < addMonths({start:Date}, {months:UInt8})
);

INSERT INTO fact_creator_category_daily
SELECT date, creator_id, category_code, uniqExact(video_id), sum(raw_views), sum(qualified_views),
       sum(completion_weighted_sum), sum(watch_ms), sum(qualified_watch_ms), sum(impressions), sum(clicks),
       sum(likes), sum(comments), sum(shares), sum(saves), sum(new_followers), 'gen', now64(3), 1
FROM fact_video_daily FINAL
GROUP BY date, creator_id, category_code;

-- Audits: one per creator-day with views; spikes FLAGGED; one SUSPENDED day for every 997th creator in month 3.
INSERT INTO fact_fraud_audit_version
SELECT date, creator_id, toDateTime64(date, 3, 'UTC') + toIntervalHour(delay_hours), 1,
       concat('TS-', creator_id, '-', toString(date)), status,
       multiIf(status = 'CLEAN', 'OK', status = 'FLAGGED', 'SUSPICIOUS', 'BANNED'),
       toDecimal32(ivt, 6), toUInt64(0), if(status = 'CLEAN', '', 'bot_farm'), 'ts.gen', 'gen', now64(3)
FROM
(
    SELECT DISTINCT date, creator_id, toUInt32(substring(creator_id, 3)) AS n,
           cityHash64('audit', creator_id, date) AS h,
           if(h % 100 < 10, 96 + h % 216, 24 + h % 24)                                                   AS delay_hours,
           cityHash64('fraud', n) % 100 < 3 AND cityHash64('spike', creator_id, date) % 4 = 0           AS spike,
           n % 997 = 0 AND toDayOfMonth(date) = 15 AND toYYYYMM(date) = toYYYYMM(addMonths({start:Date}, 2)) AS suspended,
           multiIf(suspended, 'SUSPENDED', spike, 'FLAGGED', 'CLEAN')                                   AS status,
           multiIf(suspended, 0.9, spike, 0.3 + (h % 30) / 100, (h % 4) / 100)                           AS ivt
    FROM fact_creator_category_daily FINAL
);

-- ~1% of audits are revised 15 days later: invalid share raised by 0.2.
INSERT INTO fact_fraud_audit_version
SELECT traffic_date, creator_id, recorded_at + toIntervalDay(15), 2, case_id, 'FLAGGED', 'SUSPICIOUS',
       least(toFloat64(invalid_traffic_ratio) + 0.2, 0.9), 0, 'view_loop', 'ts.gen', 'gen', now64(3)
FROM fact_fraud_audit_version
WHERE revision = 1 AND account_status != 'SUSPENDED' AND cityHash64('revise', creator_id, traffic_date) % 100 = 0;

-- Sampled event logs for the last two months (feed the analyses X1, X4, X6).
INSERT INTO fact_impression_event
SELECT date, toDateTime64(date, 3, 'UTC') + toIntervalSecond(cityHash64('t', creator_id, date, i) % 86400),
       concat(creator_id, '-', toString(date), '-i', toString(i)), concat('rq-', toString(cityHash64(creator_id, date, i) % 1000000)),
       concat('v', leftPad(toString(toUInt32(substring(creator_id, 3)) * 1000), 9, '0')), creator_id, category_code,
       lower(hex(cityHash64('viewer', creator_id, i))), ['FOR_YOU', 'SEARCH', 'EXPLORE', 'PROFILE'][i % 4 + 1],
       i % 10, cityHash64('click', creator_id, date, i) % 10 = 0, 500 + cityHash64('dwell', creator_id, date, i) % 9000,
       'ranker', if(i % 2 = 0, '2026.05.1', '2026.04.3'), if(i % 2 = 0, 'B', 'A'), 'gen', now64(3)
FROM
(
    SELECT date, creator_id, any(category_code) AS category_code, least(intDiv(sum(impressions), 5000), 30) AS k
    FROM fact_creator_category_daily FINAL
    WHERE date >= addMonths({start:Date}, {months:UInt8} - 2)
    GROUP BY date, creator_id
)
ARRAY JOIN range(k) AS i;

INSERT INTO fact_play_event
SELECT date, toDateTime64(date, 3, 'UTC') + toIntervalSecond(cityHash64('pt', creator_id, date, i) % 86400),
       concat(creator_id, '-', toString(date), '-p', toString(i)),
       concat('v', leftPad(toString(toUInt32(substring(creator_id, 3)) * 1000), 9, '0')), creator_id, category_code,
       lower(hex(cityHash64('viewer', creator_id, i))), ['FOR_YOU', 'SEARCH', 'EXPLORE', 'PROFILE'][i % 4 + 1],
       ['android', 'ios', 'web'][i % 3 + 1], ['1.9.4', '1.10.2'][i % 2 + 1], [10904, 11002][i % 2 + 1], 'VN',
       watch, 60000, watch / 60000, watch >= 5000, i % 3 = 0, 'gen', now64(3)
FROM
(
    SELECT date, creator_id, any(category_code) AS category_code, least(intDiv(sum(raw_views), 5000), 15) AS k
    FROM fact_creator_category_daily FINAL
    WHERE date >= addMonths({start:Date}, {months:UInt8} - 2)
    GROUP BY date, creator_id
)
ARRAY JOIN range(k) AS i
ARRAY JOIN [toUInt32(1000 + cityHash64('watch', creator_id, date, i) % 59000)] AS watch;

INSERT INTO stg_rejected (source_table, rule_id, reason, raw_row, _batch_id) VALUES
    ('raw_cd_impression', 'NO_CREATOR', 'videoId V999999901 not in dim_video', '{"videoId":"V999999901"}', 'gen'),
    ('raw_cd_impression', 'NO_CREATOR', 'videoId V999999902 not in dim_video', '{"videoId":"V999999902"}', 'gen');
