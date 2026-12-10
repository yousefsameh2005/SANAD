"""Retrieval for both corpora.

Dense and lexical are deliberately complementary:

- **dense** (pgvector, cosine) finds paraphrases: "مدة التقادم" matches an
  article that says "خمس عشرة سنة" without repeating the question words.
- **lexical** (BM25) finds exact surface forms: article numbers, names, dates,
  and rare legal terms. Dense embeddings can blur those.
- **hybrid** fuses the two rankings with Reciprocal Rank Fusion (RRF), which
  only needs ranks, not comparable scores.

Security invariants:

- Legal search filters by `approval_status` and `legal_source_id` **in SQL**.
- Case search validates `RetrievalAuthFilter`, then filters by organization,
  case, and authorized versions/documents **in SQL**. No row from another case
  is ever loaded into Python, so a bug downstream cannot leak it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Callable, Dict, Generic, List, Literal, Optional, Sequence, Tuple, TypeVar
from uuid import UUID

from psycopg import Connection
from rank_bm25 import BM25Okapi

from app.ingest.arabic import normalize_arabic
from app.shared.schemas.auth import RetrievalAuthFilter
from app.store.indexer import vector_literal

Mode = Literal["dense", "lexical", "hybrid"]
MODES: Tuple[Mode, ...] = ("dense", "lexical", "hybrid")

TOKEN_RE = re.compile(r"\w+", re.UNICODE)


# ---------------------------------------------------------------------------
# Results
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class LegalHit:
    chunk_id: str
    legal_source_id: str
    article_number: int
    law_name: str
    content: str
    page_number: int
    page_end: int
    score: float = 0.0
    dense_rank: Optional[int] = None
    lexical_rank: Optional[int] = None


@dataclass(frozen=True)
class CaseHit:
    chunk_id: str
    organization_id: UUID
    case_id: UUID
    document_id: UUID
    version_id: UUID
    document_type: str
    chunk_type: str
    content: str
    page_number: int
    start_char: int
    end_char: int
    bbox: Optional[Dict[str, float]]
    section_title: Optional[str]
    clause_label: Optional[str]
    document_name: Optional[str] = None
    score: float = 0.0
    dense_rank: Optional[int] = None
    lexical_rank: Optional[int] = None


T = TypeVar("T")


# ---------------------------------------------------------------------------
# Lexical (BM25)
# ---------------------------------------------------------------------------
def tokenize(text: str) -> List[str]:
    """Arabic-aware tokenizer shared by indexing and querying.

    `fix_kaf=False`: the broken-KAF repair is specific to the Civil Code PDF,
    not to case documents or user questions.
    """
    normalized = normalize_arabic(text, fix_kaf=False)
    return TOKEN_RE.findall(normalized.lower())


class LexicalIndex(Generic[T]):
    """In-memory BM25 over a pre-authorized set of documents.

    The caller must load only rows the requester may see. For case data, that
    filtering happens in SQL before this class is constructed.
    """

    def __init__(
        self,
        items: Sequence[T],
        get_text: Callable[[T], str] = lambda item: item.content,
    ) -> None:
        self._items = list(items)
        tokenized = [tokenize(get_text(item)) for item in self._items]
        self._bm25 = BM25Okapi(tokenized) if any(tokenized) else None

    def __len__(self) -> int:
        return len(self._items)

    def search(self, query: str, k: int = 10) -> List[T]:
        terms = tokenize(query)
        if not terms or self._bm25 is None:
            return []
        scores = self._bm25.get_scores(terms)
        order = sorted(
            range(len(self._items)),
            key=lambda index: (-float(scores[index]), self._items[index].chunk_id),
        )
        return [
            replace(self._items[index], score=float(scores[index]))
            for index in order[:k]
            if float(scores[index]) > 0.0
        ]


# ---------------------------------------------------------------------------
# Fusion
# ---------------------------------------------------------------------------
def reciprocal_rank_fusion(
    rankings: Sequence[Sequence[T]],
    *,
    rrf_k: int = 60,
) -> List[T]:
    """Fuse rankings by chunk id using RRF.

    RRF scores are `sum(1 / (rrf_k + rank))`. It ignores raw score scales, so a
    cosine similarity and a BM25 score never have to be calibrated.
    """
    scores: Dict[str, float] = {}
    dense_ranks: Dict[str, int] = {}
    lexical_ranks: Dict[str, int] = {}
    items: Dict[str, T] = {}

    for ranking_index, ranking in enumerate(rankings):
        for rank, item in enumerate(ranking, start=1):
            key = item.chunk_id
            items.setdefault(key, item)
            scores[key] = scores.get(key, 0.0) + 1.0 / (rrf_k + rank)
            if ranking_index == 0:
                dense_ranks[key] = rank
            elif ranking_index == 1:
                lexical_ranks[key] = rank

    ordered = sorted(scores, key=lambda key: (-scores[key], key))
    return [
        replace(
            items[key],
            score=scores[key],
            dense_rank=dense_ranks.get(key),
            lexical_rank=lexical_ranks.get(key),
        )
        for key in ordered
    ]


# ---------------------------------------------------------------------------
# SQL
# ---------------------------------------------------------------------------
LEGAL_COLUMNS = """
    chunk_id, legal_source_id, article_number, law_name, content,
    page_number, page_end
