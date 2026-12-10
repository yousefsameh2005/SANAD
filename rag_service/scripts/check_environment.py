"""Phase 1 environment check for SANAD Dual RAG.

Verifies, in one run:
1. `.env` loads and required variables exist.
2. PostgreSQL is reachable and the `vector` extension is installed.
3. Ollama is reachable and the configured models are present.
4. The embedding model actually returns vectors of the expected dimension.

Usage:
    python scripts/check_environment.py
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

OK = "OK  "
FAIL = "FAIL"


def check_env_vars() -> bool:
    required = [
        "DATABASE_URL",
        "OLLAMA_BASE_URL",
        "EMBEDDING_MODEL",
        "LLM_MODEL",
        "EMBEDDING_DIM",
    ]
    missing = [key for key in required if not os.getenv(key)]
    if missing:
        print(f"[{FAIL}] missing env vars: {missing}")
        return False
    print(f"[{OK}] env vars present")
    return True


def check_database() -> bool:
    import psycopg

    url = os.environ["DATABASE_URL"]
    try:
        with psycopg.connect(url, connect_timeout=5) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT version();")
                version = cur.fetchone()[0]
                cur.execute(
                    "SELECT extversion FROM pg_extension WHERE extname = 'vector';"
                )
                row = cur.fetchone()
    except Exception as exc:  # noqa: BLE001 - we want a clear Phase 1 message
        print(f"[{FAIL}] database: {exc}")
        return False

    print(f"[{OK}] database: {version.split(',')[0]}")
    if not row:
        print(f"[{FAIL}] pgvector extension is not installed")
        return False
    print(f"[{OK}] pgvector extension: {row[0]}")
    return True


def _get_json(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=10) as response:
        return json.loads(response.read().decode("utf-8"))


def _post_json(url: str, payload: dict) -> dict:
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.loads(response.read().decode("utf-8"))


def check_ollama() -> bool:
    base = os.environ["OLLAMA_BASE_URL"].rstrip("/")
    try:
        tags = _get_json(f"{base}/api/tags")
    except (urllib.error.URLError, OSError) as exc:
        print(f"[{FAIL}] ollama not reachable at {base}: {exc}")
        return False

    installed = {model["name"] for model in tags.get("models", [])}
    print(f"[{OK}] ollama reachable ({len(installed)} models)")

    ok = True
    for key in ("EMBEDDING_MODEL", "LLM_MODEL"):
        wanted = os.environ[key]
        # Ollama appends ':latest' when the tag is omitted.
        present = wanted in installed or f"{wanted}:latest" in installed
        if present:
            print(f"[{OK}] {key}={wanted}")
        else:
            print(f"[{FAIL}] {key}={wanted} is not installed (ollama pull {wanted})")
            ok = False
    return ok


def check_embedding_dimension() -> bool:
    base = os.environ["OLLAMA_BASE_URL"].rstrip("/")
    model = os.environ["EMBEDDING_MODEL"]
    expected = int(os.environ["EMBEDDING_DIM"])
    try:
        result = _post_json(f"{base}/api/embed", {"model": model, "input": "نص تجريبي"})
    except (urllib.error.URLError, OSError) as exc:
        print(f"[{FAIL}] embedding call failed: {exc}")
        return False

    embeddings = result.get("embeddings") or []
    if not embeddings:
        print(f"[{FAIL}] embedding model returned no vectors")
        return False

    dim = len(embeddings[0])
    if dim != expected:
        print(f"[{FAIL}] embedding dim {dim} != EMBEDDING_DIM {expected}")
        return False
    print(f"[{OK}] embedding dimension = {dim}")
    return True


def main() -> int:
    print("=== SANAD Phase 1 environment check ===\n")
    checks = [check_env_vars(), check_database(), check_ollama()]
    # Only test embeddings when the model list check passed.
    if checks[-1]:
        checks.append(check_embedding_dimension())
    else:
        checks.append(False)

    print()
    if all(checks):
        print("RESULT: environment is ready.")
        return 0
    print("RESULT: environment is NOT ready (see FAIL lines above).")
    return 1


if __name__ == "__main__":
    sys.exit(main())
