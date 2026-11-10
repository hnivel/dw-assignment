-- S2 fixture for test_warehouse_checks.py: daily impressions of every video-day with views, a few impression events,
-- one of them for a video that never reaches the catalog (DQ_NO_CREATOR), and the September capacity forecast.

INSERT INTO capacity_forecast (month, surface, forecastImpr, createdAt) VALUES
    ('2026-09', 'FOR_YOU', 9000000, '2026-08-25 10:00:00'),
    ('2026-09', 'SEARCH', 1000000, '2026-08-25 10:00:00');

INSERT INTO impression_daily (statDate, videoId, impressions, clicks, updatedAt)
WITH RECURSIVE days (d) AS (
    SELECT DATE('2026-08-01') UNION ALL SELECT d + INTERVAL 1 DAY FROM days WHERE d < DATE('2026-09-30')
)
SELECT days.d, v.video_id, v.per_day, v.per_day DIV 20, TIMESTAMP(days.d + INTERVAL 1 DAY, '08:00:00')
FROM days
CROSS JOIN (
    SELECT 'V000000021' AS video_id, DATE('2026-08-01') AS first_day, 2800 AS per_day
    UNION ALL SELECT 'V000000022', DATE('2026-08-01'), 40
    UNION ALL SELECT 'V000000039', DATE('2026-08-01'), 1600
    UNION ALL SELECT 'V000000041', DATE('2026-08-01'), 2200
    UNION ALL SELECT 'V000000051', DATE('2026-08-12'), 4000
    UNION ALL SELECT 'V000001501', DATE('2026-08-01'), 2800
) AS v
WHERE days.d >= v.first_day;

INSERT INTO impression_daily (statDate, videoId, impressions, clicks, updatedAt) VALUES
    ('2026-09-01', 'V000000011', 30000, 3000, '2026-09-02 08:00:00'),
    ('2026-09-02', 'V000000011', 6000000, 600000, '2026-09-03 08:00:00'),
    ('2026-08-29', 'V000000012', 6000, 600, '2026-08-30 08:00:00'),
    ('2026-08-30', 'V000000012', 3000, 300, '2026-08-31 08:00:00');

INSERT INTO impression (impressionId, requestId, videoId, viewerId, surface, slot, servedAt, clicked, dwellMs, model, exp) VALUES
    ('imp-1', 'req-1', 'V000000021', 'viewer-1', 'FOR_YOU', 1, '2026-09-05 20:00:00', 1, 3000, '{"name": "ranker", "version": "v1.2"}', '{"bucket": "A"}'),
    ('imp-2', 'req-1', 'V000000041', 'viewer-1', 'FOR_YOU', 2, '2026-09-05 20:00:01', 0, 800, '{"name": "ranker", "version": "v1.2"}', '{"bucket": "A"}'),
    ('imp-3', 'req-2', 'V000000011', 'viewer-2', 'FOR_YOU', 1, '2026-09-06 21:00:00', 1, 5000, '{"name": "ranker", "version": "v1.3"}', '{"bucket": "B"}'),
    ('imp-9', 'req-3', 'V999999999', 'viewer-3', 'FOR_YOU', 1, '2026-09-07 21:00:00', 0, 500, '{"name": "ranker", "version": "v1.3"}', '{"bucket": "B"}');
