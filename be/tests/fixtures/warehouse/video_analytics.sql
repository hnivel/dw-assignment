-- S1 fixture for test_warehouse_checks.py. CR000001 reproduces the worked example of the payout model:
--   1 Sep ENT G = 10,000 FLAGGED 50%, 2 Sep ENT G = 2,000,000 CLEAN 1%              -> net 1,985,000
--   30 Aug EDU G = 900, not audited at the 1 Sep payout, CLEAN on 10 Sep (slide 23) -> held, then released 900
--   29 Aug EDU G = 2,000 paid at 14,520 VND per 1,000, audit revised to 20%         -> adjustment -5,808
-- v000000022 has an unknown category code (mapped to GENERAL); v000000031 to 38 are CR000003's February videos.

INSERT INTO video_catalog (video_id, owner_id, title, category_id, duration_sec, upload_ts, visibility, lang, monetizable, removed_ts, updated_ts)
SELECT video_id, owner_id, 'video ' || video_id, category_id, 60, ms, 'public', 'vi', true, NULL, ms
FROM (VALUES
    ('v000000011', 1, 'ent', '2026-08-25'), ('v000000012', 1, '101', '2026-08-01'),
    ('v000000021', 2, 'music', '2026-07-01'), ('v000000022', 2, 'zz_unknown', '2026-07-01'),
    ('v000000039', 3, 'ent', '2026-07-15'), ('v000000041', 4, 'tech', '2026-07-01'),
    ('v000000051', 5, 'ent', '2026-08-12'), ('v000001501', 150, 'ent', '2026-07-01'),
    ('v000000031', 3, 'ent', '2026-02-02'), ('v000000032', 3, 'ent', '2026-02-03'),
    ('v000000033', 3, 'ent', '2026-02-04'), ('v000000034', 3, 'ent', '2026-02-05'),
    ('v000000035', 3, 'ent', '2026-02-06'), ('v000000036', 3, 'ent', '2026-02-07'),
    ('v000000037', 3, 'ent', '2026-02-08'), ('v000000038', 3, 'ent', '2026-02-09')
) AS v (video_id, owner_id, category_id, published),
LATERAL (SELECT (extract(epoch FROM (published || ' 02:00:00+00')::timestamptz) * 1000)::bigint AS ms) AS t;

-- Background traffic from publication to 30 Sep, written the next day.
INSERT INTO video_daily_stats (video_id, stat_date, views_total, views_5s, avg_watch_pct, watch_sec_total, likes, comments, shares, saves, follows_gained, updated_at)
SELECT video_id, d::date, views, views * 8 / 10, 50, views * 20, views / 20, views / 100, views / 80, 0, 0,
       d + interval '1 day 1 hour'
FROM (VALUES ('v000000021', '2026-08-01'), ('v000000022', '2026-08-01'), ('v000000039', '2026-08-01'),
             ('v000000041', '2026-08-01'), ('v000000051', '2026-08-12'), ('v000001501', '2026-08-01')) AS v (video_id, first_day),
LATERAL generate_series(first_day::timestamptz, '2026-09-30 00:00+00'::timestamptz, interval '1 day') AS d,
LATERAL (SELECT CASE WHEN video_id = 'v000000022' THEN 10 ELSE 1000 + (extract(day FROM d)::int * 37) % 500 END AS views) AS n;

INSERT INTO video_daily_stats (video_id, stat_date, views_total, views_5s, avg_watch_pct, watch_sec_total, likes, comments, shares, saves, follows_gained, updated_at) VALUES
    ('v000000011', '2026-09-01', 12000, 10000, 60.00, 7200, 100, 10, 5, 0, 0, '2026-09-02 01:00:00+00'),
    ('v000000011', '2026-09-02', 2400000, 2000000, 60.00, 1440000, 20000, 900, 700, 0, 0, '2026-09-03 01:00:00+00'),
    ('v000000012', '2026-08-29', 2500, 2000, 60.00, 1500, 30, 2, 2, 0, 0, '2026-08-30 01:00:00+00'),
    ('v000000012', '2026-08-30', 1100, 900, 60.00, 700, 10, 1, 1, 0, 0, '2026-08-31 01:00:00+00');

-- CR000003's February: eight videos, one day of views each.
INSERT INTO video_daily_stats (video_id, stat_date, views_total, views_5s, avg_watch_pct, watch_sec_total, likes, comments, shares, saves, follows_gained, updated_at)
SELECT video_id, '2026-02-10', 1000, 800, 50, 20000, 50, 10, 12, 0, 0, '2026-02-11 01:00:00+00'
FROM video_catalog WHERE owner_id = 3 AND video_id < 'v000000039';

INSERT INTO play_events (event_id, video_id, creator_id, viewer_hash, event_ts, watch_sec, video_len_sec, autoplay, surface, device, app_ver, geo_country) VALUES
    ('p-1', 'v000000021', 2, 'viewer-1', 1788588000000, 12, 60, false, 'foryou', 'ios', '1.10.2', 'vn'),
    ('p-2', 'v000000041', 4, 'viewer-2', 1788591600000, 3, 60, true, 'foryou', 'android', '1.9.4', 'vn'),
    ('p-3', 'v000000011', 1, 'viewer-3', 1788595200000, 60, 60, false, 'search', 'web', '1.10.2', 'vn');
