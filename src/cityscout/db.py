"""Database connection, city config, and schema setup.

Apply the schema: uv run python -m cityscout.db
"""
import os
import tomllib
from pathlib import Path

import psycopg
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = Path(__file__).with_name("schema.sql")


def dsn():
    load_dotenv(ROOT / ".env")
    return os.environ.get("DATABASE_URL", "postgresql://cityscout:cityscout@localhost:5433/cityscout")


def connect():
    return psycopg.connect(dsn())


def load_city(slug):
    cfg = tomllib.loads((ROOT / "cities" / f"{slug}.toml").read_text(encoding="utf-8"))
    cfg["slug"] = slug
    return cfg


def apply_schema(conn):
    conn.execute(SCHEMA.read_text(encoding="utf-8"))
    conn.commit()


if __name__ == "__main__":
    with connect() as conn:
        apply_schema(conn)
    print("schema applied")
