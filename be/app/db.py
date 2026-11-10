"""Connections to the warehouse (ClickHouse) and the application database (PostgreSQL)."""
import math
import os
import re
from contextlib import contextmanager
from pathlib import Path

import clickhouse_connect
import psycopg
import pymysql
from psycopg.rows import dict_row

APP_DIR = Path(__file__).parent
SQL_DIR = APP_DIR / "sql"
APP_SQL_DIR = APP_DIR / "app_sql"
SCHEMA_DIR = Path(os.environ.get("SCHEMA_DIR", APP_DIR.parent.parent))

CH_DATABASE = os.environ.get("CH_DATABASE", "dw")


def warehouse(database: str | None = CH_DATABASE, **settings):
    return clickhouse_connect.get_client(
        host=os.environ.get("CH_HOST", "localhost"),
        port=int(os.environ.get("CH_PORT", "8123")),
        username=os.environ.get("CH_USER", "default"),
        password=os.environ.get("CH_PASSWORD", ""),
        database=database or "default",
        settings={"join_use_nulls": 0} | settings,
    )


def _pg_conninfo() -> str:
    return psycopg.conninfo.make_conninfo(
        host=os.environ.get("PG_HOST", "localhost"),
        port=os.environ.get("PG_PORT", "5432"),
        user=os.environ.get("PG_USER", "dss"),
        password=os.environ.get("PG_PASSWORD", ""),
        dbname=os.environ.get("PG_DATABASE", "dss"),
    )


@contextmanager
def app_db():
    with psycopg.connect(_pg_conninfo(), row_factory=dict_row) as conn:
        yield conn


@contextmanager
def source_pg(database: str):
    conninfo = psycopg.conninfo.make_conninfo(_pg_conninfo(), dbname=database)
    with psycopg.connect(conninfo, autocommit=True, row_factory=dict_row) as conn:
        yield conn


@contextmanager
def source_mysql(database: str | None):
    conn = pymysql.connect(
        host=os.environ.get("MYSQL_HOST", "localhost"),
        port=int(os.environ.get("MYSQL_PORT", "3306")),
        user=os.environ.get("MYSQL_USER", "root"),
        password=os.environ.get("MYSQL_PASSWORD", ""),
        database=database,
        autocommit=True,
        charset="utf8mb4",
    )
    try:
        yield conn
    finally:
        conn.close()


def statements(sql: str) -> list[str]:
    """Split a SQL file into statements; a statement ends with ';' at the end of a line."""
    parts = re.split(r";[ \t]*(?:\n|$)", sql)
    return [p.strip() for p in parts if re.sub(r"--[^\n]*", "", p).strip()]


def query_file(name: str) -> list[str]:
    """Q1 resolves to sql/Q01-<slug>.sql; any other name to app_sql/<name>.sql."""
    if re.fullmatch(r"[QX]\d+", name):
        path = next(SQL_DIR.glob(f"{name[0]}{int(name[1:]):02d}-*.sql"))
    else:
        path = APP_SQL_DIR / f"{name}.sql"
    return statements(path.read_text(encoding="utf-8"))


def _used(sql: str, params: dict) -> dict | None:
    """Only the parameters a statement references; None keeps the driver from %-formatting statements without any."""
    names = set(re.findall(r"\{(\w+):", sql))
    return {k: v for k, v in params.items() if k in names} or None


def rows(client, sql: str, params: dict) -> list[dict]:
    result = client.query(sql, parameters=_used(sql, params))
    return [{k: None if isinstance(v, float) and not math.isfinite(v) else v for k, v in zip(result.column_names, row)}
            for row in result.result_rows]


def run_query(client, name: str, params: dict) -> list[list[dict]]:
    """Run every statement of a query file; return the rows of each SELECT, [] for writes."""
    out = []
    for sql in query_file(name):
        if re.match(r"\s*(--[^\n]*\n\s*)*(INSERT|ALTER|CREATE|DROP)", sql, re.I):
            client.command(sql, parameters=_used(sql, params))
            out.append([])
        else:
            out.append(rows(client, sql, params))
    return out
