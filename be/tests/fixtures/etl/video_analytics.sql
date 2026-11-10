-- S1 fixture for test_etl.py. v000000099 is written now but its catalog row is dated 5 March 2026, so it arrives late.

INSERT INTO video_catalog (video_id, owner_id, title, category_id, duration_sec, upload_ts, visibility, lang, monetizable, removed_ts, updated_ts) VALUES
    ('v000000077', 123, 'Tết vlog', 'ent', 60, 1764547200000, 'public', 'vi', true, NULL, 1764550800000),
    ('v000000205', 205, 'Comedy sketch', 'ENT ', 45, 1736899200000, 'public', 'vi', true, NULL, 1736899200000),
    ('v000000150', 150, 'Bài học toán', '101', 300, 1768953600000, 'public', 'vi', true, NULL, 1768957200000),
    ('v000000099', 205, 'Late catalog row', 'ent', 45, 1771459200000, 'public', 'vi', true, NULL, 1772668800000);

INSERT INTO video_daily_stats (video_id, stat_date, views_total, views_5s, avg_watch_pct, watch_sec_total, likes, comments, shares, saves, follows_gained, updated_at) VALUES
    ('v000000077', '2026-01-10', 500, 400, 55.50, 20000, 10, 2, 3, 1, 0, '2026-01-11 01:00:00+00'),
    ('v000000205', '2026-01-10', 900, 700, 40.00, 30000, 20, 3, 4, 2, 1, '2026-01-11 01:00:00+00'),
    ('v000000150', '2026-01-25', 100, 80, 70.00, 9000, 5, 1, 1, 0, 0, '2026-01-26 01:00:00+00');

-- The same play twice: the source has no unique key.
INSERT INTO play_events (event_id, video_id, creator_id, viewer_hash, event_ts, watch_sec, video_len_sec, autoplay, surface, device, app_ver, geo_country) VALUES
    ('e-001', 'v000000205', 205, 'viewer-9', 1768010400000, 30, 45, false, 'foryou', 'android', '1.10.2', 'vn'),
    ('e-001', 'v000000205', 205, 'viewer-9', 1768010400000, 30, 45, false, 'foryou', 'android', '1.10.2', 'vn');
