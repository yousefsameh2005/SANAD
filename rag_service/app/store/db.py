"""PostgreSQL + pgvector connection and schema bootstrap."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

import psycopg
from dotenv import load_dotenv
from psycopg import Connection

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def database_url() -> str:
    url = os.getenv("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL is not set (copy .env.example to .env)")
    return url


def embedding_dim() -> int:
    return int(os.getenv("EMBEDDING_DIM", "1024"))


def schema_sql(dim: Optional[int] = None) -> str:
    dimension = embedding_dim() if dim is None else dim
    if dimension <= 0:
        raise ValueError("embedding dimension must be positive")
    return SCHEMA_PATH.read_text(encoding="utf-8").format(dim=dimension)


def connect(timeout: float = 5.0) -> Connection:
    """Open a connection; callers own it and must close it."""
    return psycopg.connect(database_url(), connect_timeout=timeout)


def ensure_schema(conn: Connection) -> None:
    """Create the extension, tables, and indexes if they do not exist."""
    with conn.cursor() as cursor:
        cursor.execute(schema_sql())
    conn.commit()
