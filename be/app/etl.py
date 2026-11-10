"""ETL batch: copy the six sources into raw, standardize them through the stg views, load the core star schema.

    from datetime import datetime, timezone
    from app import etl
    counts = etl.run(datetime(2026, 2, 3, 12, tzinfo=timezone.utc))
    # {"video_daily_stats": {"raw": 3, "rejected": 0, "core": 3}, ...}

Only source rows timestamped at or before as_of are read. Dimensions load before facts. Rows that cannot load go to
stg_rejected and are retried by every later batch.
"""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .db import APP_DIR, _used, statements, warehouse
from .sources import attach_sources

ETL_SQL_DIR = APP_DIR / "etl_sql"
VIETNAM = ZoneInfo("Asia/Ho_Chi_Minh")
LOOKBACK = timedelta(days=60)
LOAD_STEPS = ["extract", "reference", "creator_graduation", "creator_scd2", "creator_graduation", "video", "facts"]

PREVIOUS_RUNS = "SELECT uniqExact(batch_id) FROM etl_batch_count WHERE startsWith(batch_id, {prefix:String})"
VIDEO_DAY_MONTHS = "SELECT DISTINCT toYYYYMM(date) FROM fact_video_daily WHERE _batch_id = {batch_id:String}"
PAYOUT_MONTHS = """
SELECT DISTINCT month_key FROM stg_fin_creator_payout
WHERE reject_rule = '' AND _batch_id = (SELECT argMax(_batch_id, _ingested_at) FROM raw_fin_creator_payout)
  AND (_batch_id = {batch_id:String}
       OR row_key IN (SELECT row_key FROM stg_rejected FINAL WHERE source_table = 'creator_payout' AND NOT resolved))
"""
BATCH_COUNTS = "SELECT table_name, layer, row_count FROM etl_batch_count WHERE batch_id = {batch_id:String}"


def _run_file(ch, name: str, params: dict) -> None:
    for sql in statements((ETL_SQL_DIR / f"{name}.sql").read_text(encoding="utf-8")):
        ch.command(sql, parameters=_used(sql, params))


def _column(ch, sql: str, params: dict) -> list:
    return [row[0] for row in ch.query(sql, parameters=_used(sql, params)).result_rows]


def run(as_of: datetime, ch=None, source_prefix: str = "") -> dict:
    """Run one batch as of `as_of` (UTC); return {source_table: {"raw": n, "rejected": n, "core": n}}."""
    ch = ch or warehouse()
    attach_sources(ch, source_prefix)
    as_of = as_of.astimezone(timezone.utc)
    prefix = f"ETL-{as_of:%Y%m%d%H%M}-"
    batch_id = f"{prefix}{_column(ch, PREVIOUS_RUNS, {'prefix': prefix})[0] + 1}"
    as_of_utc = as_of.replace(tzinfo=None)
    params = {"batch_id": batch_id, "as_of": as_of_utc, "as_of_date": as_of.astimezone(VIETNAM).date(),
              "lookback_from": as_of_utc - LOOKBACK}

    for name in LOAD_STEPS:
        _run_file(ch, name, params)
    for month in _column(ch, VIDEO_DAY_MONTHS, params):
        _run_file(ch, "creator_category_month", params | {"month": month})
    for month in _column(ch, PAYOUT_MONTHS, params):
        _run_file(ch, "finance_month", params | {"month": month})
    _run_file(ch, "finance", params)
    _run_file(ch, "rejects", params)
    _run_file(ch, "counts", params)

    counts: dict[str, dict[str, int]] = {}
    for table, layer, n in ch.query(BATCH_COUNTS, parameters=_used(BATCH_COUNTS, params)).result_rows:
        counts.setdefault(table, {"raw": 0, "rejected": 0, "core": 0})[layer] = n
    return counts
