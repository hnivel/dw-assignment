-- S2 fixture for test_etl.py.

INSERT INTO capacity_forecast (month, surface, forecastImpr, createdAt) VALUES
    ('2026-02', 'FOR_YOU', 1000000, '2026-01-25 10:00:00');

INSERT INTO impression_daily (statDate, videoId, impressions, clicks, updatedAt) VALUES
    ('2026-01-10', 'V000000077', 2000, 50, '2026-01-11 08:00:00');

INSERT INTO impression (impressionId, requestId, videoId, viewerId, surface, slot, servedAt, clicked, dwellMs, model, exp) VALUES
    ('imp-1', 'req-1', 'V000000077', 'viewer-1', 'FOR_YOU', 1, '2026-01-10 20:00:00', 1, 3000, '{"name": "ranker", "version": "v1.2"}', '{"bucket": "A"}');
