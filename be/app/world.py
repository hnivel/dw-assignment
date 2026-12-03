"""World simulator: plays the platform and the recommender, writing each month's operational data into the six
source databases (sources/*.sql) with the timestamps the real systems would give them.

    from app import world
    world.seed(creators=2000, start=date(2026, 1, 1), months=6)
    summary = world.simulate_month(202601)
    summary = world.simulate_month(202602, plan={"NEW": 2.0e8, "T1": 9.0e8, "T2": 6.0e8, "T3": 3.0e8})

Deterministic: every random draw comes from a generator seeded by (SEED, month, stream name), and the world's state
(creators, contracts, recent videos) is read back from the source databases. Months must be simulated in order.
"""
import json
import unicodedata
import zlib
from datetime import date, datetime, time, timedelta, timezone

import numpy as np

from .db import source_mysql, source_pg
from .months import bounds, default_tau, following, previous
from .sources import reset_sources

SEED = 20260101
SEGMENTS = ["NEW", "T1", "T2", "T3"]  # index 0 is NEW, 1 to 3 are tiers
TIER_NAMES = {1: "Gold", 2: "Silver", 3: "Bronze"}
TIER_SHARE = [0.07, 0.25, 0.68]
CATEGORIES = ["EDU", "TECH", "MUSIC", "ENT", "GENERAL"]
CATEGORY_SHARE = [0.12, 0.14, 0.22, 0.32, 0.20]
CRM_CATEGORY = ["Education", "Technology", "Music", "Entertainment", "General"]
CATALOG_CODES = [["101", "101_v2"], ["tech", "Tech "], ["music"], ["ent", "ENT "], ["general"]]
UNMAPPED_CODE = "zz_legacy"
GENERAL = CATEGORIES.index("GENERAL")

BASE_VIEWS = np.array([2200.0, 30000.0, 8000.0, 2000.0])
IMPRESSIONS_PER_VIEW = np.array([4.0, 1.6, 2.2, 2.8])
ALPHA = np.array([0.6, 0.9, 0.8, 0.75])
VIDEOS_PER_MONTH = np.array([0, 12, 7, 4])
LIFETIME_DAYS = 21
NEW_DAYS = 90
JOIN_RATE = 0.05
TIER_CHANGE_RATE = 0.03
FRAUD_RATE = 0.03
LATE_CATALOG_VIDEOS = 3
TET_SURGE_DAYS = (np.datetime64("2026-02-10"), np.datetime64("2026-02-25"))
TET_SURGE = np.array([1.0, 1.0, 1.5, 1.8, 1.3])
SURFACE_SHARE = {"FOR_YOU": 0.70, "EXPLORE": 0.15, "SEARCH": 0.10, "PROFILE": 0.05}
FUND_VND = 5_000_000_000
VIETNAM_OFFSET = np.timedelta64(7, "h")
HOUR = np.timedelta64(1, "h")
DAY_MS = 86_400_000

FAMILY_NAMES = ["Nguyễn", "Trần", "Lê", "Phạm", "Hoàng", "Vũ", "Đặng", "Bùi"]
GIVEN_NAMES = ["An", "Bình", "Chi", "Dũng", "Hà", "Lan", "Minh", "Ngọc", "Phúc", "Thảo"]
GENDERS = ["M", "Nam", "F", "Nữ", ""]
CRM_PROVINCES = ["Hà Nội", "ha noi", " HÀ NỘI", "TP. Hồ Chí Minh", "tp hcm", " tp   hcm ", "Đà Nẵng", "da nang",
                 "Cần Thơ", "Hải Phòng", "hai phong"]
CRM_COUNTRIES = ["Việt Nam", "Viet Nam", "vietnam", "VIET NAM"]
MANAGERS = ["pm.lan@example.com", "pm.minh@example.com", "pm.hoa@example.com", "pm.tuan@example.com"]


def _nfd(text: str) -> str:
    return unicodedata.normalize("NFD", text)


