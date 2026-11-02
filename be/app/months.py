from datetime import date, datetime, time, timedelta, timezone


def bounds(month_key: int) -> tuple[date, date]:
    start = date(month_key // 100, month_key % 100, 1)
    return start, next_start(start) - timedelta(days=1)


def next_start(start: date) -> date:
    return date(start.year + start.month // 12, start.month % 12 + 1, 1)


def following(month_key: int) -> int:
    start = next_start(bounds(month_key)[0])
    return start.year * 100 + start.month


def previous(month_key: int) -> int:
    year, month = divmod(month_key, 100)
    return (year - 1) * 100 + 12 if month == 1 else month_key - 1


def default_tau(month_key: int) -> datetime:
    """Snapshot cut-off: noon UTC three days after month end, when most audits of the month are in."""
    return datetime.combine(bounds(month_key)[1] + timedelta(days=3), time(12), tzinfo=timezone.utc)
