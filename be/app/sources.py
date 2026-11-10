"""The six source databases: reset them from their DDL, and attach them to ClickHouse."""
import os

from .db import SCHEMA_DIR, source_mysql, source_pg, statements

SOURCES = {  # name -> (engine, database); DDL file is sources/<database>.sql
    "S1": ("postgresql", "video_analytics"),
    "S2": ("mysql", "content_distribution"),
    "S3": ("postgresql", "trust_safety"),
    "S4": ("mysql", "creator_crm"),
    "S5": ("mysql", "finance"),
    "S6": ("postgresql", "reference"),
}

SOURCES_DIR = SCHEMA_DIR / "sources"


def _ddl(database: str) -> list[str]:
    return statements((SOURCES_DIR / f"{database}.sql").read_text(encoding="utf-8"))


def _reset_pg(database: str, prefix: str) -> None:
    with source_pg("dss") as conn, conn.cursor() as cur:
        cur.execute(f"DROP DATABASE IF EXISTS {prefix}{database} WITH (FORCE)")
        cur.execute(f"CREATE DATABASE {prefix}{database}")
    with source_pg(prefix + database) as conn, conn.cursor() as cur:
        for sql in _ddl(database):
            cur.execute(sql)


def _reset_mysql(database: str, prefix: str) -> None:
    with source_mysql(None) as conn, conn.cursor() as cur:
        cur.execute(f"DROP DATABASE IF EXISTS {prefix}{database}")
        cur.execute(f"CREATE DATABASE {prefix}{database} CHARACTER SET utf8mb4")
    with source_mysql(prefix + database) as conn, conn.cursor() as cur:
        for sql in _ddl(database):
            cur.execute(sql)


def reset_sources(prefix: str = "") -> None:
    """Drop and recreate the six source databases (<prefix><database>) and apply their DDL."""
    for engine, database in SOURCES.values():
        if engine == "postgresql":
            _reset_pg(database, prefix)
        else:
            _reset_mysql(database, prefix)


def attach_sources(ch, prefix: str = "") -> None:
    """Point one ClickHouse database per source (src_<database>) at <prefix><database> through the PostgreSQL or
    MySQL engine; the ClickHouse names stay fixed so the ETL SQL can refer to them."""
    for engine, database in SOURCES.values():
        ch_database = f"src_{database}"
        ch.command(f"DROP DATABASE IF EXISTS {ch_database}")
        if engine == "postgresql":
            host, port = os.environ.get("PG_HOST", "localhost"), os.environ.get("PG_PORT", "5432")
            user, password = os.environ.get("PG_USER", "dss"), os.environ.get("PG_PASSWORD", "")
            ch.command(
                f"CREATE DATABASE {ch_database} ENGINE = PostgreSQL({{host_port:String}}, {{database:String}}, "
                "{user:String}, {password:String})",
                parameters={"host_port": f"{host}:{port}", "database": prefix + database, "user": user, "password": password},
            )
        else:
            host, port = os.environ.get("MYSQL_HOST", "localhost"), os.environ.get("MYSQL_PORT", "3306")
            user, password = os.environ.get("MYSQL_USER", "root"), os.environ.get("MYSQL_PASSWORD", "")
            ch.command(
                f"CREATE DATABASE {ch_database} ENGINE = MySQL({{host_port:String}}, {{database:String}}, "
                "{user:String}, {password:String}) "
                # DATE as Date32: the CRM writes unknown birth dates as 1900-01-01, before the range of Date.
                "SETTINGS mysql_datatypes_support_level = 'date2Date32'",
                parameters={"host_port": f"{host}:{port}", "database": prefix + database, "user": user, "password": password},
            )