CATEGORY_MAPPING = [
    ("VIDEO_ANALYTICS", "101", "EDU", "legacy numeric code"),
    ("VIDEO_ANALYTICS", "101_v2", "edu", "legacy numeric code, second version"),
    (" video_analytics", "tech", "TECH", None),
    ("VIDEO_ANALYTICS", "music", "Music ", None),
    ("VIDEO_ANALYTICS", " ENT", "ent ", None),
    ("VIDEO_ANALYTICS", "general", "GENERAL", None),
    ("CRM", "Education", "EDU", None),
    ("CRM", "Technology", "TECH", None),
    ("crm", "Music", "MUSIC", None),
    ("CRM", "Entertainment ", "ENT", None),
    ("CRM", "General", "GENERAL", None),
]
PROVINCE_MAPPING = [
    (_nfd(" Hà Nội "), "hn", "Hà Nội"), ("ha noi", "HN", "Hà Nội"),
    ("TP. Hồ Chí Minh", "HCM", "TP. Hồ Chí Minh"), ("tp  hcm", "HCM", _nfd("TP. Hồ Chí Minh")),
    ("Đà Nẵng", "DN", "Đà Nẵng"), ("da nang", "DN", "Đà Nẵng"),
    (_nfd("Cần Thơ"), "CT", "Cần Thơ"),
    ("Hải Phòng", "HP", "Hải Phòng"), ("hai phong ", "hp", "Hải Phòng"),
]
COUNTRY_MAPPING = [("Vietnam", "VN", "Việt Nam"), ("viet nam", "VN", "Việt Nam"), (_nfd(" Việt Nam"), "vn", "Việt Nam")]
FIXED_HOLIDAYS = [((1, 1), "Tết Dương lịch"), ((4, 30), "Ngày Thống nhất"), ((5, 1), "Quốc tế Lao động"),
                  ((9, 2), "Quốc khánh")]
TET_HOLIDAYS = {2024: (date(2024, 2, 8), 7), 2025: (date(2025, 1, 25), 9), 2026: (date(2026, 2, 16), 5),
                2027: (date(2027, 2, 5), 5)}


# ------------------------------------------------------------------------------------------------ randomness

def _rng(month_key: int, stream: str) -> np.random.Generator:
    return np.random.default_rng([SEED, month_key, zlib.crc32(stream.encode())])


def _unit(stream: str, keys: np.ndarray) -> np.ndarray:
    """A stable uniform number in [0, 1) per key (splitmix64), for traits that must not change between months."""
    x = np.asarray(keys, dtype=np.uint64) ^ np.uint64(zlib.crc32(stream.encode()))
    x = x + np.uint64(0x9E3779B97F4A7C15)
    x = (x ^ (x >> np.uint64(30))) * np.uint64(0xBF58476D1CE4E5B9)
    x = (x ^ (x >> np.uint64(27))) * np.uint64(0x94D049BB133111EB)
    x = x ^ (x >> np.uint64(31))
    return (x >> np.uint64(11)).astype(np.float64) / 2.0**53


# ------------------------------------------------------------------------------------------------ time helpers

def _month_key(day: date) -> int:
    return day.year * 100 + day.month


def _period(month_key: int) -> str:
    return f"{month_key // 100}-{month_key % 100:02d}"


def _vietnam_to_epoch_ms(local: np.ndarray) -> np.ndarray:
    return (local.astype("datetime64[ms]") - VIETNAM_OFFSET).astype(np.int64)


def _epoch_ms_to_vietnam_day(ms: np.ndarray) -> np.ndarray:
    return (np.asarray(ms, dtype=np.int64).astype("datetime64[ms]") + VIETNAM_OFFSET).astype("datetime64[D]")


def _days(start: date, end: date) -> int:
    return (end - start).days + 1


# ------------------------------------------------------------------------------------------------ writers

def _copy(prefix: str, database: str, table: str, columns: list[str], rows: list[tuple]) -> int:
    with source_pg(prefix + database) as conn, conn.cursor() as cur:
        with cur.copy(f"COPY {table} ({', '.join(columns)}) FROM STDIN") as copy:
            for row in rows:
                copy.write_row(row)
    return len(rows)


def _insert(prefix: str, database: str, table: str, columns: list[str], rows: list[tuple], batch: int = 5000) -> int:
    sql = f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join(['%s'] * len(columns))})"
    with source_mysql(prefix + database) as conn, conn.cursor() as cur:
        for i in range(0, len(rows), batch):
            cur.executemany(sql, rows[i:i + batch])
    return len(rows)


# ------------------------------------------------------------------------------------------------ creators

def _concat(a: dict, b: dict) -> dict:
    return {k: np.concatenate([a[k], b[k]]) for k in a}


