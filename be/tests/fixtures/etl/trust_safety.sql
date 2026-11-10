-- S3 fixture for test_etl.py.

INSERT INTO "AuditResults" ("CaseId", "CreatorRef", "TrafficDate", "Verdict", "IvtPct", "FlaggedViews", "Reason", "Revision", "AuditedAtLocal", "Auditor") VALUES
    ('CASE-1', 'cr_000123', 20260110, 'OK', 1.50, 6, 'none', 1, '2026-01-12 09:00:00', 'auditor-1');
