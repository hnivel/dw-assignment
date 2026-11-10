-- S3 fixture for test_warehouse_checks.py. Every creator-day is audited CLEAN two days later at 09:00 (Vietnam time),
-- except the hand-written days of CR000001, CR000004 (two revisions recorded at the same time: revision 2 wins)
-- and CR000150 (BANNED on 10 Sep).

INSERT INTO "AuditResults" ("CaseId", "CreatorRef", "TrafficDate", "Verdict", "IvtPct", "FlaggedViews", "Reason", "Revision", "AuditedAtLocal", "Auditor")
SELECT 'C-' || ref || '-' || to_char(d, 'YYYYMMDD'), ref, to_char(d, 'YYYYMMDD')::int, 'OK', 2, 0, 'none', 1,
       d + interval '2 days 9 hours', 'auditor-1'
FROM (VALUES ('cr_000002', '2026-08-01'), ('cr_000003', '2026-08-01'), ('cr_000004', '2026-08-01'),
             ('cr_000005', '2026-08-12'), ('cr_000150', '2026-08-01')) AS c (ref, first_day),
LATERAL generate_series(first_day::timestamp, '2026-09-30'::timestamp, interval '1 day') AS d
WHERE NOT (ref = 'cr_000150' AND d = '2026-09-10') AND NOT (ref = 'cr_000004' AND d = '2026-09-03');

INSERT INTO "AuditResults" ("CaseId", "CreatorRef", "TrafficDate", "Verdict", "IvtPct", "FlaggedViews", "Reason", "Revision", "AuditedAtLocal", "Auditor") VALUES
    ('C-1-0829', 'cr_000001', 20260829, 'OK', 0, 0, 'none', 1, '2026-08-31 10:00:00', 'auditor-1'),
    ('C-1-0829', 'cr_000001', 20260829, 'SUSPICIOUS', 20, 400, 'bot_farm', 2, '2026-09-20 10:00:00', 'auditor-2'),
    ('C-1-0830', 'cr_000001', 20260830, 'OK', 0, 0, 'none', 1, '2026-09-10 10:00:00', 'auditor-1'),
    ('C-1-0901', 'cr_000001', 20260901, 'SUSPICIOUS', 50, 5000, 'bot_farm', 1, '2026-09-02 10:00:00', 'auditor-1'),
    ('C-1-0902', 'cr_000001', 20260902, 'OK', 1, 20000, 'none', 1, '2026-09-03 10:00:00', 'auditor-1'),
    ('C-4-0903', 'cr_000004', 20260903, 'OK', 0, 0, 'none', 1, '2026-09-05 09:00:00', 'auditor-1'),
    ('C-4-0903', 'cr_000004', 20260903, 'SUSPICIOUS', 40, 400, 'bot_farm', 2, '2026-09-05 09:00:00', 'auditor-1'),
    ('C-150-0910', 'cr_000150', 20260910, 'BANNED', 100, 1000, 'bot_farm', 1, '2026-09-12 09:00:00', 'auditor-1');