def _creator_rows(cr: dict, rng: np.random.Generator) -> tuple[list[tuple], list[tuple]]:
    """CRM creator and contract rows as written on the day each creator joined (ENDED/PAUSED contracts at `ended`)."""
    n = len(cr["id"])
    family = rng.integers(0, len(FAMILY_NAMES), n)
    given = rng.integers(0, len(GIVEN_NAMES), n)
    gender = rng.integers(0, len(GENDERS), n)
    birth_unknown = rng.random(n) < 0.10
    birth = np.datetime64("1980-01-01") + rng.integers(0, 25 * 365, n)
    province = rng.integers(0, len(CRM_PROVINCES), n)
    country = rng.integers(0, len(CRM_COUNTRIES), n)
    manager = rng.integers(0, len(MANAGERS), n)
    ewallet = rng.random(n) < 0.25
    exclusive = rng.random(n) < 0.15
    creators, contracts = [], []
    for i, (cid, joined, tier, status, category, changed) in enumerate(zip(
            cr["id"].tolist(), cr["joined"].tolist(), cr["tier"].tolist(), cr["status"].tolist(),
            cr["category"].tolist(), cr["changed"].tolist())):
        name = f"{FAMILY_NAMES[family[i]]} {GIVEN_NAMES[given[i]]}"
        creators.append((cid, f"CR{cid:06d}", f"creator{cid}", name, GENDERS[gender[i]],
                         date(1900, 1, 1) if birth_unknown[i] else birth[i].item(), CRM_PROVINCES[province[i]],
                         CRM_COUNTRIES[country[i]], joined, MANAGERS[manager[i]],
                         "ewallet" if ewallet[i] else "bank", joined, 0))
        contracts.append((f"CT-{cid}", cid, TIER_NAMES[tier], "exclusive" if exclusive[i] else "standard", status,
                          joined.date(), changed.date() if status == "ENDED" else None, CRM_CATEGORY[category],
                          changed))
    return creators, contracts


def _write_creators(prefix: str, cr: dict, rng: np.random.Generator) -> dict:
    creators, contracts = _creator_rows(cr, rng)
    return {
        "creator": _insert(prefix, "creator_crm", "creator",
                           ["id", "creator_code", "handle", "display_name", "gender", "birth_date", "province",
                            "country", "joined_at", "manager_email", "payout_method", "updated_at", "is_deleted"],
                           creators),
        "contract": _insert(prefix, "creator_crm", "contract",
                            ["contract_id", "creator_id", "tier_name", "contract_type", "status", "start_date",
                             "end_date", "primary_category", "updated_at"], contracts),
    }


def _load_creators(prefix: str) -> dict:
    tiers = {name: tier for tier, name in TIER_NAMES.items()}
    with source_mysql(prefix + "creator_crm") as conn, conn.cursor() as cur:
        cur.execute("SELECT c.id, c.joined_at, k.tier_name, k.status, k.primary_category "
                    "FROM creator AS c JOIN contract AS k ON k.creator_id = c.id ORDER BY c.id")
        rows = cur.fetchall()
    return {
        "id": np.array([r[0] for r in rows], dtype=np.int64),
        "joined": np.array([r[1] for r in rows], dtype="datetime64[s]"),
        "tier": np.array([tiers[r[2]] for r in rows], dtype=np.int64),
        "active": np.array([r[3] == "ACTIVE" for r in rows], dtype=bool),
        "category": np.array([CRM_CATEGORY.index(r[4]) for r in rows], dtype=np.int64),
    }


def _segment_at(creators: dict, day_one: date) -> np.ndarray:
    tenure = (np.datetime64(day_one, "D") - creators["joined"].astype("datetime64[D]")).astype(np.int64)
    return np.where(tenure < NEW_DAYS, 0, creators["tier"])


def _joiners(month_key: int, creators: dict) -> dict:
    start, end = bounds(month_key)
    rng = _rng(month_key, "joiners")
    n = int(rng.poisson(JOIN_RATE * creators["active"].sum()))
    day = np.datetime64(start, "D") + rng.integers(0, _days(start, end), n)
    joined = day.astype("datetime64[s]") + rng.integers(8 * 3600, 20 * 3600, n).astype("timedelta64[s]")
    return {
        "id": creators["id"].max() + 1 + np.arange(n, dtype=np.int64),
        "joined": joined,
        "tier": np.where(rng.random(n) < 0.1, 2, 3).astype(np.int64),
        "active": np.ones(n, dtype=bool),
        "category": rng.choice(len(CATEGORIES), n, p=CATEGORY_SHARE).astype(np.int64),
    }


