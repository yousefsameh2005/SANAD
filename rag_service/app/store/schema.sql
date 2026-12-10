-- SANAD Dual RAG storage (pgvector).
--
-- Two tables, not one table with a `corpus_type` column:
-- the authorization rules are different, and a single table makes it easy to
-- forget the case filter. Separate tables make a cross-corpus leak a query
-- that would have to name the wrong table on purpose.
--
-- `{dim}` is substituted from EMBEDDING_DIM by app/store/db.py.

CREATE EXTENSION IF NOT EXISTS vector;

-- ---------------------------------------------------------------------------
-- Legal corpus (statutes). Only APPROVED sources are queryable; approval is
-- enforced in the retrieval query, not by deleting rows.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS legal_chunks (
    chunk_id          TEXT PRIMARY KEY,
    legal_source_id   TEXT NOT NULL,
    corpus_version    TEXT NOT NULL,
    source_type       TEXT NOT NULL,
    law_name          TEXT NOT NULL,
    article_number    INTEGER NOT NULL CHECK (article_number > 0),
    content           TEXT NOT NULL CHECK (length(content) > 0),
    page_number       INTEGER NOT NULL CHECK (page_number > 0),
    page_end          INTEGER NOT NULL CHECK (page_end >= page_number),
    approval_status   TEXT NOT NULL DEFAULT 'PENDING_REVIEW'
                          CHECK (approval_status IN ('APPROVED', 'PENDING_REVIEW')),
    embedding         vector({dim}),
    embedding_model   TEXT,
    content_tsv       tsvector GENERATED ALWAYS AS
                          (to_tsvector('simple', content)) STORED,
    CONSTRAINT legal_chunks_identity
        UNIQUE (legal_source_id, corpus_version, article_number)
);

-- Existing databases created before approval_status was added. The table may
-- be empty, but this migration keeps re-running `init_db.py` safe.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM information_schema.columns
        WHERE table_schema = 'public'
          AND table_name = 'legal_chunks'
          AND column_name = 'approval_status'
    ) THEN
        ALTER TABLE legal_chunks
            ADD COLUMN approval_status TEXT NOT NULL DEFAULT 'PENDING_REVIEW';
        ALTER TABLE legal_chunks
            ADD CONSTRAINT legal_chunks_approval_status_check
            CHECK (approval_status IN ('APPROVED', 'PENDING_REVIEW'));
    END IF;
END
$$;

CREATE INDEX IF NOT EXISTS legal_chunks_embedding_idx
    ON legal_chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS legal_chunks_tsv_idx
    ON legal_chunks USING gin (content_tsv);
CREATE INDEX IF NOT EXISTS legal_chunks_source_idx
    ON legal_chunks (legal_source_id, corpus_version, approval_status);

-- ---------------------------------------------------------------------------
-- Case corpus. Every retrieval MUST filter by organization, case, and an
-- explicit authorized-version list. `case_id` alone is never authorization.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS case_chunks (
    chunk_id          TEXT PRIMARY KEY,
    organization_id   UUID NOT NULL,
    case_id           UUID NOT NULL,
    document_id       UUID NOT NULL,
    version_id        UUID NOT NULL,
    document_type     TEXT NOT NULL,
    chunk_type        TEXT NOT NULL
                          CHECK (chunk_type IN ('CLAUSE', 'SECTION', 'PAGE', 'ENTITY', 'FINDING')),
    content           TEXT NOT NULL CHECK (length(content) > 0),
    page_number       INTEGER NOT NULL CHECK (page_number > 0),
    start_char        INTEGER NOT NULL CHECK (start_char >= 0),
    end_char          INTEGER NOT NULL CHECK (end_char > start_char),
    bbox              JSONB,
    section_title     TEXT,
    clause_label      TEXT,
    embedding         vector({dim}),
    embedding_model   TEXT,
    content_tsv       tsvector GENERATED ALWAYS AS
                          (to_tsvector('simple', content)) STORED,
    document_name     TEXT
);

-- Databases created before ENTITY/FINDING chunk types existed.
ALTER TABLE case_chunks DROP CONSTRAINT IF EXISTS case_chunks_chunk_type_check;
ALTER TABLE case_chunks ADD CONSTRAINT case_chunks_chunk_type_check
    CHECK (chunk_type IN ('CLAUSE', 'SECTION', 'PAGE', 'ENTITY', 'FINDING'));

-- Databases created before document_name existed.
ALTER TABLE case_chunks ADD COLUMN IF NOT EXISTS document_name TEXT;

CREATE INDEX IF NOT EXISTS case_chunks_scope_idx
    ON case_chunks (organization_id, case_id, version_id);
CREATE INDEX IF NOT EXISTS case_chunks_embedding_idx
    ON case_chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS case_chunks_tsv_idx
    ON case_chunks USING gin (content_tsv);

-- Idempotent ingestion: a job_id that already completed returns its stored
-- result instead of indexing twice (contract section 19).
CREATE TABLE IF NOT EXISTS ingest_jobs (
    job_id      UUID PRIMARY KEY,
    kind        TEXT NOT NULL,
    status      TEXT NOT NULL,
    output      JSONB NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Append-only security audit log (SRS FR-AUDIT-01). Never holds case text, PII or secrets.
CREATE TABLE IF NOT EXISTS audit_events (
    id               UUID PRIMARY KEY,
    actor_id         UUID NOT NULL,
    organization_id  UUID NOT NULL,
    case_id          UUID,
    action           TEXT NOT NULL,
    outcome          TEXT NOT NULL,
    request_id       TEXT,
    correlation_id   UUID,
    occurred_at      TIMESTAMPTZ NOT NULL,
    metadata         JSONB NOT NULL DEFAULT '{{}}'::jsonb
);
CREATE INDEX IF NOT EXISTS audit_events_org_time_idx ON audit_events (organization_id, occurred_at);

CREATE OR REPLACE FUNCTION audit_events_append_only() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'audit_events is append-only';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS audit_events_no_change ON audit_events;
CREATE TRIGGER audit_events_no_change
    BEFORE UPDATE OR DELETE ON audit_events
    FOR EACH ROW EXECUTE FUNCTION audit_events_append_only();
