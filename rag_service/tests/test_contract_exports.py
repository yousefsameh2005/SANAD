import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from app.ingest.case_rag import CaseDocumentDeleteRequest
from app.shared.schemas import AssistantRequest, CaseRAGIngestInput, LegalRAGIngestInput

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "contracts" / "examples"


def load(name):
    return json.loads((EX / name).read_text(encoding="utf-8"))


def test_exported_files_are_up_to_date():
    done = subprocess.run([sys.executable, str(ROOT / "scripts" / "export_contracts.py"), "--check"],
                          capture_output=True, text=True, env={**os.environ, "PYTHONPATH": str(ROOT)})
    assert done.returncode == 0, done.stdout + done.stderr


@pytest.mark.parametrize("name,model", [
    ("assistant_request_legal.json", AssistantRequest),
    ("assistant_request_case.json", AssistantRequest),
    ("case_ingest_input.json", CaseRAGIngestInput),
    ("case_delete_request.json", CaseDocumentDeleteRequest),
    ("legal_ingest_input.json", LegalRAGIngestInput),
])
def test_examples_are_valid_requests(name, model):
    model.model_validate(load(name))


def test_openapi_documents_the_real_error_envelope_and_all_endpoints():
    spec = json.loads((ROOT / "contracts" / "openapi.json").read_text(encoding="utf-8"))
    assert set(spec["paths"]) == {
        "/v1/health", "/v1/assistant/query", "/v1/retrieval/legal", "/v1/retrieval/case",
        "/v1/ingest/case", "/v1/ingest/case/delete-document", "/v1/ingest/legal"}
    assert "HTTPValidationError" not in spec["components"]["schemas"]
    for path, ops in spec["paths"].items():
        if path == "/v1/health":
            continue
        responses = ops["post"]["responses"]
        assert {"200", "401", "403", "422", "500", "503"} <= set(responses), path
        assert responses["422"]["content"]["application/json"]["schema"]["$ref"].endswith("/ErrorEnvelope")