def _tier_changes(month_key: int, creators: dict, eligible: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Promotions and demotions: (creator positions, new tiers, CRM update time in Vietnam time)."""
    start, end = bounds(month_key)
    rng = _rng(month_key, "tiers")
    n = len(creators["id"])
    changed = (rng.random(n) < TIER_CHANGE_RATE) & eligible
    promote = rng.random(n) < 0.5
    tier = creators["tier"]
    new_tier = np.select([tier == 1, tier == 3, promote], [2, 2, 1], 3)
    at = (np.datetime64(start, "D") + rng.integers(1, _days(start, end), n)).astype("datetime64[s]") \
        + (10 * 3600 + rng.integers(0, 3600, n)).astype("timedelta64[s]")
    idx = np.flatnonzero(changed)
    return idx, new_tier[idx], at[idx]


# ------------------------------------------------------------------------------------------------ videos

def _new_videos(month_key: int, creators: dict) -> dict:
    """The month's uploads: T1 about 12, T2 7, T3 4 per active creator (+0 to 2), after the creator joined."""
    start, end = bounds(month_key)
    rng = _rng(month_key, "videos")
    n = len(creators["id"])
    count = np.where(creators["active"], VIDEOS_PER_MONTH[creators["tier"]] + rng.integers(0, 3, n), 0)
    owner = np.repeat(np.arange(n), count)
    published = np.datetime64(start, "D") + rng.integers(0, _days(start, end), len(owner))
    after_join = published > creators["joined"][owner].astype("datetime64[D]")
    owner, published = owner[after_join], published[after_join]
    m = len(owner)
    upload_ms = _vietnam_to_epoch_ms(published) + rng.integers(0, DAY_MS, m)
    category = np.where(rng.random(m) < 0.8, creators["category"][owner], rng.integers(0, len(CATEGORIES), m))
    variant = rng.integers(0, 2, m)
    raw_code = np.array([CATALOG_CODES[c][v % len(CATALOG_CODES[c])] for c, v in zip(category.tolist(), variant.tolist())],
                        dtype=object)
    legacy = rng.random(m) < 0.005
    raw_code[legacy] = UNMAPPED_CODE
    category[legacy] = GENERAL
    return {
        "video": (month_key % 10000) * 100000 + np.arange(m, dtype=np.int64),
        "creator": creators["id"][owner],
        "published": published,
        "category": category.astype(np.int64),
        "duration": rng.integers(15, 181, m),
        "upload_ms": upload_ms,
        "updated_ms": upload_ms + rng.integers(60_000, 600_000, m),
        "raw_code": raw_code,
    }


def _catalog_rows(videos: dict) -> list[tuple]:
    return [(f"v{vid:09d}", owner, f"Video số {vid % 100000}", code, duration, upload, "public", "vi", True, None, updated)
            for vid, owner, code, duration, upload, updated in zip(
                videos["video"].tolist(), videos["creator"].tolist(), videos["raw_code"].tolist(),
                videos["duration"].tolist(), videos["upload_ms"].tolist(), videos["updated_ms"].tolist())]


CATALOG_COLUMNS = ["video_id", "owner_id", "title", "category_id", "duration_sec", "upload_ts", "visibility", "lang",
                   "monetizable", "removed_ts", "updated_ts"]


def _load_recent_videos(prefix: str, month_key: int) -> dict:
    """Videos published in the LIFETIME_DAYS before the month: they keep collecting views in it."""
    start = np.datetime64(bounds(month_key)[0], "D")
    lookup = {code.strip().lower(): c for c, codes in enumerate(CATALOG_CODES) for code in codes}
    with source_pg(prefix + "video_analytics") as conn, conn.cursor() as cur:
        cur.execute("SELECT video_id, owner_id, category_id, duration_sec, upload_ts FROM video_catalog "
                    "WHERE upload_ts >= %s AND upload_ts < %s ORDER BY video_id",
                    (int(_vietnam_to_epoch_ms(start - LIFETIME_DAYS)), int(_vietnam_to_epoch_ms(start))))
        rows = cur.fetchall()
    return {
        "video": np.array([int(r["video_id"][1:]) for r in rows], dtype=np.int64),
        "creator": np.array([r["owner_id"] for r in rows], dtype=np.int64),
        "published": _epoch_ms_to_vietnam_day(np.array([r["upload_ts"] for r in rows], dtype=np.int64)),
        "category": np.array([lookup.get(r["category_id"].strip().lower(), GENERAL) for r in rows], dtype=np.int64),
        "duration": np.array([r["duration_sec"] for r in rows], dtype=np.int64),
    }


def _core(videos: dict) -> dict:
    return {k: videos[k] for k in ("video", "creator", "published", "category", "duration")}


# ------------------------------------------------------------------------------------------------ traffic

def _video_days(month_key: int, creators: dict, videos: dict) -> dict:
    """Organic traffic of every (video, day) of the month within LIFETIME_DAYS of publication."""
    start, end = bounds(month_key)
    month_start, month_end = np.datetime64(start, "D"), np.datetime64(end, "D")
    first = np.maximum(videos["published"], month_start)
    last = np.minimum(videos["published"] + (LIFETIME_DAYS - 1), month_end)
    n = np.clip((last - first).astype(np.int64) + 1, 0, None)
    video = np.repeat(np.arange(len(n)), n)
    day = first[video] + (np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n))
    age = (day - videos["published"][video]).astype(np.int64)
    owner = np.searchsorted(creators["id"], videos["creator"][video])
    segment = _segment_at(creators, start)[owner]
    category = videos["category"][video]

    rng = _rng(month_key, "views")
    noise = 0.6 + 0.8 * rng.random(len(video))
    impressions_per_view = IMPRESSIONS_PER_VIEW[segment] + 0.4 * rng.random(len(video))
    in_surge = (day >= TET_SURGE_DAYS[0]) & (day <= TET_SURGE_DAYS[1])
    surge = np.where(in_surge, TET_SURGE[category], 1.0)
    views = BASE_VIEWS[segment] / (1 + age / 3) * surge * noise
    return {"video": video, "owner": owner, "day": day, "segment": segment, "category": category,
            "views": views, "impressions": views * impressions_per_view}


