"""Tests for the Ollama embedding client.

No network and no GPU: a `MockTransport` stands in for Ollama, so these tests
verify batching, validation, retry, and caching deterministically. One live
test at the end runs only when Ollama is actually reachable.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import List

import httpx
import pytest

from app.embed.ollama import EmbeddingError, OllamaEmbedder, from_env

DIM = 4


def vector_for(text: str) -> List[float]:
    """A deterministic, text-dependent vector of length DIM."""
    total = sum(ord(char) for char in text) % 1000
    return [float(len(text)), float(total), 0.5, -1.0]


class FakeOllama:
    """Records requests and answers with deterministic vectors."""

    def __init__(
        self,
        *,
        dimension: int = DIM,
        fail_first: int = 0,
        status: int = 200,
        count_offset: int = 0,
    ) -> None:
        self.dimension = dimension
        self.fail_first = fail_first
        self.status = status
        self.count_offset = count_offset
        self.batches: List[List[str]] = []
        self.calls = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/embed"
        self.calls += 1
        if self.calls <= self.fail_first:
            return httpx.Response(500, text="temporary failure")

        body = json.loads(request.content)
        texts = list(body["input"])
        self.batches.append(texts)

        vectors = [vector_for(text)[: self.dimension] for text in texts]
        if self.count_offset:
            vectors = vectors[: max(0, len(vectors) - self.count_offset)]

        return httpx.Response(200, json={"model": body["model"], "embeddings": vectors})


def make_embedder(
    fake: FakeOllama,
    *,
    cache_dir: Path | None = None,
    batch_size: int = 16,
    max_retries: int = 2,
    sleeps: List[float] | None = None,
) -> OllamaEmbedder:
    sleeps = sleeps if sleeps is not None else []
    return OllamaEmbedder(
        base_url="http://fake-ollama:11434",
        model="bge-m3",
        dimension=fake.dimension,
        cache_dir=cache_dir,
        batch_size=batch_size,
        max_retries=max_retries,
        backoff_seconds=0.0,
        client=httpx.Client(transport=httpx.MockTransport(fake)),
        sleep=sleeps.append,
    )


def test_embeds_in_order_and_sends_the_configured_model():
    fake = FakeOllama()
    embedder = make_embedder(fake)
    texts = ["نص أول", "نص ثان", "نصثالث"]

    vectors = embedder.embed_texts(texts)

    assert fake.batches == [texts]
    assert vectors == [vector_for(text) for text in texts]


def test_batches_are_split_at_batch_size():
    fake = FakeOllama()
    embedder = make_embedder(fake, batch_size=2)
    texts = [f"نص {index}" for index in range(5)]

    vectors = embedder.embed_texts(texts)

    assert [len(batch) for batch in fake.batches] == [2, 2, 1]
    assert vectors == [vector_for(text) for text in texts]


def test_duplicate_texts_are_embedded_once():
    fake = FakeOllama()
    embedder = make_embedder(fake)

    vectors = embedder.embed_texts(["مكرر", "مكرر"])

    assert fake.batches == [["مكرر"]]
    assert vectors[0] == vectors[1] == vector_for("مكرر")


def test_disk_cache_avoids_a_second_request(tmp_path: Path):
    fake = FakeOllama()
    embedder = make_embedder(fake, cache_dir=tmp_path / "cache")

    first = embedder.embed_texts(["نص محفوظ"])
    second = embedder.embed_texts(["نص محفوظ"])

    assert first == second
    assert fake.calls == 1
    cached = list((tmp_path / "cache" / "bge-m3" / "d4").rglob("*.json"))
    assert len(cached) == 1
    payload = json.loads(cached[0].read_text(encoding="utf-8"))
    assert payload["model"] == "bge-m3"
    assert payload["dimension"] == DIM
    assert payload["vector"] == first[0]


def test_cache_can_be_bypassed(tmp_path: Path):
    fake = FakeOllama()
    embedder = make_embedder(fake, cache_dir=tmp_path / "cache")

    embedder.embed_texts(["نص"], use_cache=False)
    embedder.embed_texts(["نص"], use_cache=False)

    assert fake.calls == 2


def test_corrupt_cache_entry_is_a_miss(tmp_path: Path):
    fake = FakeOllama()
    embedder = make_embedder(fake, cache_dir=tmp_path / "cache")
    key = embedder._cache_key("نص تالف")
    path = tmp_path / "cache" / "bge-m3" / "d4" / key[:2] / f"{key}.json"
    path.parent.mkdir(parents=True)
    path.write_text("{not json", encoding="utf-8")

    vector = embedder.embed_query("نص تالف")

    assert vector == vector_for("نص تالف")
    assert fake.calls == 1
    assert json.loads(path.read_text(encoding="utf-8"))["vector"] == vector


def test_wrong_dimension_is_rejected():
    fake = FakeOllama(dimension=3)
    embedder = OllamaEmbedder(
        base_url="http://fake-ollama:11434",
        model="bge-m3",
        dimension=DIM,
        client=httpx.Client(transport=httpx.MockTransport(fake)),
    )

    with pytest.raises(EmbeddingError, match="dimension 3, expected 4"):
        embedder.embed_texts(["نص"])


def test_count_mismatch_is_rejected():
    fake = FakeOllama(count_offset=1)
    embedder = make_embedder(fake)

    with pytest.raises(EmbeddingError, match="1 embeddings for 2 inputs"):
        embedder.embed_texts(["أول", "ثاني"])


def test_retryable_error_is_retried():
    fake = FakeOllama(fail_first=1)
    sleeps: List[float] = []
    embedder = make_embedder(fake, sleeps=sleeps)

    vectors = embedder.embed_texts(["نص"])

    assert vectors == [vector_for("نص")]
    assert fake.calls == 2
    assert sleeps == [0.0]


def test_non_retryable_error_fails_fast():
    fake = FakeOllama()

    def handler(request: httpx.Request) -> httpx.Response:
        fake.calls += 1
        return httpx.Response(400, text="bad request")

    embedder = OllamaEmbedder(
        base_url="http://fake-ollama:11434",
        model="bge-m3",
        dimension=DIM,
        max_retries=3,
        backoff_seconds=0.0,
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep=lambda _: None,
    )

    with pytest.raises(EmbeddingError, match="400"):
        embedder.embed_texts(["نص"])
    assert fake.calls == 1


def test_retries_are_exhausted_with_a_clear_error():
    fake = FakeOllama(fail_first=99)
    embedder = make_embedder(fake, max_retries=2)

    with pytest.raises(EmbeddingError, match="after retries"):
        embedder.embed_texts(["نص"])
    assert fake.calls == 3


def test_empty_and_non_string_inputs_are_rejected():
    embedder = make_embedder(FakeOllama())

    with pytest.raises(ValueError, match="text 1 is empty"):
        embedder.embed_texts(["نص", "   "])
    with pytest.raises(TypeError, match="not a string"):
        embedder.embed_texts([123])  # type: ignore[list-item]


def test_empty_input_returns_empty_list_without_a_request():
    fake = FakeOllama()
    embedder = make_embedder(fake)

    assert embedder.embed_texts([]) == []
    assert fake.calls == 0


def test_non_finite_values_are_rejected():
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        size = len(body["input"])
        bad = [[1.0, float("nan"), 0.5, -1.0] for _ in range(size)]
        # httpx's `json=` refuses NaN, so send raw JSON bytes; Python's
        # json.loads accepts them, which is exactly what we want to reject.
        raw = json.dumps({"model": "bge-m3", "embeddings": bad})
        return httpx.Response(
            200, content=raw.encode("utf-8"), headers={"content-type": "application/json"}
        )

    embedder = OllamaEmbedder(
        base_url="http://fake-ollama:11434",
        model="bge-m3",
        dimension=DIM,
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )

    with pytest.raises(EmbeddingError, match="non-finite"):
        embedder.embed_texts(["نص"])


def test_from_env_reads_configuration(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://ollama.local:11434/")
    monkeypatch.setenv("EMBEDDING_MODEL", "bge-m3")
    monkeypatch.setenv("EMBEDDING_DIM", "8")
    monkeypatch.setenv("EMBEDDING_CACHE_DIR", str(tmp_path))

    embedder = from_env()

    assert embedder.base_url == "http://ollama.local:11434"
    assert embedder.model == "bge-m3"
    assert embedder.dimension == 8
    assert embedder.cache_dir == tmp_path


def test_model_name_is_made_filesystem_safe(tmp_path: Path):
    embedder = OllamaEmbedder(
        base_url="http://fake-ollama:11434",
        model="bge-m3:latest",
        dimension=DIM,
        cache_dir=tmp_path,
        client=httpx.Client(transport=httpx.MockTransport(FakeOllama())),
    )
    embedder.embed_texts(["نص"], use_cache=False)

    assert (tmp_path / "bge-m3_latest" / "d4").is_dir()


# ---------------------------------------------------------------------------
# Live check: runs only when a real Ollama is listening.
# ---------------------------------------------------------------------------
def _ollama_available() -> bool:
    try:
        response = httpx.get("http://localhost:11434/api/tags", timeout=2.0)
        return response.status_code == 200
    except httpx.HTTPError:
        return False


@pytest.mark.skipif(not _ollama_available(), reason="Ollama is not running")
def test_live_bge_m3_returns_the_configured_dimension(tmp_path: Path):
    embedder = from_env(cache_dir=tmp_path)

    vector = embedder.embed_query("ما هي مدة التقادم في القانون المدني؟")

    assert len(vector) == embedder.dimension == 1024