"""

CASE_COLUMNS = """
    chunk_id, organization_id, case_id, document_id, version_id,
    document_type, chunk_type, content, page_number, start_char, end_char,
    bbox, section_title, clause_label, document_name
"""


def _legal_filter(
    approved_only: bool, source_ids: Optional[Sequence[str]]
) -> Tuple[str, List[object]]:
    clauses = ["embedding IS NOT NULL"]
    params: List[object] = []
    if approved_only:
        clauses.append("approval_status = 'APPROVED'")
    if source_ids:
        clauses.append("legal_source_id = ANY(%s)")
        params.append(list(source_ids))
    return " AND ".join(clauses), params


def _legal_hit(row) -> LegalHit:
    return LegalHit(
        chunk_id=row[0],
        legal_source_id=row[1],
        article_number=row[2],
        law_name=row[3],
        content=row[4],
        page_number=row[5],
        page_end=row[6],
        score=float(row[7]) if len(row) > 7 else 0.0,
    )


def _case_hit(row) -> CaseHit:
    return CaseHit(
        chunk_id=row[0],
        organization_id=row[1],
        case_id=row[2],
        document_id=row[3],
        version_id=row[4],
        document_type=row[5],
        chunk_type=row[6],
        content=row[7],
        page_number=row[8],
        start_char=row[9],
        end_char=row[10],
        bbox=row[11],
        section_title=row[12],
        clause_label=row[13],
        document_name=row[14],
        score=float(row[15]) if len(row) > 15 else 0.0,
    )


def _widen_ann_search(conn: Connection) -> None:
    """Let HNSW look at enough candidates for filtered queries.

    pgvector applies the WHERE clause *after* the HNSW scan, which examines
    only ``hnsw.ef_search`` (default 40) candidates. A filter that matches a
    small share of the table (one statute, one case) can then return fewer
    than k rows, or none. The corpora are small, so the maximum is cheap.
    """
    conn.execute("SET hnsw.ef_search = 1000")


def dense_legal(
    conn: Connection,
    query_vector: Sequence[float],
    *,
    k: int = 10,
    approved_only: bool = True,
    source_ids: Optional[Sequence[str]] = None,
) -> List[LegalHit]:
    where, params = _legal_filter(approved_only, source_ids)
    _widen_ann_search(conn)
    literal = vector_literal(query_vector)
    rows = conn.execute(
        f"""
        SELECT {LEGAL_COLUMNS},
               1 - (embedding <=> %s::vector) AS score
        FROM legal_chunks
        WHERE {where}
        ORDER BY embedding <=> %s::vector
        LIMIT %s
        """,
        [literal, *params, literal, k],
    ).fetchall()
    return [_legal_hit(row) for row in rows]


def lexical_legal(
    conn: Connection,
    *,
    approved_only: bool = True,
    source_ids: Optional[Sequence[str]] = None,
) -> LexicalIndex[LegalHit]:
    where, params = _legal_filter(approved_only, source_ids)
    rows = conn.execute(
        f"""
        SELECT {LEGAL_COLUMNS}
        FROM legal_chunks
        WHERE {where}
        ORDER BY article_number
        """,
        params,
    ).fetchall()
    return LexicalIndex([_legal_hit(row) for row in rows])


def _case_authorization(auth: RetrievalAuthFilter) -> Tuple[UUID, UUID, list, list]:
    auth.validate_not_empty()
    if auth.case_id is None:
        raise ValueError("case retrieval requires case_id")
    return (
        auth.organization_id,
        auth.case_id,
        list(auth.authorized_version_ids),
        list(auth.authorized_document_ids),
    )


def dense_case(
    conn: Connection,
    query_vector: Sequence[float],
    auth: RetrievalAuthFilter,
    *,
    k: int = 10,
) -> List[CaseHit]:
    organization_id, case_id, version_ids, document_ids = _case_authorization(auth)
    _widen_ann_search(conn)
    literal = vector_literal(query_vector)
    rows = conn.execute(
        f"""
        SELECT {CASE_COLUMNS},
               1 - (embedding <=> %s::vector) AS score
        FROM case_chunks
        WHERE organization_id = %s
          AND case_id = %s
          AND (version_id = ANY(%s) OR document_id = ANY(%s))
          AND embedding IS NOT NULL
        ORDER BY embedding <=> %s::vector
        LIMIT %s
        """,
        [literal, organization_id, case_id, version_ids, document_ids, literal, k],
    ).fetchall()
    return [_case_hit(row) for row in rows]


def lexical_case(
    conn: Connection,
    auth: RetrievalAuthFilter,
) -> LexicalIndex[CaseHit]:
    organization_id, case_id, version_ids, document_ids = _case_authorization(auth)
    rows = conn.execute(
        f"""
        SELECT {CASE_COLUMNS}
        FROM case_chunks
        WHERE organization_id = %s
          AND case_id = %s
          AND (version_id = ANY(%s) OR document_id = ANY(%s))
        ORDER BY chunk_id
        """,
        [organization_id, case_id, version_ids, document_ids],
    ).fetchall()
    return LexicalIndex([_case_hit(row) for row in rows])


# ---------------------------------------------------------------------------
# Retrievers
# ---------------------------------------------------------------------------
class LegalRetriever:
    """Legal retrieval over approved sources (or explicit dev override)."""

    def __init__(
        self,
        conn: Connection,
        embedder,
        *,
        approved_only: bool = True,
        source_ids: Optional[Sequence[str]] = None,
    ) -> None:
        self.conn = conn
        self.embedder = embedder
        self.approved_only = approved_only
        self.source_ids = list(source_ids) if source_ids else None
        self._lexical: Optional[LexicalIndex[LegalHit]] = None

    @property
    def lexical(self) -> LexicalIndex[LegalHit]:
        if self._lexical is None:
            self._lexical = lexical_legal(
                self.conn,
                approved_only=self.approved_only,
                source_ids=self.source_ids,
            )
        return self._lexical

    def search(self, query: str, *, k: int = 10, mode: Mode = "hybrid") -> List[LegalHit]:
        if mode not in MODES:
            raise ValueError(f"mode must be one of {MODES}")
        dense_hits: List[LegalHit] = []
        if mode in ("dense", "hybrid"):
            vector = self.embedder.embed_query(query)
            dense_hits = dense_legal(
                self.conn,
                vector,
                k=k,
                approved_only=self.approved_only,
                source_ids=self.source_ids,
            )
            if mode == "dense":
                return dense_hits
        lexical_hits = self.lexical.search(query, k) if mode in ("lexical", "hybrid") else []
        if mode == "lexical":
            return lexical_hits
        return reciprocal_rank_fusion([dense_hits, lexical_hits])[:k]


class CaseRetriever:
    """Case retrieval with mandatory organization/case/version filters.

    The lexical index is cached per authorization scope. In this MVP the index
    is built per scope; a production deployment should maintain a per-case
    index and invalidate it when documents change version.
    """

    def __init__(self, conn: Connection, embedder) -> None:
        self.conn = conn
        self.embedder = embedder
        self._lexical_cache: Dict[tuple, LexicalIndex[CaseHit]] = {}

    def _scope_key(self, auth: RetrievalAuthFilter) -> tuple:
        return (
            auth.organization_id,
            auth.case_id,
            frozenset(auth.authorized_version_ids),
            frozenset(auth.authorized_document_ids),
        )

    def _lexical_for(self, auth: RetrievalAuthFilter) -> LexicalIndex[CaseHit]:
        key = self._scope_key(auth)
        if key not in self._lexical_cache:
            self._lexical_cache[key] = lexical_case(self.conn, auth)
        return self._lexical_cache[key]

    def search(
        self,
        query: str,
        auth: RetrievalAuthFilter,
        *,
        k: int = 10,
        mode: Mode = "hybrid",
    ) -> List[CaseHit]:
        if mode not in MODES:
            raise ValueError(f"mode must be one of {MODES}")
        dense_hits: List[CaseHit] = []
        if mode in ("dense", "hybrid"):
            vector = self.embedder.embed_query(query)
            dense_hits = dense_case(self.conn, vector, auth, k=k)
            if mode == "dense":
                return dense_hits
        lexical_hits = (
            self._lexical_for(auth).search(query, k)
            if mode in ("lexical", "hybrid")
            else []
        )
        if mode == "lexical":
            return lexical_hits
        return reciprocal_rank_fusion([dense_hits, lexical_hits])[:k]