def _forecast_impressions(month_key: int, creators: dict, recent_videos: dict) -> float:
    videos = _concat(_core(recent_videos), _core(_new_videos(month_key, creators)))
    return float(_video_days(month_key, creators, videos)["impressions"].sum())


def _write_forecast(prefix: str, month_key: int, organic: float, created_at: datetime, rng) -> int:
    total = int(organic * (1 + rng.uniform(-0.02, 0.02)))
    shares = list(SURFACE_SHARE.items())
    amounts = [int(total * share) for _, share in shares[:-1]]
    amounts.append(total - sum(amounts))
    rows = [(_period(month_key), surface, amount, created_at) for (surface, _), amount in zip(shares, amounts)]
    return _insert(prefix, "content_distribution", "capacity_forecast",
                   ["month", "surface", "forecastImpr", "createdAt"], rows)


# ------------------------------------------------------------------------------------------------ seed

def _reference_rows() -> tuple[list, list]:
    holidays = []
    for year in range(2024, 2028):
        for (month, day), name in FIXED_HOLIDAYS:
            holidays.append((date(year, month, day), name, True, 1.10))
        first, length = TET_HOLIDAYS[year]
        name = _nfd("Tết Nguyên Đán ") if year % 2 else "Tết Nguyên Đán"
        holidays += [(first + timedelta(days=i), name, True, 1.80) for i in range(length)]
    categories = [(system, code, std, date(2024, 1, 1), None, note) for system, code, std, note in CATEGORY_MAPPING]
    return categories, sorted(holidays)


