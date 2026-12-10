"""The Node client must interoperate with the real service (signature, token, errors)."""
import base64
import json
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")
VECTOR = json.loads((ROOT / "contracts" / "auth_signature_vector.json").read_text(encoding="utf-8"))


def test_node_signer_matches_the_python_reference():
    done = subprocess.run([NODE, "--test", str(ROOT / "clients" / "node")], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout[-2000:] + done.stderr[-1000:]


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_node_client_against_the_running_service():
    try:
        from app.store.db import connect
        connect().close()
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"database not available: {exc}")
    port = _free_port()
    env = {**os.environ, "PYTHONPATH": str(ROOT), "SANAD_SERVICE_TOKEN": "tok-test",
           "SANAD_AUTH_PUBLIC_KEY": VECTOR["public_key_base64"]}
    server = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.api.main:app", "--port", str(port)],
                              cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            try:
                if httpx.get(f"http://127.0.0.1:{port}/v1/health", timeout=10).status_code in (200, 503):
                    break
            except httpx.HTTPError:
                time.sleep(0.5)
        else:
            pytest.fail("service did not start")
        done = subprocess.run(
            [NODE, str(ROOT / "clients" / "node" / "e2e.mjs"), f"http://127.0.0.1:{port}", "tok-test",
             VECTOR["private_key_seed_base64"]], capture_output=True, text=True, timeout=120)
        assert done.returncode == 0, done.stdout + done.stderr
        assert "node e2e ok" in done.stdout
    finally:
        server.terminate()
        server.wait(timeout=10)
