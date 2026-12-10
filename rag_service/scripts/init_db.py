"""Create the pgvector tables and indexes if they do not exist."""

from __future__ import annotations

from app.store.db import connect, ensure_schema, embedding_dim


def main() -> int:
    with connect() as conn:
        ensure_schema(conn)
    print(f"schema ready (embedding dimension: {embedding_dim()})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