def seed(creators: int = 2000, start: date = date(2026, 1, 1), months: int = 6, prefix: str = "") -> None:
    """Reset the six source databases (<prefix><database>) and write the world before its first month: the creator
    base (joined from June 2024), reference tables, fund budgets of every month, the previous month's uploads and the
    capacity forecast of the first month."""
    reset_sources(prefix)
    start_key = _month_key(start)
    rng = _rng(start_key, "seed")
    first_join = np.datetime64("2024-06-01", "s")
    span = int((np.datetime64(start, "s") - first_join).astype(np.int64))
    joined = np.sort(first_join + rng.integers(0, span // 86400, creators) * 86400
                     + rng.integers(8 * 3600, 20 * 3600, creators)).astype("datetime64[s]")
    status_draw = rng.random(creators)
    status = np.where(status_draw < 0.03, "PAUSED", np.where(status_draw < 0.05, "ENDED", "ACTIVE"))
    base = {
        "id": np.arange(1, creators + 1, dtype=np.int64),
        "joined": joined,
        "tier": rng.choice([1, 2, 3], creators, p=TIER_SHARE).astype(np.int64),
        "active": status == "ACTIVE",
        "category": rng.choice(len(CATEGORIES), creators, p=CATEGORY_SHARE).astype(np.int64),
    }
    ended = np.datetime64(start - timedelta(days=1), "s") + np.timedelta64(9, "h")
    _write_creators(prefix, base | {"status": status, "changed": np.where(base["active"], joined,
                                                                          np.maximum(joined, ended))},
                    _rng(start_key, "profiles"))

    categories, holidays = _reference_rows()
    _copy(prefix, "reference", "category_mapping",
          ["source_system", "raw_code", "std_category", "valid_from", "valid_to", "note"], categories)
    _copy(prefix, "reference", "holiday_calendar", ["date", "holiday_name", "is_day_off", "season_index"], holidays)
    _copy(prefix, "reference", "province_mapping", ["raw_name", "province_code", "province_name"], PROVINCE_MAPPING)
    _copy(prefix, "reference", "country_mapping", ["raw_name", "country_code", "country_name"], COUNTRY_MAPPING)

    budgets, month_key = [], start_key
    for _ in range(months):
        approved = bounds(previous(month_key))[0] + timedelta(days=19)
        budgets.append((_period(month_key), FUND_VND, 4, "Hoa", approved.strftime("%d/%m/%Y"),
                        datetime.combine(approved, time(10))))
        month_key = following(month_key)
    _insert(prefix, "finance", "fund_budget",
            ["period", "fund_amount", "reserve_pct", "approved_by", "approved_on", "updated_at"], budgets)

    before = _new_videos(previous(start_key), base)
    _copy(prefix, "video_analytics", "video_catalog", CATALOG_COLUMNS, _catalog_rows(before))
    created_at = datetime.combine(bounds(previous(start_key))[0] + timedelta(days=24), time(10))
    _write_forecast(prefix, start_key, _forecast_impressions(start_key, base, before), created_at,
                    _rng(start_key, "forecast"))


# ------------------------------------------------------------------------------------------------ month

def _period_start(prefix: str) -> int:
    with source_mysql(prefix + "finance") as conn, conn.cursor() as cur:
        cur.execute("SELECT MIN(period) FROM fund_budget")
        period = cur.fetchone()[0]
    return int(period.replace("-", ""))


def _audit_rows(month_key: int, prefix: str, creators: dict, traffic: dict, views: np.ndarray,
                spike: np.ndarray) -> list[tuple]:
    """One audit per creator-day with views; spike days SUSPICIOUS; about 1% revised fifteen days later."""
    key = creators["id"][traffic["owner"]] * 100_000 + traffic["day"].astype(np.int64)
    keys, first, inverse = np.unique(key, return_index=True, return_inverse=True)
    day_views = np.bincount(inverse, weights=views)
    day_spike = np.bincount(inverse, weights=spike) > 0
    creator_id = keys // 100_000
    day = traffic["day"][first]
    third = following(following(_period_start(prefix)))
    banned_day = np.datetime64(date(third // 100, third % 100, 15), "D")
    banned = (creator_id % 997 == 0) & (day == banned_day)

    rng = _rng(month_key, "audits")
    k = len(keys)
    late = rng.random(k) < 0.10
    delay_hours = np.where(late, rng.uniform(96, 312, k), rng.uniform(24, 96, k))
    audited = day.astype("datetime64[s]") + (delay_hours * 3600).astype("timedelta64[s]")
    ivt = np.select([banned, day_spike], [90.0, rng.uniform(30, 60, k)], rng.uniform(0, 3, k)).round(2)
    verdict = np.select([banned, day_spike], ["BANNED", "SUSPICIOUS"], "OK")
    reason = np.select([banned, day_spike], ["policy", "bot_farm"], "none")
    revised = (rng.random(k) < 0.01) & ~banned
    auditor = rng.integers(1, 9, k)

    rows = []
    for i, (cid, d, v) in enumerate(zip(creator_id.tolist(), day.tolist(), day_views.tolist())):
        case = f"TS-{cid}-{d:%Y%m%d}"
        ref, traffic_date = f"cr_{cid:06d}", int(f"{d:%Y%m%d}")
        rows.append((case, ref, traffic_date, str(verdict[i]), float(ivt[i]), int(v * ivt[i] / 100), str(reason[i]), 1,
                     audited[i].item(), f"auditor-{auditor[i]}"))
        if revised[i]:
            raised = min(float(ivt[i]) + 20, 100.0)
            rows.append((case, ref, traffic_date, "SUSPICIOUS", raised, int(v * raised / 100), "view_loop", 2,
                         (audited[i] + np.timedelta64(15, "D")).item(), f"auditor-{auditor[i]}"))
    return rows


def _sampled_events(month_key: int, stream: str, creators: dict, traffic: dict) -> tuple[np.ndarray, np.ndarray]:
    """Event sample for about 10% of creators: 1 to 5 events per creator-day, on the creator's first video that day."""
    creator_id = creators["id"][traffic["owner"]]
    sampled = _unit(stream, creator_id) < 0.10
    rows = np.flatnonzero(sampled)
    key = creator_id[rows] * 100_000 + traffic["day"][rows].astype(np.int64)
    _, first = np.unique(key, return_index=True)
    picked = rows[first]
    rng = _rng(month_key, stream)
    per_day = rng.integers(1, 6, len(picked))
    event_rows = np.repeat(picked, per_day)
    event_ms = _vietnam_to_epoch_ms(traffic["day"][event_rows]) + rng.integers(0, DAY_MS, len(event_rows))
    return event_rows, event_ms


def simulate_month(month_key: int, plan: dict[str, float] | None = None, prefix: str = "") -> dict:
    """Write everything that happens in the month into the sources; `plan` maps segment -> planned impressions.

    Returns {"rows": {table: n}, "creators", "organic_impressions", "impressions", "organic_views", "views",
    "multipliers" (per segment), "qualified_views", "joined" (new creators who joined during the month)}.
    """
    start, end = bounds(month_key)
    month_start, month_end = np.datetime64(start, "D"), np.datetime64(end, "D")
    tau_ms = int(default_tau(month_key).timestamp() * 1000)
    rows: dict[str, int] = {}

    existing = _load_creators(prefix)
    joiners = _joiners(month_key, existing)
    creators = _concat(existing, joiners)
    rows |= _write_creators(prefix, joiners | {"status": np.full(len(joiners["id"]), "ACTIVE"),
                                               "changed": joiners["joined"]}, _rng(month_key, "profiles"))

    is_joiner = np.arange(len(creators["id"])) >= len(existing["id"])
    changed, new_tier, changed_at = _tier_changes(month_key, creators, creators["active"] & ~is_joiner)
    with source_mysql(prefix + "creator_crm") as conn, conn.cursor() as cur:
        cur.executemany("UPDATE contract SET tier_name = %s, updated_at = %s WHERE contract_id = %s",
                        [(TIER_NAMES[t], at, f"CT-{cid}") for t, at, cid in
                         zip(new_tier.tolist(), changed_at.tolist(), creators["id"][changed].tolist())])
    rows["contract_update"] = len(changed)

    recent = _load_recent_videos(prefix, month_key)
    uploads = _new_videos(month_key, creators)
    late = np.flatnonzero(uploads["published"] == month_end)[:LATE_CATALOG_VIDEOS]
    uploads["updated_ms"][late] = tau_ms + DAY_MS
    rows["video_catalog"] = _copy(prefix, "video_analytics", "video_catalog", CATALOG_COLUMNS, _catalog_rows(uploads))
    videos = _concat(_core(recent), _core(uploads))

    traffic = _video_days(month_key, creators, videos)
    segment = traffic["segment"]
    organic = np.bincount(segment, weights=traffic["impressions"], minlength=4)
    multiplier = np.ones(4)
    for name, planned in (plan or {}).items():
        s = SEGMENTS.index(name)
        if organic[s] > 0:
            multiplier[s] = planned / organic[s]
    impressions = traffic["impressions"] * multiplier[segment]
    views = traffic["views"] * multiplier[segment] ** ALPHA[segment]
    organic_views = traffic["views"].copy()
    creator_id = creators["id"][traffic["owner"]]
    fraud = _unit("fraud", creator_id) < FRAUD_RATE
    spike = fraud & (_unit("spike", creator_id * 100_000 + traffic["day"].astype(np.int64)) < 0.25)
    views[spike] *= 3
    organic_views[spike] *= 3
    views = np.rint(views).astype(np.int64)
    impressions = np.rint(impressions).astype(np.int64)

    rng = _rng(month_key, "engagement")
    n = len(views)
    qualified = (views * rng.uniform(0.7, 0.9, n)).astype(np.int64)
    watch_pct = np.minimum(95.0, 35 + 15 * (traffic["category"] == 0) + rng.uniform(0, 30, n)).round(2)
    duration = videos["duration"][traffic["video"]]
    watch_sec = (views * duration * watch_pct / 100).astype(np.int64)
    clicks = (impressions * rng.uniform(0.05, 0.15, n)).astype(np.int64)
    video_ids = videos["video"][traffic["video"]].tolist()
    days = traffic["day"].tolist()
    next_day_1am = {d: datetime.combine(d + timedelta(days=1), time(1)) for d in set(days)}
    stats_updated = {d: (local - timedelta(hours=7)).replace(tzinfo=timezone.utc) for d, local in next_day_1am.items()}

    stats = [(f"v{vid:09d}", d, v, q, p, w, int(v * 0.05), int(v * 0.01), int(v * 0.02), int(v * 0.012),
              int(v * 0.003), stats_updated[d])
             for vid, d, v, q, p, w in zip(video_ids, days, views.tolist(), qualified.tolist(), watch_pct.tolist(),
                                           watch_sec.tolist())]
    rows["video_daily_stats"] = _copy(prefix, "video_analytics", "video_daily_stats",
                                      ["video_id", "stat_date", "views_total", "views_5s", "avg_watch_pct",
                                       "watch_sec_total", "likes", "comments", "shares", "saves", "follows_gained",
                                       "updated_at"], stats)
    daily = [(d, f"V{vid:09d}", i, c, next_day_1am[d])
             for vid, d, i, c in zip(video_ids, days, impressions.tolist(), clicks.tolist())]
    rows["impression_daily"] = _insert(prefix, "content_distribution", "impression_daily",
                                       ["statDate", "videoId", "impressions", "clicks", "updatedAt"], daily)

    rows["AuditResults"] = _copy(
        prefix, "trust_safety", '"AuditResults"',
        ['"CaseId"', '"CreatorRef"', '"TrafficDate"', '"Verdict"', '"IvtPct"', '"FlaggedViews"', '"Reason"',
         '"Revision"', '"AuditedAtLocal"', '"Auditor"'],
        _audit_rows(month_key, prefix, creators, traffic, views, spike))

    play_rows, play_ms = _sampled_events(month_key, "plays", creators, traffic)
    rng = _rng(month_key, "play_fields")
    k = len(play_rows)
    surfaces, devices, versions = ["foryou", "search", "explore", "profile"], ["android", "ios", "web"], ["1.9.4", "1.10.2"]
    surface, device, version = rng.integers(0, 4, k), rng.integers(0, 3, k), rng.integers(0, 2, k)
    watch, autoplay, viewer = rng.integers(1, 61, k), rng.random(k) < 0.3, rng.integers(0, 10**6, k)
    plays = [(f"pe-{month_key}-{i:07d}", f"v{video_ids[r]:09d}", int(creator_id[r]), f"viewer-{viewer[i]}", ms,
              int(watch[i]), int(duration[r]), bool(autoplay[i]), surfaces[surface[i]], devices[device[i]],
              versions[version[i]], "vn")
             for i, (r, ms) in enumerate(zip(play_rows.tolist(), play_ms.tolist()))]
    plays += [plays[i] for i in np.flatnonzero(rng.random(k) < 0.01).tolist()]
    rows["play_events"] = _copy(prefix, "video_analytics", "play_events",
                                ["event_id", "video_id", "creator_id", "viewer_hash", "event_ts", "watch_sec",
                                 "video_len_sec", "autoplay", "surface", "device", "app_ver", "geo_country"], plays)

    imp_rows, imp_ms = _sampled_events(month_key, "impressions", creators, traffic)
    rng = _rng(month_key, "impression_fields")
    k = len(imp_rows)
    served = (np.asarray(imp_ms).astype("datetime64[ms]") + VIETNAM_OFFSET).tolist()
    surface, slot, clicked = rng.integers(0, 4, k), rng.integers(1, 11, k), rng.random(k) < 0.1
    dwell, bucket, viewer = rng.integers(500, 9500, k), rng.integers(0, 2, k), rng.integers(0, 10**6, k)
    surface_codes = list(SURFACE_SHARE)
    events = [(f"im-{month_key}-{i:07d}", f"rq-{month_key}-{i // 3:07d}", f"V{video_ids[r]:09d}", f"viewer-{viewer[i]}",
               surface_codes[surface[i]], int(slot[i]), at, int(clicked[i]), int(dwell[i]),
               json.dumps({"name": "ranker", "version": "v1.3" if bucket[i] else "v1.2"}),
               json.dumps({"bucket": "AB"[bucket[i]]}))
              for i, (r, at) in enumerate(zip(imp_rows.tolist(), served))]
    rows["impression"] = _insert(prefix, "content_distribution", "impression",
                                 ["impressionId", "requestId", "videoId", "viewerId", "surface", "slot", "servedAt",
                                  "clicked", "dwellMs", "model", "exp"], events)

    next_creators = creators | {"tier": creators["tier"].copy()}
    next_creators["tier"][changed] = new_tier
    created_at = datetime.combine(start + timedelta(days=24), time(10))
    rows["capacity_forecast"] = _write_forecast(
        prefix, following(month_key), _forecast_impressions(following(month_key), next_creators, videos), created_at,
        _rng(following(month_key), "forecast"))

    by_segment = lambda values: {s: int(v) for s, v in zip(SEGMENTS, np.bincount(segment, weights=values, minlength=4))}
    return {
        "rows": rows,
        "creators": {s: int(v) for s, v in zip(SEGMENTS, np.bincount(_segment_at(creators, start)[creators["active"]],
                                                                       minlength=4))},
        "organic_impressions": by_segment(traffic["impressions"]),
        "impressions": by_segment(impressions),
        "organic_views": by_segment(organic_views),
        "views": by_segment(views),
        "qualified_views": int(qualified.sum()),
        "multipliers": {s: float(m) for s, m in zip(SEGMENTS, multiplier)},
        "joined": len(joiners["id"]),
    }
