-- S3 Trust & Safety (PostgreSQL, database trust_safety). PascalCase quoted identifiers.

CREATE TABLE "AuditResults" (
    "CaseId"        TEXT,
    "CreatorRef"    TEXT,             -- cr_000123
    "TrafficDate"   INT,              -- 20260901
    "Verdict"       TEXT,             -- OK, SUSPICIOUS, BANNED
    "IvtPct"        NUMERIC(5,2),     -- invalid traffic in %, 0 to 100
    "FlaggedViews"  BIGINT,
    "Reason"        TEXT,
    "Revision"      INT,              -- a corrected audit is a new row with a higher revision
    "AuditedAtLocal" TIMESTAMP,       -- no time zone, Vietnam time
    "Auditor"       TEXT,
    PRIMARY KEY ("CaseId", "Revision")
);

CREATE INDEX idx_auditresults_auditedatlocal ON "AuditResults" ("AuditedAtLocal");
