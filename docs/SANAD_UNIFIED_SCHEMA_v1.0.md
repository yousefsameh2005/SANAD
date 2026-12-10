# SANAD AI — Unified Schema & Contracts v1.0

> **Status:** Release candidate — frozen for team adoption after the pre-release
> review recorded in Section 22. Only the open decisions in Section 17 remain.
> **Scope:** The whole team — Frontend, Backend, AI (Members 1–4).
> **Reference implementation (archived):** `D:\Graduation Project\archive\ai_service\app\shared\`
> **Tests:** `D:\Graduation Project\archive\ai_service\tests\schemas\` — 121 passing
> for the v1.0 AI core (Sections 4–11).
> **JSON Schema:** `D:\Graduation Project\archive\ai_service\dist\json_schema\` — 95 contracts
> for the v1.0 AI core.
> **Version:** `contract_version = "1.0"`.
>
> **Revision note (2026-12-04):** a full SRS-to-schema audit found 14 team-wide
> gaps (mostly Backend/Frontend payloads, not AI logic). They are closed in
> Sections 4.7, 5.10, 5.11, 7.2, 7.5, 11, 18–21. The changes are **additive**:
> no v1.0 field was renamed or removed, so the archived AI core remains valid.
> No version bump is needed because v1.0 was never distributed.

---

## 0) How to read this document

This is not another proposal to debate. It is the **single source of truth** for
the **shape of every payload** that crosses a team boundary.

Precedence, stated precisely so nobody over-claims:

- **SRS v2.1 wins on behavior and requirements.** If this document contradicts a
  Must requirement, the requirement wins and this document is wrong.
- **This document wins on payload shape.** If the PDF, Stage A, or FINAL disagrees
  on a field name, type, enum value, or validation rule, this document wins.
- Every deviation from Stage A / FINAL is recorded in
  `MIGRATION_STAGE_A_AND_FINAL_TO_V1.md`.

Read in this order:

1. **Sections 1–3** for the decisions, the layers, and the versioning rules.
2. **Section 4** if you write an enum or map a database column.
3. **Section 5** if you work on the Backend or design the Prisma schema.
4. **Section 6** if you work on AI (M1/M2/M3/M4) or build mocks.
5. **Sections 7–11** for the Frontend, the assistant, and security.
6. **Sections 12–17** for scenarios, tests, ownership, and ADRs.
7. **Sections 18–21** for the Backend/Frontend REST contracts, job payloads,
   rule defaults, and the SRS coverage matrix.
8. **Sections 22–24** before delivery: review log, file layout, and DoD.

> **Golden rule:** no member re-declares a contract with the same meaning. The
> archived implementation in `archive/ai_service/app/shared/` mirrors Sections
> 4–11 and may be used to generate JSON Schema and TypeScript types. Sections
> 18–21 are normative contracts to implement; they are not in that snapshot.
> If you need a new field, add it here first.

---

## 1) Executive summary and governing decisions

SANAD has **one chatbot**, but internally it routes a question to one or more
tracks:

- **Case RAG** — case documents (contracts, judgments, notices, …).
- **Legal RAG** — approved legal sources (laws, articles, corpus versions).
- **Hybrid** — both, through a controlled path, never an uncontrolled merge.

The two tracks are **fully separated** in storage, indexing, and authorization.
They meet only at:

1. The routing layer.
2. The answer-composition layer (`AnswerPart` per track).

### Governing decisions (summary)

| # | Decision | Impact |
|---|----------|--------|
| 1 | Three explicit layers: Domain / AI Transport / AI Public API | Stops mixing team schema with transport schema |
| 2 | `corpus_type` separated from `legal_document_type` | 6 document types + `UNKNOWN` instead of 2 |
| 3 | HITL order: **M2 → Review Gate → M3** | No auto-approve, no analysis before review |
| 4 | Three axes for a Finding: `severity` / `status` / `review_status` | Fixes conflating `FindingSeverity` with state |
| 5 | Case RAG receives `chunks` + `page_texts` | Practical interpretation of "No shared DB" |
| 6 | `case_id` alone is **not** authorization | Fixes `RetrievalAuthFilter.is_empty()` |
| 7 | Assistant supports `mode` + `answer_parts` + `PARTIAL` | Transparent Hybrid answers per source |
| 8 | `contract_version` on every cross-boundary payload | Reject incompatible versions |
| 9 | bbox normalized 0..1 + mandatory `offset_basis` + `highlight_status` | Precise, safe PDF.js highlighting |
| 10 | Redaction produces a new, irreversible, verified version | SRS FR-PRIV compliance |
| 11 | Deadlines are proposals until a lawyer confirms | SRS FR-TIME compliance |
| 12 | `extra="forbid"` + additive-only changes within a major | Detect integration drift early |
| 13 | `permissions` is a closed `Permission` enum, not free text | Enforce FR-SEC-02 server-side |
| 14 | Legal corpus is the only global scope (no `organization_id`) | Statutes are shared; case data never is |
| 15 | Abstention uses a canonical `AbstentionCode`, not free text | Fixed UI behavior (FR-RAG-05) |

---

## 2) The three layers

```
┌──────────────────────────────────────────────────────────────┐
│  Layer 3 — AI Public API  (Node/Backend ↔ AI)                 │
│  AssistantRequest/Response, RetrievalRequest/Response,        │
│  JobCreate/JobStatusResponse, Redaction*, Deadline*           │
│  + Team REST contracts (§18: Backend ↔ Frontend)              │
└───────────────────────────▲──────────────────────────────────┘
                            │
┌───────────────────────────┴──────────────────────────────────┐
│  Layer 2 — AI Transport  (M1 → M2 → M3 → M4)                  │
│  Member1Input/Output, Member2Input/Output,                    │
│  Member3Input/Output, Case/LegalRAGIngest*, ReviewSnapshot    │
└───────────────────────────▲──────────────────────────────────┘
                            │
┌───────────────────────────┴──────────────────────────────────┐
│  Layer 1 — Persistence / Shared Domain  (whole team)          │
│  Organization, User, Case, Document, DocumentVersion,         │
│  DocumentPage, TextBlock, DocumentChunk, Evidence,            │
│  ExtractedEntity, Finding, Citation, AuditEvent, Job          │
└──────────────────────────────────────────────────────────────┘
```

### Why the separation matters

- **Layer 1** is what gets stored in Postgres/Vector DB. The Backend owns the
  migrations, but the **shape** is defined here so every team uses the same names.
- **Layer 2** is the hand-off contract between AI members. If M2 changes a field,
  M3 must know before merge.
- **Layer 3** is what the Frontend and Backend see. Internal details such as
  `processing_run_id` or `prompt_hash` must not leak unless actually needed.

### Interpreting "No shared DB" (FINAL D-01)

It does **not** mean "no shared schema". It means:

- Each service owns its **own database instance/ownership**.
- No service reads another service's tables directly.
- Any data that must cross a boundary crosses **inside the contract** (Layer 2/3).

Therefore Case RAG **receives** `chunks`, `page_texts`, `approved_entities`, and
`approved_evidence` inside `CaseRAGIngestInput`. It never reads M1/M2 tables.

---

## 3) Versioning and compatibility rules

### 3.1 `ContractSchema`

Every cross-boundary payload inherits `ContractSchema`, so it automatically carries:

| Field | Type | Description |
|-------|------|-------------|
| `contract_version` | `str` | Defaults to `"1.0"` |
| `correlation_id` | `UUID` | Auto-generated for request tracing |

### 3.2 Change policy

| Change | Allowed within 1.x? | Action |
|--------|---------------------|--------|
| Add an **optional** field | ✅ | Add field + test |
| Add an enum value | ✅ | Add value + test |
| Add a new model | ✅ | Add to `__all__` |
| Rename a field | ❌ | New major version |
| Remove a field | ❌ | New major version |
| Change a field type | ❌ | New major version |
| Change an enum value's meaning | ❌ | New major version |
| Make an optional field required | ❌ | New major version |

### 3.3 How a receiver rejects an incompatible version

```python
if payload.contract_version.split(".")[0] != "1":
    raise ValueError("UNSUPPORTED_CONTRACT_VERSION")
```

### 3.4 `extra="forbid"`

`BaseSchema` rejects any undefined field. This is **intentional**: an extra field
means a different contract version is talking, and that must fail fast instead of
being silently ignored.

---

## 4) Canonical enums

All enums live in `app/shared/enums/statuses.py`. **Never** define a local enum
with the same meaning.

### 4.1 Documents

| Enum | Values | Notes |
|------|--------|-------|
| `CorpusType` | `CASE`, `LEGAL` | Which track owns the document |
| `LegalDocumentType` | `SALE_CONTRACT`, `LEASE_CONTRACT`, `JUDGMENT`, `OFFICIAL_NOTICE`, `POWER_OF_ATTORNEY`, `NATIONAL_ID`, `UNKNOWN` | 6 types + fallback |
| `ProcessingTier` | `TIER_1 = 1`, `TIER_2 = 2` | Tier 1: sale/lease/judgment/notice — Tier 2: POA/national ID |
| `DocumentLifecycleStatus` | `RECEIVED`, `VALIDATING`, `QUEUED`, `OCR_PROCESSING`, `EXTRACTING`, `AWAITING_REVIEW`, `VERIFIED`, `ANALYZING`, `COMPLETED`, `FAILED`, `ARCHIVED` | 11 states |
| `DocumentMetadataKind` | `LEGAL_SOURCE`, `CASE_DOCUMENT` | Discriminator |
| `IndexStatus` | `PENDING`, `INDEXED`, `STALE`, `FAILED`, `DELETED` | Indexing state |
| `HighlightStatus` | `AVAILABLE`, `BLOCK_LEVEL`, `UNAVAILABLE` | Instead of inventing a fake bbox |
| `OffsetBasis` | `BLOCK_RAW_TEXT`, `PAGE_RAW_TEXT`, `CHUNK_RAW_TEXT` | What offsets are relative to |
| `CoordinateSystem` | `NORMALIZED_TOP_LEFT` | 0..1, top-left origin |

### 4.2 Extraction and review

| Enum | Values |
|------|--------|
| `EntityType` | `PERSON_NAME`, `NATIONAL_ID`, `DATE`, `AMOUNT`, `ADDRESS`, `COURT_NAME`, `COURT_REFERENCE`, `CONTRACT_CLAUSE`, `LEGAL_REFERENCE`, `EVENT`, `OBLIGATION`, `RIGHT`, `OTHER` |
| `EntityRole` | `PARTY`, `SELLER`, `BUYER`, `LESSOR`, `LESSEE`, `LAWYER`, `JUDGE`, `WITNESS`, `NOTARY`, `COURT`, `UNKNOWN` |
| `EntityValueType` | `TEXT`, `PERSON`, `DATE`, `MONEY`, `ID`, `ADDRESS`, `CLAUSE`, `REFERENCE`, `NUMBER`, `BOOLEAN` |
| `ReviewStatus` | `PENDING`, `PRELIMINARY_ACCEPTED`, `LAWYER_VERIFIED`, `REJECTED` |
| `FactState` | `EXTRACTED`, `VERIFICATION_COMPLETED`, `REVIEW_REQUIRED`, `APPROVED`, `CORRECTED`, `REJECTED`, `STALE` |
| `ApprovalAction` | `APPROVED`, `CORRECTED`, `REJECTED` |

> **Critical separation:** `entity_type` = **what the value is** (date/amount/name),
> `field_key` = **which legal field** (`seller_name`, `contract_date`), `role` =
> **the party's role**. Mixing these three axes was the root of the old schema's
> ambiguity.

### 4.3 Findings

| Enum | Values | Meaning |
|------|--------|---------|
| `FindingType` | `DATE_CONFLICT`, `NAME_MISMATCH`, `ID_DISCREPANCY`, `AMOUNT_CONFLICT`, `MISSING_CLAUSE`, `CONTRADICTORY_STATEMENT`, `MISSING_INFORMATION`, `SUSPICIOUS_INCONSISTENCY`, `OTHER` | Conflict type |
| `FindingSeverity` | `HIGH`, `MEDIUM`, `LOW` | **Impact only** |
| `FindingStatus` | `ACTIVE`, `STALE`, `RESOLVED`, `DISMISSED` | Lifecycle state |
| `FindingReviewStatus` | `UNREVIEWED`, `CONFIRMED`, `DISMISSED`, `FOLLOW_UP` | Reviewer decision |

> **Common mistake to stop:** `FindingSeverity` is not a review status. Never use
> `severity="CONFIRMED"`.
>
> **Two kinds of dismissal, on purpose:**
> `status=DISMISSED` means the finding was invalidated by a data change or a new
> analysis run. `review_status=DISMISSED` means a human reviewer decided the
> finding is not a real issue. They are independent; a reviewer dismissal keeps
> `status=RESOLVED`, while a stale invalidation keeps `review_status` unchanged.

### 4.4 RAG and assistant

| Enum | Values |
|------|--------|
| `RagType` | `LEGAL`, `CASE` |
| `RetrievalPolicy` | `AUTHORIZED_ONLY`, `APPROVED_SOURCES_ONLY` |
| `RouterOutcome` | `LEGAL`, `CASE`, `MIXED`, `CLARIFICATION_REQUIRED`, `UNSUPPORTED` |
| `AssistantMode` | `AUTO`, `CASE`, `LEGAL`, `HYBRID` |
| `AnswerStatus` | `ANSWERED`, `PARTIAL`, `ABSTAINED`, `INSUFFICIENT_EVIDENCE`, `FAILED` |
| `AnswerPartStatus` | `ANSWERED`, `ABSTAINED`, `INSUFFICIENT_EVIDENCE`, `FAILED` |

### 4.5 Identity and jobs

| Enum | Values |
|------|--------|
| `PlatformRole` | `USER`, `PLATFORM_ADMIN` |
| `FirmRole` | `FIRM_ADMIN`, `LAWYER`, `ASSISTANT` |
| `CaseRole` | `OWNER`, `LAWYER`, `ASSISTANT`, `VIEWER` |
| `MembershipStatus` | `INVITED`, `ACTIVE`, `DISABLED` |
| `InvitationStatus` | `PENDING`, `ACCEPTED`, `EXPIRED`, `REVOKED` |
| `CaseStatus` | `ACTIVE`, `ARCHIVED` |
| `OrganizationStatus` | `ACTIVE`, `SUSPENDED`, `ARCHIVED` |
| `JobType` | `DOCUMENT_PROCESSING`, `LEGAL_EXTRACTION`, `CONSISTENCY_ANALYSIS`, `LEGAL_RAG_INGESTION`, `CASE_RAG_INGESTION`, `FACT_UPDATE`, `REDACTION`, `DEADLINE_EXTRACTION`, `REINDEX` |
| `JobStatus` | `QUEUED`, `PROCESSING`, `RETRYING`, `COMPLETED`, `FAILED`, `CANCELLED` |
| `ProcessingStatus` | `PENDING`, `IN_PROGRESS`, `COMPLETED`, `FAILED`, `REVIEW_REQUIRED`, `CANCELLED` |

`CaseStatus` matches SRS §15 (`ACTIVE`/`ARCHIVED`); closing a case is an archive,
not a third state.

### 4.6 Privacy, deadlines, and audit

| Enum | Values |
|------|--------|
| `RedactionCategory` | `NATIONAL_ID`, `PHONE_NUMBER`, `ADDRESS`, `EMAIL`, `BANK_ACCOUNT`, `PASSPORT`, `OTHER` |
| `RedactionVerificationStatus` | `PENDING`, `PASSED`, `FAILED` |
| `DeadlineVerificationStatus` | `PROPOSED`, `NEEDS_REVIEW`, `LAWYER_VERIFIED`, `REJECTED` |
| `DeadlineAction` | `CONFIRM`, `CORRECT`, `REJECT` |
| `AuditAction` | `LOGIN`, `LOGOUT`, `CASE_CREATE`, `CASE_UPDATE`, `CASE_ARCHIVE`, `DOCUMENT_UPLOAD`, `DOCUMENT_VIEW`, `DOCUMENT_DOWNLOAD`, `DOCUMENT_ARCHIVE`, `ENTITY_APPROVE`, `ENTITY_EDIT`, `FINDING_VIEW`, `ANALYSIS_RUN`, `CHAT_QUERY`, `REDACTION_GENERATE`, `DEADLINE_CONFIRM`, `DEADLINE_REJECT`, `MEMBER_INVITE`, `INVITATION_CREATE`, `INVITATION_REVOKE`, `MEMBER_REMOVE`, `ROLE_CHANGE`, `RETENTION_DELETE`, `EXPORT`, `ACCESS_DENIED` |
| `AuditOutcome` | `SUCCESS`, `DENIED`, `FAILURE` |
| `ConversationRole` | `USER`, `ASSISTANT`, `SYSTEM` |

### 4.7 Team-wide enums added in the pre-release review

These close gaps where the old document left a field as free text or reused an
enum for the wrong purpose.

| Enum | Values | Why it exists |
|------|--------|---------------|
| `ReviewLevel` | `PRELIMINARY_ACCEPTED`, `LAWYER_VERIFIED` | A **level**, not a status. `ReviewSnapshot.required_review_level` must use this, never `ReviewStatus` (which allows `PENDING`/`REJECTED`). |
| `Permission` | `CASE_VIEW`, `CASE_EDIT`, `CASE_ARCHIVE`, `CASE_ASSIGN`, `DOCUMENT_UPLOAD`, `DOCUMENT_VIEW`, `DOCUMENT_DOWNLOAD`, `ENTITY_REVIEW_PRELIMINARY`, `ENTITY_REVIEW_FINAL`, `ANALYSIS_RUN`, `CHAT_QUERY`, `REDACTION_GENERATE`, `EXPORT` | Closed set for FR-SEC-02. `permissions` is `List[Permission]`, never `List[str]`. |
| `FileFormat` | `PDF`, `PNG`, `JPG`, `JPEG` | FR-DOC-01 allowed formats; anything else is rejected. |
| `AbstentionCode` | `NOT_IN_CASE_DOCUMENTS`, `NO_LEGAL_SOURCE`, `LOW_CONFIDENCE`, `CROSS_CASE_REQUEST`, `OUT_OF_SCOPE`, `PROMPT_INJECTION_BLOCKED`, `PARTIAL_TRACK_FAILURE`, `PROCESSING_FAILED` | FR-RAG-05 / FR-RAG-08. The code is the contract; the UI localizes the message. |
| `AnswerSegmentKind` | `GENERATED`, `QUOTED` | FR-RAG-08: the UI must distinguish explanation from quoted source. |
| `LegalSourceType` | `CIVIL_CODE`, `CONSTITUTION`, `OTHER_STATUTE` | FR-RAG-01; drives the legal corpus index. |
| `NameMatchAlgorithm` | `EXACT`, `NORMALIZED_EXACT`, `JARO_WINKLER`, `LEVENSHTEIN` | FR-CONS-01 traceability (AT-04). |
| `RetentionAction` | `ARCHIVE`, `SOFT_DELETE`, `HARD_DELETE` | FR-DOC-06 / NFR-RET-01. No numeric period is invented. |
| `NotificationType` | `DEADLINE_DUE`, `DEADLINE_CHANGED`, `JOB_FAILED`, `REVIEW_REQUIRED`, `INVITATION_RECEIVED`, `ACCESS_REVOKED` | Flow 8 deadline alerts and async failures. |
| `ExportFormat` | `PDF`, `DOCX`, `JSON` | NFR-RET-01 export. |

---

## 5) Shared domain model (Layer 1)

### 5.1 Identity and multi-tenancy

SRS v2.1 moved ownership from individual users to organizations. The model is:

```
Organization 1───* OrganizationMember *───1 User
Organization 1───* Case 1───* CaseMember *───1 OrganizationMember
Case 1───* Document
```

| Model | Key fields | Constraints |
|-------|------------|-------------|
| `Organization` | `id`, `name`, `status`, `created_by`, `created_at` | `status ∈ OrganizationStatus`; no case is unowned |
| `User` | `full_name`, `email`, `phone`, `syndicate_id?`, `platform_role` | Valid email (unique), Egyptian phone `01[0125]xxxxxxxx`, syndicate 6–8 digits. `password_hash` never appears in any contract. |
| `OrganizationMember` | `organization_id`, `user_id`, `firm_role`, `status`, `joined_at`, `disabled_at?` | One active organization per non-platform user (MVP) |
| `OrganizationInvitation` | `organization_id`, `email`, `role`, `token_hash`, `status`, `invited_by`, `expires_at`, `accepted_at?`, `revoked_at?` | Single-use; expired/revoked invitations fail (FR-ORG-02) |
| `Case` | `organization_id`, `created_by`, `title`, `court_ref_number`, `status`, `created_at`, `updated_at`, `archived_at?` | `status ∈ {ACTIVE, ARCHIVED}` |
| `CaseMember` | `case_id`, `member_id`, `case_role`, `status`, `assigned_by`, `assigned_at`, `revoked_at?` | Explicit grant only; no blanket lawyer access |

**Security rule:** a client-supplied role is **never trusted**. The Backend
resolves the role from `OrganizationMember` + `CaseMember` server-side and emits
the resulting `Permission` list inside the signed `AuthContext`.

**Permission matrix (FR-SEC-02, SRS §12.1)**

| Operation | Required `Permission` | Firm Admin | Lawyer | Assistant | Platform Admin |
|-----------|----------------------|------------|--------|-----------|----------------|
| View case | `CASE_VIEW` | if assigned | if assigned | if assigned | never |
| Edit case | `CASE_EDIT` | if assigned | if assigned | no | never |
| Archive case | `CASE_ARCHIVE` | if assigned | if assigned | no | never |
| Assign members | `CASE_ASSIGN` | yes | as delegated | no | never |
| Upload document | `DOCUMENT_UPLOAD` | if assigned | if assigned | if assigned | never |
| View / download | `DOCUMENT_VIEW` / `DOCUMENT_DOWNLOAD` | if assigned | if assigned | if assigned | never |
| Preliminary review | `ENTITY_REVIEW_PRELIMINARY` | if assigned | if assigned | if assigned | never |
| Final review | `ENTITY_REVIEW_FINAL` | if assigned | if assigned | **no** | never |
| Run analysis | `ANALYSIS_RUN` | if assigned | if assigned | no | never |
| Chat | `CHAT_QUERY` | if assigned | if assigned | if assigned | never |
| Redaction | `REDACTION_GENERATE` | if assigned | if assigned | if assigned | never |
| Export | `EXPORT` | if assigned | if assigned | no | never |

> "As delegated" and "if assigned" are resolved server-side. An assistant's
> preliminary acceptance never satisfies `ReviewLevel.LAWYER_VERIFIED`.

### 5.2 Documents and versions

| Model | Key fields |
|-------|------------|
| `Document` | `organization_id?`, `case_id?`, `corpus_type`, `legal_document_type?`, `classification_confidence?`, `processing_tier?`, `file_name`, `file_format` (`FileFormat`), `metadata`, `lifecycle_status`, `current_version_id?`, `created_at`, `archived_at?` |
| `DocumentVersion` | `document_id`, `version_number`, `content_hash` (SHA-256), `page_count`, `processing_status`, `processing_error?`, `processing_attempt`, `is_current`, `pipeline_version?`, `created_at` |
| `DocumentPage` | `version_id`, `document_id`, `page_number`, `width`, `height`, `text`, `raw_text`, `language`, `quality_score?`, `requires_ocr` |
| `TextBlock` | `page_id`, `version_id`, `document_id`, `block_id`, `text`, `raw_text`, `confidence`, `bbox?`, `reading_order`, `start_char?`, `end_char?`, `offset_basis` |
| `DocumentChunk` | `version_id`, `document_id`, `chunk_index`, `content`, `token_count`, `page_start`, `page_end`, `start_char_offset`, `end_char_offset`, `offset_basis`, `block_ids`, `metadata`, `index_status`, `embedding_model?` |

**`Document` constraints:**

- `corpus_type=CASE` ⇒ `organization_id` and `case_id` are required.
- `corpus_type=LEGAL` ⇒ `organization_id` and `case_id` are **forbidden**.
  The statute corpus is the one intentionally global scope (governing decision
  14). It is read-only, approval-gated, and never mixed with case retrieval.
- If `legal_document_type` is set ⇒ `classification_confidence` is required.
- `file_format` must be one of `FileFormat`; anything else is rejected with
  `FILE_TYPE_NOT_ALLOWED` before the file reaches storage.

**`UploadPolicy` (FR-DOC-01 / FR-DOC-02):**

| Rule | Value |
|------|-------|
| Max size per file | 50 MB (`52_428_800` bytes) |
| Allowed formats | `.pdf`, `.png`, `.jpg`, `.jpeg` |
| Empty file | rejected (`EMPTY_UPLOAD`) |
| Duplicate content in the same case | rejected (`DUPLICATE_DOCUMENT`) unless `allow_duplicate=true` |
| Original file | immutable; never overwritten (FR-DOC-03) |
| Checksum | SHA-256 stored on `DocumentVersion.content_hash` |

**`DocumentMetadata`** is a single object with a `kind` discriminator:

- `LEGAL_SOURCE` requires: `law_name`, `law_number`, `law_year`, `corpus_version`, `source_reference`.
- `CASE_DOCUMENT` requires: `original_file_name`, `file_format`, `file_size_bytes`,
  `page_count`, `uploader_user_id`, `mime_type`, `checksum_sha256` (64 hex).

Why one object instead of a union? So JSON Schema / OpenAPI generation is
deterministic for the Backend and Frontend.

### 5.3 bbox and highlighting

```python
class BBox(BaseSchema):
    x: float       # 0..1
    y: float       # 0..1
    width: float   # > 0
    height: float  # > 0
    coordinate_system: CoordinateSystem = NORMALIZED_TOP_LEFT
```

- `x + width <= 1` and `y + height <= 1`.
- Origin is **top-left**, values are **normalized** (not pixels).
- `HighlightStatus.AVAILABLE` requires `bbox` or `text_span`.
- `HighlightStatus.BLOCK_LEVEL` requires `block_id`.
- `OffsetBasis.CHUNK_RAW_TEXT` requires `chunk_id`.

The Frontend can open PDF.js and highlight exactly. If it cannot, it says
`UNAVAILABLE` instead of drawing a wrong box.

### 5.4 Evidence

```python
SourceLocation(
    document_id, version_id, page_number,
    block_id?, chunk_id?, text_span?, bbox?,
    highlight_status
)

ExtractionProvenance(
    extractor_module, extractor_version, processing_run_id?,
    model_used?, prompt_hash?, confidence_score?,
    processing_duration_ms, processed_at
)

Evidence(
    evidence_type, source_location, extraction_provenance,
    associated_entity_id?, associated_finding_id?, associated_chat_message_id?
)
```

**SRS rule:** every entity, finding, or cited answer must be traceable to
`document + version + page + (bbox | text_span) + processing_run`.

### 5.5 Entities and human review

```python
ExtractedEntity(
    organization_id, case_id?, document_id, version_id, processing_run_id,
    field_key, entity_type, role?, value_type,
    value, raw_value, normalized_value?, date_precision?,
    confidence, review_status, state,
    evidence_references,   # required, at least one
    page_number, bbox?, extraction_provenance?, metadata
)
```

**Constraints:**

- `value_type=DATE` ⇒ `date_precision ∈ {DAY, MONTH, YEAR}` is required.
- `state ∈ {APPROVED, CORRECTED}` ⇒ `review_status != PENDING`.
- `state=REVIEW_REQUIRED` ⇒ `review_status=PENDING`.
- `evidence_references` must contain at least one item.

`EntityReview` records every change: old/new value, old/new normalized value,
actor, and reason.

### 5.6 Findings

```python
Finding(
    organization_id, case_id, analysis_run_id,
    finding_type, severity, title, description,
    status, review_status,
    confidence, rule_id, rule_version,
    affected_entity_ids, evidence_references,
    resolution_notes?, reviewed_by?, reviewed_at?, metadata
)
```

**Constraints:**

- `case_id` and `analysis_run_id` are required (missing in FINAL).
- `rule_id` and `rule_version` are required (rule traceability).
- `evidence_references` must contain at least one item.
- `review_status ∈ {CONFIRMED, DISMISSED}` ⇒ `reviewed_by` and `reviewed_at` required.

`AnalysisRun` represents a consistency-engine run: `rules_version`,
`input_snapshot_hash`, `started_at`, `completed_at`.

### 5.7 Citations

| Model | Use | Key fields |
|-------|-----|------------|
| `LegalCitation` | Legal article | `legal_source_id`, `source_type`, `law_name`, `law_number`, `law_year`, `article_number`, `corpus_version`, `quoted_text`, `source_reference`, `official_source_url?`, `gazette_page_number?`, `offline_available`, `chunk_reference`, `relevance_score` |
| `CaseCitation` | Case document | `document_id`, `version_id`, `page_number`, `source_location`, `chunk_reference`, `quoted_text`, `highlight_status` |
| `CitationResolution` | Aggregate | `legal_citations`, `case_citations`, `unresolved_claims`, `citation_coverage_ratio` |
| `CitationVerificationResult` | Verification | `verified`, `match_type ∈ {exact,fuzzy,not_found}`, `source_quoted_text` |

`CaseCitation` rejects any mismatch between the citation's `document_id/version_id`
and its `source_location` / `chunk_reference`.

**FR-RAG-02 (Open in Official PDF):** `LegalCitation` must carry enough to open
the official gazette at the right place: `official_source_url`,
`gazette_page_number`, and `offline_available`. When the deployment is offline
(NFR-PRIV-01), `offline_available=false` and the UI shows the local article text
instead of a dead external link. A citation without a resolvable
`legal_source_id` + `article_number` is rejected (`CITATION_UNRESOLVED`).

### 5.8 Jobs

```python
JobCreate(
    job_type, organization_id, case_id?, payload,
    priority 0..10, idempotency_key?, auth_context?,
    timeout_seconds, max_retries
)
```

`Job` / `JobStatusResponse` carry `status`, `progress 0..1`, `current_step`,
`result`, `error`, `retry_count`, `max_retries`, `started_at`, `completed_at`.

**Rule:** every job carries an `idempotency_key` (at least for retryable work) so
a retry does not create a duplicate document/index.

### 5.9 Audit

`AuditEvent` is append-only:

```python
AuditEvent(
    actor_id, organization_id, case_id?, action, outcome,
    request_id?, correlation_id?, timestamp, metadata
)
```

**Never** store raw case text, PII, or secrets in `metadata`.

### 5.10 Parties registry (FR-EXT-02, SRS §15)

SRS requires Tier-2 identity documents to populate a unified Parties Directory.
Without a contract, every member would invent a different shape.

```python
Party(
    organization_id, case_id,
    canonical_name, normalized_name,
    national_id?, role,                      # EntityRole
    source_entity_ids,                       # at least one
    source_document_ids,                     # at least one
    match_confidence, review_status,
    metadata
)
```

**Constraints:**

- `source_entity_ids` and `source_document_ids` each contain at least one item.
- `national_id` is optional but, when present, must be a valid 14-digit Egyptian
  national ID.
- `normalized_name` follows the Arabic normalization in Section 20.2.
- A party is **per case**, never global. The same human in two cases is two
  `Party` rows linked only by the backend if policy allows it.
- `canonical_name` changes are audited (`PARTY_UPDATE`) and mark dependent
  findings `STALE` exactly like an entity correction.

### 5.11 Legal corpus (FR-RAG-01)

The statute side is **not** a case document. It has its own source and article
contracts so that a citation can always resolve to an article, a corpus version,
and an official location.

```python
LegalSource(
    legal_source_id, law_name, law_number, law_year,
    source_type,                    # LegalSourceType
    jurisdiction, corpus_version,
    approval_status,                # APPROVED | PENDING_REVIEW
    official_gazette_number?, official_gazette_date?,
    effective_date?, amendment_info?, source_url?,
    offline_available, checksum_sha256
)

LegalArticle(
    legal_source_id, corpus_version, article_number,
    article_text, page_number, bbox?,
    chunk_ids, embedding_model?
)
```

**Constraints:**

- `(legal_source_id, corpus_version, article_number)` is unique.
- Only `approval_status=APPROVED` sources are retrievable
  (`RetrievalPolicy.APPROVED_SOURCES_ONLY`).
- `LegalCitation.legal_source_id` + `article_number` must resolve to an existing
  `LegalArticle`; otherwise `CITATION_UNRESOLVED`.
- A new `corpus_version` never mutates an old one; old citations keep resolving
  to the version they quoted.
- `checksum_sha256` is required so the local mirrored corpus is verifiable
  offline (NFR-PRIV-01).

---

## 6) AI transport contracts (Layer 2)

Every transport contract inherits `ContractSchema`, so it carries
`contract_version` and `correlation_id`.

### 6.1 Member 1 — Document Intelligence

**Input:** a file reference, never a binary inside JSON.

```python
Member1Input(
    document_id, document_version_id, organization_id, case_id?,
    processing_run_id, file_reference, original_filename?,
    expected_document_type?
)
```

**Output:**

```python
Member1Output(
    document_id, version_id, processing_run_id,
    document_type,               # required
    classification_confidence,   # required
    processing_tier,             # required
    pages, extracted_text, page_texts, chunks,
    metadata, processing_status, warnings,
    page_count, character_count, token_count,
    ocr_engine?, pipeline_version?, quality_score?, requires_ocr
)
```

**Constraints:**

- `processing_status=COMPLETED` ⇒ `pages` is non-empty.
- `page_count == len(pages)`.
- If `page_texts` is present ⇒ same length as `pages`.

`PageOutput` carries `page_width`, `page_height`, `text`, `blocks`, `quality_score`,
`requires_ocr`. `TextBlockOutput` carries `block_id`, `text`, `raw_text`,
`confidence`, `bbox?`, `reading_order`, `start_char?`, `end_char?`, `offset_basis`.

> **P0 fix:** FINAL omitted `document_type`, `classification_confidence`, and
> `processing_tier` from M1 output, which broke M2/M3 entirely.

### 6.2 Member 2 — Legal Extraction

```python
Member2Input(
    organization_id, case_id?, document_id, version_id,
    processing_run_id, document_type, pages
)

Member2Output(
    document_id, version_id, processing_run_id, document_type,
    entities, evidence, processing_status, warnings,
    extraction_summary, processing_duration_ms
)
```

**Link constraints:**

- Every `entity.document_id/version_id` must match the output.
- Every `entity.evidence_references[].evidence_id` must exist in `evidence`.
- Every `evidence.source_location.document_id/version_id` must match the output.

> In other words, M2 cannot return an entity without evidence, or with evidence
> from another document.

### 6.3 Review Gate, then Member 3 — Consistency Engine

**Mandatory order:**

```
M2 Output ──▶ Human Review (FactApproval) ──▶ ReviewSnapshot ──▶ M3
```

**Never** run M3 on `PENDING` data. **Never** auto-approve when there are no
findings. **Never** auto-reject.

```python
ReviewSnapshot(
    case_id, analysis_run_id,
    required_review_level,      # ReviewLevel: PRELIMINARY_ACCEPTED | LAWYER_VERIFIED
    verified_entity_ids, snapshot_version, created_at, created_by?
)

Member3Input(
    organization_id, case_id, analysis_run_id,
    documents,                  # CaseDocumentSnapshot[]
    review_snapshot, rules_version?
)

Member3Output(
    organization_id, case_id, analysis_run_id,
    status, findings, rules_version,
    verified_entity_ids, flagged_entity_ids,
    summary, processing_duration_ms
)
```

**`Member3Input` constraints:**

- `review_snapshot.case_id == input.case_id`.
- `review_snapshot.analysis_run_id == input.analysis_run_id`.
- `review_snapshot.required_review_level` is a `ReviewLevel`, so `PENDING` and
  `REJECTED` are unrepresentable by construction.
- Any entity whose `review_status=PENDING` or `state=REJECTED` ⇒ reject.
- If `required_review_level=LAWYER_VERIFIED` ⇒ every entity must be `LAWYER_VERIFIED`.
- If `required_review_level=PRELIMINARY_ACCEPTED` ⇒ every entity must be at least
  `PRELIMINARY_ACCEPTED`; a `PENDING` entity is still rejected.
- If `verified_entity_ids` is non-empty ⇒ every entity must be in it.

**`Member3Output` constraint:** every finding's `case_id` and `analysis_run_id`
must match the output.

### 6.4 Member 4 — Dual RAG

#### Legal RAG ingest

```python
LegalRAGIngestInput(
    job_id, source_file_reference,     # storage reference, never a local path
    law_name, law_number, law_year, corpus_version, source_reference,
    approval_status,             # APPROVED | PENDING_REVIEW
    official_gazette_number?, official_gazette_date?,
    effective_date?, amendment_info?, source_url?, requested_by?
)

LegalRAGIngestOutput(
    legal_document_id, version_id, chunk_count, article_count,
    processing_status, processing_duration_ms
)
```

Legal ingest is a **platform-level** operation: no `organization_id`, and only a
`PLATFORM_ADMIN` may approve a source. `PENDING_REVIEW` sources are ingested but
not retrievable.

#### Case RAG ingest — the core fix

```python
CaseRAGIngestInput(
    job_id, organization_id, case_id,
    chunks,                      # required, at least one
    page_texts,                  # required, at least one
    approved_entities,
    approved_parties,            # Parties registry, §5.10
    approved_evidence,
    verified_findings,
    authorized_document_versions,
    auth_context
)
```

**Why `chunks` + `page_texts`?**
Building a vector index needs the actual text plus metadata. Entities and findings
alone are not enough. This is the practical interpretation of "No shared DB": the
data crosses inside the contract.

**Constraints:**

- `auth_context.organization_id == organization_id`.
- `auth_context.case_id == case_id`.
- `auth_context.case_membership_verified == True`.
- `authorized_document_versions ⊆ auth_context.authorized_document_versions`.
- Every chunk/page/entity/evidence must belong to an authorized version.
- `approved_entities` must have `state ∈ {APPROVED, CORRECTED}` and a non-PENDING `review_status`.
- `approved_parties` must be `review_status != PENDING` and belong to this `case_id`.
- `verified_findings` must not be `STALE`.

#### Retrieval

```python
RetrievalRequest(
    query, auth_filter,
    top_k 1..50, min_relevance_score 0..1,
    enable_rerank, rag_type, filters
)

RetrievalResponse(
    query, citations, retrieval_metadata,
    abstention, abstention_reason?, processing_duration_ms
)
```

`RetrievalRequest` rejects any empty `auth_filter` via `validate_not_empty()`.

---

## 7) AI public API — the assistant (Layer 3)

### 7.1 Request

```python
AssistantRequest(
    organization_id, user_id, case_id?, conversation_id?,
    question, mode,              # AUTO | CASE | LEGAL | HYBRID
    auth_context, retrieval_policy, current_versions_only,
    top_k, min_relevance_score
)
```

**Constraints:**

- `auth_context.organization_id/user_id` must match the request.
- `mode ∈ {CASE, HYBRID}` ⇒ `case_id` is required.
- `mode=LEGAL` ⇒ `case_id` is forbidden.
- Any `case_id` ⇒ `case_membership_verified=True` and matching `auth_context.case_id`.

### 7.2 Response — parts, not one opaque string

```python
AssistantResponse(
    conversation_id, message_id, answer, status,
    answer_parts,                # at least one
    rag_used, citations, retrieval_metadata,
    routing_metadata, abstention_code?, abstention_reason?,
    model_info, created_at
)

AnswerSegment(
    kind,                        # AnswerSegmentKind: GENERATED | QUOTED
    text,
    citation_index?              # index into AnswerPart.citations
)

AnswerPart(
    source_scope,                # RagType
    answer, status,
    segments,                    # ordered; at least one
    citations, confidence?,
    retrieval_metadata?, abstention_code?, abstention_reason?
)
```

**Why `answer_parts`?**
In a Hybrid question, the legal part and the case part differ in source,
confidence, and citations. Merging them into one string hides from the client who
said what.

**Why `segments`?**
SRS FR-RAG-08 requires the UI to distinguish the generated explanation from the
quoted source. `kind=QUOTED` must point at a citation; `kind=GENERATED` must never
be rendered as a quotation.

**`AnswerPart` constraints:**

- `ANSWERED` ⇒ at least one citation.
- `ANSWERED` ⇒ at least one `GENERATED` segment and at least one `QUOTED`
  segment whenever the answer makes a factual claim.
- `QUOTED` ⇒ `citation_index` is present and valid.
- `ABSTAINED` / `INSUFFICIENT_EVIDENCE` ⇒ `abstention_code` and `abstention_reason`.
- `PARTIAL_TRACK_FAILURE` is only valid for a non-`ANSWERED` part in a `PARTIAL`
  response.

**`AssistantResponse` constraints:**

| `status` | Condition |
|----------|-----------|
| `ANSWERED` | At least one `ANSWERED` part |
| `PARTIAL` | One `ANSWERED` part + one non-`ANSWERED` part |
| `ABSTAINED` / `INSUFFICIENT_EVIDENCE` | No `ANSWERED` part + `abstention_reason` |
| `FAILED` | `abstention_reason` (the failure reason) |

### 7.3 Routing

```python
RoutingMetadata(
    outcome,                     # LEGAL | CASE | MIXED | CLARIFICATION_REQUIRED | UNSUPPORTED
    confidence,
    legal_keywords_matched, case_keywords_matched,
    selected_rags, reasoning
)
```

- `CLARIFICATION_REQUIRED` ⇒ no RAG; ask a clarifying question.
- `UNSUPPORTED` ⇒ polite refusal, no fabrication.
- `MIXED` ⇒ `selected_rags = [LEGAL, CASE]` and the answer is separate parts.

### 7.4 Conversations

`Conversation`, `ConversationMessage`, and `AssistantMessage` store the same
`answer_parts` and `routing_metadata` structure so history replays with the same
fidelity.

### 7.5 Canonical abstention messages (FR-RAG-05)

The contract is the **code**; the UI owns the final localized string. These are
the canonical English texts so every member returns the same behavior.

| `AbstentionCode` | Canonical message |
|------------------|-------------------|
| `NOT_IN_CASE_DOCUMENTS` | "Information not mentioned in uploaded case documents." |
| `NO_LEGAL_SOURCE` | "No approved legal source covers this question." |
| `LOW_CONFIDENCE` | "The available sources are not strong enough to answer reliably." |
| `CROSS_CASE_REQUEST` | "This question refers to a case you are not authorized to access." |
| `OUT_OF_SCOPE` | "This question is outside the supported legal scope." |
| `PROMPT_INJECTION_BLOCKED` | "The request could not be processed safely." |
| `PARTIAL_TRACK_FAILURE` | "One source track is temporarily unavailable; the answer covers the remaining source only." |
| `PROCESSING_FAILED` | "The answer could not be generated. Please retry." |

**Rule:** never return an empty answer. Never invent a citation to avoid
abstaining. `CROSS_CASE_REQUEST` is returned **without** confirming whether the
named case exists (no metadata leak, AT-16).

---

## 8) Security and privacy

### 8.1 The core invariant

> **`case_id` alone is not authorization.**

`RetrievalAuthFilter.is_empty()` returns `True` when:

- `policy=AUTHORIZED_ONLY`, and
- there are no `authorized_version_ids`, and
- there are no `authorized_document_ids`.

So a filter with only `organization_id` and `case_id` is **empty** = rejected.

### 8.2 `AuthContext`

```python
AuthContext(
    organization_id, case_id?, user_id,
    authorized_document_versions, authorized_document_ids,
    permissions,                 # List[Permission], closed enum
    issued_at, expires_at,
    issuer, signature, signature_algorithm,
    case_membership_verified
)
```

**Constraints:**

- `expires_at > issued_at` and `expires_at > now`.
- `case_id` ⇒ `case_membership_verified=True`.
- `permissions` contains only `Permission` values; unknown strings are rejected.
- The context is signed by the Backend (`issuer="node-backend"`). AI services
  verify the signature before trusting any field, including
  `case_membership_verified`.
- Legal RAG requests may omit `case_id`; they still require `organization_id`
  for audit, but the statute index itself is global and approval-gated.

### 8.3 Retrieval rules

1. `organization_id` is required for every case-scoped contract. The only
   exception is the global legal corpus (§5.11), which is approval-gated and
   read-only.
2. Case RAG: `authorized_version_ids` or `authorized_document_ids` is required.
3. Legal RAG: `policy=APPROVED_SOURCES_ONLY`.
4. `current_versions_only=True` by default (never retrieve an old version).
5. Any chunk/page/entity/evidence outside the authorized versions ⇒ reject.

### 8.4 Covered threats

| Threat | Control |
|--------|---------|
| IDOR on `case_id` | `RetrievalAuthFilter` + `CaseMember` |
| Cross-organization leak | `organization_id` on every contract |
| Stale-version retrieval | `current_versions_only` |
| Prompt injection from a document | `PROMPT_INJECTION_DETECTED` + content/instruction separation |
| Fabricated citation | `AnswerPart.ANSWERED` requires a citation + `CitationVerificationResult` |
| PII leak | Redaction + Audit |

---

## 9) Redaction (SRS FR-PRIV)

**Principle:** the original file is **immutable**. Redaction produces a **new
version**, is **irreversible**, and must be **verified**.

```python
RedactionPreviewRequest / Response     # Preview regions before execution
RedactionRequest                       # Execute as a job
RedactionResponse(
    redacted_document_id, redacted_version_id, redacted_file_reference,
    redacted_region_count, verification, verification_status,
    processing_status, processing_duration_ms
)
RedactionVerification(passed, leaks_found, method, verified_at)
```

**Constraints:**

- `passed=True` ⇒ `leaks_found=[]`.
- `passed=False` ⇒ `leaks_found` is non-empty.
- `verification_status=PASSED` ⇒ `verification.passed=True`.
- `verification_status=FAILED` ⇒ `verification.passed=False`.
- Redaction covers text + images + metadata (not text only).

---

## 10) Deadlines (SRS FR-TIME)

**Principle:** a deadline is a **proposal** until an authorized lawyer confirms it.

```python
DeadlineRule(
    rule_id, rule_version, jurisdiction,
    description, calculation_method, start_event, days,
    source_citation,             # LegalCitation
    requires_lawyer_confirmation
)

DeadlineCandidate(
    organization_id, case_id, source_document_id, source_version_id,
    source_evidence_id?, event_date, deadline_date,
    rule_id, rule_version, basis, calculation_inputs, uncertainty?,
    verification_status, proposed_by?, verified_by?, verified_at?
)
```

**Constraints:**

- `deadline_date > event_date`.
- `verification_status=LAWYER_VERIFIED` ⇒ `verified_by` and `verified_at`.
- `DeadlineAction.CORRECT` ⇒ `corrected_date` is required.
- Every proposal carries `rule_id`, `rule_version`, `basis`, and `source_citation`.

---

## 11) Errors

`ErrorDetail(code, message, details, retryable)`.

| Group | Codes |
|-------|-------|
| Validation | `VALIDATION_ERROR`, `UNSUPPORTED_CONTRACT_VERSION`, `UNSUPPORTED_FORMAT`, `FILE_TYPE_NOT_ALLOWED`, `FILE_TOO_LARGE`, `FILE_NOT_FOUND`, `EMPTY_UPLOAD`, `DUPLICATE_DOCUMENT` |
| OCR/Extraction | `OCR_FAILED`, `OCR_LOW_QUALITY`, `EXTRACTION_EMPTY`, `CLASSIFICATION_LOW_CONFIDENCE`, `NO_ENTITIES_EXTRACTED` |
| Evidence | `EVIDENCE_MISMATCH`, `EVIDENCE_NOT_FOUND`, `LOW_CONFIDENCE_THRESHOLD`, `INSUFFICIENT_ENTITIES` |
| Auth | `UNAUTHORIZED_ACCESS`, `PERMISSION_DENIED`, `AUTH_CONTEXT_EXPIRED`, `AUTH_SIGNATURE_INVALID`, `RETRIEVAL_FILTER_EMPTY`, `CASE_ACCESS_DENIED`, `CROSS_TENANT_ACCESS_DENIED`, `SESSION_REVOKED`, `ACCOUNT_LOCKED`, `INVITATION_EXPIRED`, `INVITATION_REVOKED` |
| RAG | `NO_RELEVANT_SOURCES`, `CITATION_UNRESOLVED`, `ROUTING_FAILED`, `CROSS_CASE_RETRIEVAL_BLOCKED` |
| Infra | `MODEL_TIMEOUT`, `MODEL_UNAVAILABLE`, `VECTOR_STORE_ERROR`, `DATABASE_ERROR`, `JOB_TIMEOUT`, `JOB_CANCELLED`, `INDEXING_FAILED` |
| Workflow | `REVIEW_REQUIRED`, `REVIEW_LEVEL_INSUFFICIENT`, `STALE_RESULT`, `PARTIES_UNRESOLVED` |
| Privacy | `REDACTION_FAILED`, `REDACTION_VERIFICATION_FAILED`, `REDACTION_CATEGORY_UNSUPPORTED` |
| Deadlines | `DEADLINE_RULE_NOT_FOUND`, `DEADLINE_CONFIRMATION_REQUIRED`, `DEADLINE_ALREADY_VERIFIED` |
| Retention | `RETENTION_POLICY_REQUIRED`, `LEGAL_HOLD_ACTIVE` |
| Security | `PROMPT_INJECTION_DETECTED` |

**Rule:** every security rejection returns a specific code and writes
`AuditEvent(action=ACCESS_DENIED, outcome=DENIED)`.

---

## 12) End-to-end scenarios

### 12.1 Upload and process a document

```
Frontend ──upload──▶ Backend
Backend: Document(RECEIVED) + DocumentVersion + Job(DOCUMENT_PROCESSING)
   │
   ▼
M1: Member1Input ──▶ Member1Output (document_type, pages, bbox, chunks)
   │
   ▼
M2: Member2Input ──▶ Member2Output (entities + evidence)
   │
   ▼
Document.lifecycle_status = AWAITING_REVIEW
```

### 12.2 Human review, then consistency analysis

```
Lawyer: FactUpdateRequest(approvals) ──▶ FactUpdateResult
   │  (APPROVED / CORRECTED / REJECTED)
   ▼
ReviewSnapshot(required_review_level=LAWYER_VERIFIED)
   │
   ▼
M3: Member3Input ──▶ Member3Output (findings)
   │
   ▼
Case RAG: CaseRAGIngestInput(chunks, page_texts, approved_*, verified_findings)
```

### 12.3 Correct a fact after analysis (stale propagation)

```
FactApproval(action=CORRECTED)
   │
   ├─▶ affected entities → STALE
   ├─▶ dependent findings → status=STALE
   ├─▶ related chat answers → STALE_RESULT
   └─▶ re-index affected chunks (REINDEX)
```

`FactUpdateResult.stale_finding_ids` returns the affected findings so the Frontend
can show an immediate warning.

### 12.4 A Hybrid question

```
AssistantRequest(mode=AUTO)
   │
   ▼
Router ──▶ RoutingMetadata(outcome=MIXED, selected_rags=[LEGAL, CASE])
   │
   ├─▶ LegalRAG: RetrievalRequest(policy=APPROVED_SOURCES_ONLY)
   └─▶ CaseRAG:  RetrievalRequest(policy=AUTHORIZED_ONLY, versions=[...])
   │
   ▼
AssistantResponse(
    status=PARTIAL or ANSWERED,
    answer_parts=[
        AnswerPart(source_scope=LEGAL, citations=[...]),
        AnswerPart(source_scope=CASE,  citations=[...])
    ]
)
```

If one track fails: `PARTIAL` + an `ABSTAINED` part with a clear reason, never
fabrication.

---

## 13) Test matrix

Tests live in `archive/ai_service/tests/schemas/` — **121 passing** for the v1.0
AI core. Sections 18–21 are new contracts and need their own tests before merge.

| File | What it protects |
|------|------------------|
| `test_enums.py` | 6 types + UNKNOWN, severity/review separation, RagType/RetrievalPolicy, REDACTION/DEADLINE jobs |
| `test_documents_evidence.py` | bbox bounds, reversed spans, corpus/case rules, required metadata, highlight status |
| `test_entities_findings.py` | field_key, date_precision, approved+pending ban, rule_id, case_id/run_id, severity=CONFIRMED ban |
| `test_members.py` | M1 classification, M2 evidence links, M3 review gate, Case RAG chunks/page_texts/authorization, stale findings |
| `test_auth_assistant.py` | **case_id alone is not authorization**, expired context, mode rules, PARTIAL/abstained parts |
| `test_domains.py` | identity validation, redaction verification, deadline rules, audit, conversations |
| `test_roundtrip.py` | JSON round-trip for every contract, contract_version/correlation_id presence |
| `test_export.py` | JSON Schema export validity and bundle completeness |

### The five tests that block a merge

1. `test_case_id_alone_is_not_authorization`
2. `test_case_rag_requires_chunks`
3. `test_member3_rejects_pending_entity`
4. `test_partial_response_requires_both_sides`
5. `test_transport_models_carry_contract_version`

---

## 14) Contract ownership (RACI)

| Area | Owner | Consulted | Informed |
|------|-------|-----------|----------|
| Identity/Tenancy | Backend | Member 3 | All |
| Auth / Org / Case REST contracts (§18.1–18.3) | Backend | Frontend | All |
| Upload policy (§18.4) | Backend | Member 1 | Frontend |
| Profile / Dashboard / Export (§18.5–18.7) | Backend | Frontend | All |
| Documents/bbox/Chunks | Member 1 | Member 4 | Backend, Frontend |
| Evidence/Entities | Member 2 | Member 3 | Backend |
| Parties registry (§5.10) | Member 2 (proposed) | Backend | All |
| Legal corpus (§5.11) | Member 4 | Member 3 | Backend |
| Findings/Analysis | Member 3 | Member 2 | Frontend |
| Dual RAG/Auth filter | Member 4 | Backend | All |
| Assistant/Answer parts | Member 4 | Frontend | Backend |
| Redaction | Member 1 (proposed) | Backend | All |
| Deadlines | Member 3 (proposed) | Member 2 | Frontend |
| Audit | Backend | All | All |

> The proposed Redaction and Deadlines owners need team confirmation (Section 17).

---

## 15) Architecture decision records (ADRs)

> **Note:** SRS `D-01` (firm roles) is unrelated to FINAL `D-01` ("No shared DB").
> That is why this document uses `ADR-xx` numbering to avoid collision.

| ADR | Decision | Reason | Rejected alternative |
|-----|----------|--------|----------------------|
| ADR-01 | Three explicit layers | Prevent mixing domain with transport | One schema for everything |
| ADR-02 | `corpus_type` ≠ `legal_document_type` | 6 types + UNKNOWN | Only 2 types (FINAL) |
| ADR-03 | M2 → Gate → M3 | SRS FR-HITL compliance | M3 then auto-approve |
| ADR-04 | 3 axes for Finding | Separate impact, state, review decision | One enum |
| ADR-05 | Case RAG receives chunks | Build an index without a shared DB | Direct read from M1 tables |
| ADR-06 | `case_id` is not authorization | Prevent IDOR | The old `is_empty()` |
| ADR-07 | `mode` + `answer_parts` | Transparent Hybrid | One string |
| ADR-08 | `contract_version` mandatory | Reject incompatible versions | Assume compatibility |
| ADR-09 | bbox 0..1 + offset_basis + highlight_status | Precise location without fabrication | Absolute pixels |
| ADR-10 | Redaction is a new, verified version | Irreversibility | Editing the original |
| ADR-11 | Deadline is a proposal until confirmed | Legal responsibility | Treat as final |
| ADR-12 | `extra="forbid"` + additive-only | Detect drift early | Ignore extra fields |
| ADR-13 | `ReviewLevel` is separate from `ReviewStatus` | A required level cannot be `PENDING` | Reusing `ReviewStatus` (old bug) |
| ADR-14 | `Permission` is a closed enum | Enforce FR-SEC-02 consistently | Free-text scopes |
| ADR-15 | Legal corpus is global, case data is never global | Statutes are shared; case data is not | One tenancy rule for both |
| ADR-16 | `AnswerSegment` separates generated from quoted | FR-RAG-08 transparency | One answer string |

---

## 16) P0/P1 fix table (FINAL/Stage A → v1.0)

| # | Old issue | Fix in v1.0 | Test |
|---|-----------|-------------|------|
| 1 | 12 syntax errors (`from datetime:` / `from typing:`) | All files compile and import | `pytest` + `compileall` |
| 2 | `RagType` / `RetrievalPolicy` missing | Explicit enums | `test_rag_enums_exist` |
| 3 | `DocumentType` with only 2 values | `LegalDocumentType` with 6 + UNKNOWN | `test_six_legal_document_types_plus_unknown` |
| 4 | No bbox | `BBox` + `TextSpan` + `HighlightStatus` | `test_bbox_rejects_overflow` |
| 5 | `Member1Output` without classification | `document_type` + `classification_confidence` + `processing_tier` | `test_member1_requires_classification` |
| 6 | Entity without `review_status`/`state`/`field_key` | All required/defined | `test_entity_requires_field_key` |
| 7 | Reversed HITL + auto-approve | `ReviewSnapshot` required before M3 | `test_member3_rejects_pending_entity` |
| 8 | `FindingSeverity` used as state | Three separate enums | `test_finding_severity_cannot_be_confirmed` |
| 9 | `Finding` missing `case_id`/`analysis_run_id`/`rule_id`/`status`/`review_status` | All required | `test_finding_requires_case_and_run` |
| 10 | `CaseRAGIngestInput` without chunks | `chunks` + `page_texts` required | `test_case_rag_requires_chunks` |
| 11 | `RetrievalAuthFilter.is_empty()` wrong | `case_id` alone = empty | `test_case_id_alone_is_not_authorization` |
| 12 | `AssistantRequest` without mode | `AssistantMode` | `test_case_mode_requires_case_id` |
| 13 | `AssistantResponse` without parts/partial | `answer_parts` + `PARTIAL` | `test_partial_response_requires_both_sides` |
| 14 | No redaction/deadlines | Full contracts + job types | `test_jobs_cover_redaction_and_deadlines` |
| 15 | No `contract_version` | `ContractSchema` | `test_transport_models_carry_contract_version` |
| 16 | Unreliable "18/18 PASS" | 121 real tests | `pytest` |

---

## 17) Open decisions requiring team confirmation

| # | Topic | Proposed | Impact if delayed |
|---|-------|----------|-------------------|
| 1 | Redaction ownership | Member 1 | REDACTION job has no clear owner |
| 2 | Deadlines ownership | Member 3 | DEADLINE_EXTRACTION job has no owner |
| 3 | Adopt the PDF as the AI Transport reference | Yes, with v1.0 as the higher authority | M1–M4 contract divergence |
| 4 | Case RAG: chunks in the contract vs read-only access | Chunks for MVP | M4 delay |
| 5 | Is `PRELIMINARY_ACCEPTED` enough for M3? | Default `LAWYER_VERIFIED` | Analysis on unapproved data |
| 6 | Does `UNKNOWN` doc type enter M3? | No, return REVIEW_REQUIRED | Analysis without a known type |
| 7 | `AuthContext` signature algorithm | Ed25519 | Authorization context forgery |
| 8 | Parties registry ownership | Member 2 (proposed) | Duplicate/unlinked parties across cases |
| 9 | Name-match thresholds (0.92 / 0.80) | Tunable via `rules_version` | Inconsistent match decisions |
| 10 | Retention periods and hard-delete policy | Owner/legal decision; no invented number | `HARD_DELETE` blocked by `RETENTION_POLICY_REQUIRED` |

> Until confirmed, implementation follows the proposal above. Any change updates
> this document and bumps `contract_version` if breaking.

---

## 18) Team REST API contracts (Backend ↔ Frontend)

Sections 4–11 define the AI contracts. The SRS also requires Backend/Frontend
payloads that were previously left to each member's imagination. They are
normative here so the Frontend can build against mocks from day one. They sit at
the same external boundary as Layer 3, but they never enter the AI transport.

### 18.0 Common envelope

```python
PageMeta(page, page_size, total_items, total_pages)
ApiError = ErrorDetail            # code, message, details, retryable
```

Rules:

- Every list endpoint returns `items` + `PageMeta`.
- Every error returns `ApiError` with a code from Section 11.
- Every request/response carries `contract_version` and `correlation_id`
  (`ContractSchema`).
- No endpoint returns `password_hash`, raw JWT secrets, or another tenant's IDs.

### 18.1 Authentication and profile access (FR-AUTH, FR-SEC-04)

| Contract | Fields | Validation |
|----------|--------|------------|
| `RegisterRequest` | `full_name`, `email`, `phone`, `password`, `syndicate_id?` | Email unique + valid; phone `01[0125]` + 8 digits; password ≥8 with 1 uppercase, 1 digit, 1 special; syndicate 6–8 digits when present |
| `LoginRequest` | `email`, `password` | — |
| `TokenResponse` | `access_token`, `token_type="Bearer"`, `expires_in=86400`, `user`, `memberships` | JWT expires in 24h |
| `PasswordResetRequest` | `email` | Always returns `202` (never reveals whether the email exists) |
| `PasswordResetConfirm` | `token`, `new_password` | Token 15-min, single-use, hashed at rest; same password policy |
| `LoginFailure` | `attempts_remaining`, `locked_until?` | 5 failures ⇒ 15-minute lock (`ACCOUNT_LOCKED`) |
| `SessionRevoked` | `reason`, `revoked_at` | Membership disable/role change revokes active sessions (FR-ORG-03) |

**Never** put `password`, `password_hash`, or a reset token in logs, audit
metadata, or any response body.

### 18.2 Organization and membership (FR-ORG-01…05)

| Contract | Fields | Notes |
|----------|--------|-------|
| `OrganizationCreateRequest` | `name` | Caller becomes owner; `created_by` from auth |
| `InviteMemberRequest` | `email`, `firm_role`, `expires_in_hours=72` | Single-use token, hashed; `INVITATION_CREATE` audit |
| `AcceptInvitationRequest` | `token` | Requires authenticated user; expired/revoked ⇒ `INVITATION_EXPIRED` / `INVITATION_REVOKED` |
| `UpdateMemberRoleRequest` | `firm_role` | `ROLE_CHANGE` audit; revokes sessions |
| `MemberSummary` | `member_id`, `user`, `firm_role`, `status`, `joined_at` | No case content |
| `OrganizationSettings` | `name`, `status` | `FR-ORG-05` branding is `Could`, not MVP |

### 18.3 Case management (FR-CASE-01, FR-CASE-02)

| Contract | Fields | Notes |
|----------|--------|-------|
| `CaseCreateRequest` | `title`, `court_ref_number` | Organization from auth, never from body |
| `CaseUpdateRequest` | `title?`, `court_ref_number?` | `CASE_UPDATE` audit |
| `CaseArchiveRequest` | `reason?` | Soft archive only; `CASE_ARCHIVE` audit |
| `CaseAssignmentRequest` | `member_id`, `case_role` | Requires `CASE_ASSIGN`; writes `assigned_by` |
| `CaseSummary` | `case_id`, `title`, `court_ref_number`, `status`, `document_count`, `open_finding_count`, `next_deadline?` | Scoped by `CASE_VIEW` |
| `CaseMemberSummary` | `member_id`, `user`, `case_role`, `status` | No firm-wide leakage |

### 18.4 Document upload (FR-DOC-01, FR-DOC-02, FR-DOC-03)

`POST /cases/{case_id}/documents` is `multipart/form-data`:

| Part | Type | Required | Rule |
|------|------|----------|------|
| `file` | binary | yes | ≤ 50 MB; `.pdf/.png/.jpg/.jpeg` |
| `case_id` | UUID | yes | Must match path and `CASE_VIEW` + `DOCUMENT_UPLOAD` |
| `client_checksum_sha256` | string | no | If present, must match the server hash |

```python
DocumentUploadResponse(
    document_id, version_id, job_id,
    lifecycle_status,             # RECEIVED
    detected_format,              # FileFormat
    checksum_sha256
)
```

Rejections happen **before** storage: `FILE_TOO_LARGE` (413),
`FILE_TYPE_NOT_ALLOWED` / `UNSUPPORTED_FORMAT` (415), `EMPTY_UPLOAD` (400),
`DUPLICATE_DOCUMENT` (409). The original is immutable; reprocessing creates a new
`DocumentVersion` with a new `processing_attempt` (FR-DOC-05).

### 18.5 Profile, saved items, and searches (FR-PROF-01, FR-PROF-02)

| Contract | Fields |
|----------|--------|
| `ProfileUpdateRequest` | `full_name?`, `phone?`, `law_firm_name?`, `syndicate_id?` |
| `SavedItem` | `item_type ∈ {CASE, LEGAL_ARTICLE, SEARCH_QUERY}`, `ref_id`, `label`, `saved_at` |
| `SavedItemsResponse` | `active_cases`, `archived_cases`, `saved_articles`, `recent_searches` |
| `SavedSearch` | `query`, `mode` (`AssistantMode`), `created_at` |

Saved items are per user and never bypass case permissions: a saved case the user
can no longer access is returned as `ACCESS_REVOKED`, not with its content.

### 18.6 Dashboard and calendar (FR-DASH-01, FR-TIME-01)

```python
DashboardSummary(
    active_cases, archived_cases,
    documents_by_type,            # Dict[LegalDocumentType, int]
    total_findings, open_findings,
    inconsistency_rate,           # 0..1
    upcoming_deadlines            # List[DeadlineSummary]
)

DeadlineSummary(
    case_id, deadline_date, verification_status,
    days_remaining, rule_id, rule_version
)
```

- Counts are computed **after** permission filtering, never globally.
- `verification_status != LAWYER_VERIFIED` is rendered as "needs review".
- No document text or PII appears in dashboard payloads.

### 18.7 Export, retention, and deletion (FR-DOC-06, NFR-RET-01)

| Contract | Fields | Rules |
|----------|--------|-------|
| `ExportRequest` | `format` (`ExportFormat`), `scope ∈ {CASE, DOCUMENT, FINDINGS}`, `case_id?`, `document_ids?` | Requires `EXPORT`; audited |
| `ExportResponse` | `export_id`, `status`, `file_reference?`, `expires_at?` | Async job; link expires |
| `RetentionPolicy` | `organization_id`, `retention_days?`, `legal_hold`, `approved_by`, `approved_at` | No invented default; absent policy blocks hard delete |
| `DeletionRequest` | `action` (`RetentionAction`), `target_type`, `target_id`, `reason` | `HARD_DELETE` needs approved policy and no legal hold |
| `DeletionResponse` | `action`, `affected_documents`, `affected_chunks`, `affected_embeddings`, `affected_exports`, `blocked_reason?` | Derived data is accounted for |

`ARCHIVE` and `SOFT_DELETE` are reversible; `HARD_DELETE` is not. A legal hold
returns `LEGAL_HOLD_ACTIVE` and performs no deletion.

### 18.8 Notifications (Flow 8)

```python
Notification(
    notification_id, type,        # NotificationType
    case_id?, payload, created_at, read_at?
)
NotificationPreference(type, channel, enabled)
```

`payload` never contains document text or PII; it contains IDs and dates only.
`DEADLINE_DUE` is only emitted for `LAWYER_VERIFIED` deadlines; unverified ones
emit `REVIEW_REQUIRED`.

---

## 19) Job payloads (FR-JOB-01, FR-JOB-02, NFR-REL-02)

`JobCreate.payload` is **not** `Any`. Each `JobType` has one payload model and one
result model. The payload's discriminator must match `JobCreate.job_type`.

| `JobType` | Payload | Result |
|-----------|---------|--------|
| `DOCUMENT_PROCESSING` | `DocumentProcessingPayload(document_id, version_id, file_reference, processing_run_id)` | `Member1Output` |
| `LEGAL_EXTRACTION` | `Member2Input` | `Member2Output` |
| `CONSISTENCY_ANALYSIS` | `Member3Input` | `Member3Output` |
| `LEGAL_RAG_INGESTION` | `LegalRAGIngestInput` | `LegalRAGIngestOutput` |
| `CASE_RAG_INGESTION` | `CaseRAGIngestInput` | `CaseRAGIngestOutput` |
| `FACT_UPDATE` | `FactUpdateRequest` | `FactUpdateResult` |
| `REDACTION` | `RedactionRequest` | `RedactionResponse` |
| `DEADLINE_EXTRACTION` | `DeadlineExtractionInput` | `DeadlineExtractionOutput` |
| `REINDEX` | `ReindexRequest(document_ids, version_ids, reason)` | `ReindexResult(indexed, skipped, failed)` |

**Rules:**

- `idempotency_key` is required for every retryable job. Re-submitting the same
  key returns the existing job, never a duplicate document or index.
- `processing_attempt` increments on retry; the original file is never touched.
- A failed job stores `error.code` from Section 11 and a non-sensitive message.
- Job state is persisted (not in-memory) so a worker restart is recoverable
  (NFR-REL-02).
- `correlation_id` flows from the API request into the worker and every model
  call (NFR-OBS-01).

---

## 20) Rule defaults and matching (FR-CONS)

### 20.1 Default severity per finding type

The rule decides severity, but these defaults prevent each member from choosing
differently. A rule may override with a written justification in `metadata`.

| `FindingType` | Default severity | SRS basis |
|---------------|------------------|-----------|
| `DATE_CONFLICT` | `HIGH` | FR-CONS-02 |
| `ID_DISCREPANCY` | `HIGH` | FR-CONS-03 |
| `AMOUNT_CONFLICT` | `HIGH` | Financial impact |
| `CONTRADICTORY_STATEMENT` | `HIGH` | FR-CONS-02 |
| `NAME_MISMATCH` | `MEDIUM` | FR-CONS-01 |
| `MISSING_CLAUSE` | `MEDIUM` | FR-CONS-04 |
| `SUSPICIOUS_INCONSISTENCY` | `MEDIUM` | Investigative signal |
| `MISSING_INFORMATION` | `LOW` | Incomplete, not contradictory |
| `OTHER` | `LOW` | Explicitly unclassified |

### 20.2 Arabic name normalization and match traceability (FR-CONS-01, AT-04)

Normalization pipeline, applied before comparison:

1. Remove tatweel (`ـ`) and Arabic diacritics.
2. Normalize alef variants (`أ`, `إ`, `آ` → `ا`).
3. Normalize `ى` → `ي` and `ة` → `ه`.
4. Collapse whitespace and trim.
5. Compare the normalized forms.

```python
NameMatch(
    left_entity_id, right_entity_id,
    algorithm,                    # NameMatchAlgorithm
    similarity_score,             # 0..1
    normalized_left, normalized_right,
    threshold, is_match
)
```

**Proposed thresholds** (tunable through `rules_version`):

| Score | Decision |
|-------|----------|
| ≥ 0.92 | `is_match=True` |
| 0.80 – 0.92 | `is_match=False`, flagged for human review |
| < 0.80 | `is_match=False` |

**Constraints:**

- `is_match=True` ⇒ `similarity_score >= threshold`.
- `is_match=False` ⇒ `similarity_score < threshold`.
- Every `NAME_MISMATCH` finding references the `NameMatch` record(s) that
  produced it, so AT-04 is reproducible.
- `NameMatch` is evidence: it never replaces the source entity references.

### 20.3 Rule identity

`rule_id` uses `SANAD-CONS-<AREA>-<NNN>` (for example `SANAD-CONS-DATE-001`) and
`rule_version` is semver. A finding is reproducible only if both are stored, which
is why both are required in `Finding`.

---

## 21) SRS coverage matrix

Every Must requirement is mapped to the contract that carries it, or explicitly
marked as non-contract. "Non-contract" is deliberate: a schema cannot encode UI
rendering or benchmark results.

### 21.1 Functional requirements

| FR | Covered by | Status |
|----|------------|--------|
| FR-AUTH-01 | §18.1 `RegisterRequest` + §5.1 `User` | Defined |
| FR-AUTH-02 | §18.1 `LoginRequest` / `TokenResponse` / `LoginFailure` | Defined |
| FR-AUTH-03 | §18.1 `PasswordResetRequest` | Defined |
| FR-AUTH-04 | §18.1 `PasswordResetConfirm` | Defined |
| FR-PROF-01 | §18.5 `ProfileUpdateRequest` | Defined |
| FR-PROF-02 | §18.5 `SavedItemsResponse` | Defined |
| FR-CASE-01 | §5.1 `Case` + §18.3 | Defined |
| FR-CASE-02 | §5.1 `CaseMember` + §18.3 `CaseAssignmentRequest` | Defined |
| FR-DOC-01 | §5.2 `UploadPolicy` + §18.4 | Defined |
| FR-DOC-02 | §18.4 rejection codes + §11 | Defined |
| FR-DOC-03 | §5.2 immutable original + `content_hash` | Defined |
| FR-DOC-04 | §4.1 `DocumentLifecycleStatus` (11 states) | Defined |
| FR-DOC-05 | §5.2 `DocumentVersion` (`processing_attempt`, `pipeline_version`) | Defined |
| FR-DOC-06 | §18.7 `DeletionRequest` / `DeletionResponse` | Defined |
| FR-OCR-01 | §5.3 `BBox` + §6.1 `Member1Output` | Defined |
| FR-OCR-02 | §4.1 `LegalDocumentType` (6 + `UNKNOWN`) | Defined |
| FR-EXT-01 | §4.2 entities + §6.2 `Member2Output` | Defined |
| FR-EXT-02 | §5.10 `Party` | Defined |
| FR-HITL-01 | §5.3 + §5.5 (data contract only) | Non-contract UI |
| FR-HITL-02 | §5.3 bbox + `ExtractedEntity.bbox` | Defined |
| FR-HITL-03 | §5.5 `EntityReview` + `FactApproval` | Defined |
| FR-HITL-04 | §5.5 `EntityReview` + §5.9 `AuditEvent` | Defined |
| FR-HITL-05 | §4.7 `ReviewLevel` + §6.3 | Defined |
| FR-HITL-06 | §12.3 stale propagation + `FactUpdateResult.stale_finding_ids` | Defined |
| FR-CONS-01 | §20.2 `NameMatch` | Defined |
| FR-CONS-02 | §20.1 default severity + `Finding` | Defined |
| FR-CONS-03 | §20.1 + `FindingType.ID_DISCREPANCY` | Defined |
| FR-CONS-04 | §4.3 `MISSING_CLAUSE` + §20.1 | Defined |
| FR-RAG-01 | §5.11 `LegalSource` / `LegalArticle` + §6.4 | Defined |
| FR-RAG-02 | §5.7 `LegalCitation` official fields | Defined |
| FR-RAG-03 | §6.4 `RetrievalRequest` + §8.3 | Defined |
| FR-RAG-04 | §5.7 `CaseCitation` | Defined |
| FR-RAG-05 | §7.5 `AbstentionCode` | Defined |
| FR-RAG-06 | §5.3 + `CaseCitation.source_location` | Defined |
| FR-RAG-07 | §8.3 retrieval rules | Defined |
| FR-RAG-08 | §7.2 `AnswerSegment` + §7.5 | Defined |
| FR-RAG-09 | §8.4 + `PROMPT_INJECTION_BLOCKED` | Defined |
| FR-PDF-01 | Frontend viewer; consumes §5.3 | Non-contract UI |
| FR-PDF-02 | §5.3 `BBox` + `HighlightStatus` | Defined |
| FR-PRIV-01 | §9 `RedactionRequest` | Defined |
| FR-PRIV-02 | §9 `RedactionVerification` | Defined |
| FR-TIME-01 | §10 + §18.6 `DeadlineSummary` | Defined |
| FR-TIME-02 | §10 `DeadlineCandidate` | Defined |
| FR-DASH-01 | §18.6 `DashboardSummary` | Defined |
| FR-ORG-01 | §5.1 `Organization` + §18.2 | Defined |
| FR-ORG-02 | §5.1 `OrganizationInvitation` + §18.2 | Defined |
| FR-ORG-03 | §5.1 `OrganizationMember` + §18.2 | Defined |
| FR-ORG-04 | §5.1 permission matrix + §18.2 | Defined |
| FR-ORG-05 | `OrganizationSettings` (Could) | Defined (optional) |
| FR-SEC-01 | §8.3 + `organization_id` on every case contract | Defined |
| FR-SEC-02 | §4.7 `Permission` + §5.1 matrix | Defined |
| FR-SEC-03 | Platform Admin has no case-content permission | Defined |
| FR-SEC-04 | §18.1 sessions/reset + §8.2 signature | Defined |
| FR-AUDIT-01 | §5.9 `AuditEvent` | Defined |
| FR-JOB-01 | §5.8 + §19 | Defined |
| FR-JOB-02 | §19 failure rules + §11 codes | Defined |
| FR-EVID-01 | §5.4 `SourceLocation` + `ExtractionProvenance` | Defined |
| FR-EVID-02 | §5.3 `HighlightStatus.UNAVAILABLE` | Defined |

### 21.2 Non-functional requirements

| NFR | Covered by | Status |
|-----|------------|--------|
| NFR-PERF-01 | Benchmark only; job timestamps support measurement | Non-contract |
| NFR-PERF-02 | Benchmark only; `processing_duration_ms` fields | Non-contract |
| NFR-PERF-03 | Benchmark conditions documented by owner | Non-contract |
| NFR-SEC-01 | Deployment (TLS 1.3, bcrypt); no payload field | Non-contract |
| NFR-SEC-02 | Deployment (air-gapped) + `offline_available` | Non-contract |
| NFR-SEC-03 | §8 negative-test matrix (AT-09…AT-12, AT-16) | Defined |
| NFR-SEC-04 | §5.9 no PII in audit metadata | Defined |
| NFR-REL-01 | §5.8 async jobs | Defined |
| NFR-REL-02 | §19 persisted job states | Defined |
| NFR-REL-03 | Ops (backups); no schema field | Non-contract |
| NFR-USAB-01 | UI RTL; `language` on `DocumentPage` | Non-contract UI |
| NFR-USAB-02 | UI RTL/LTR; no schema field | Non-contract UI |
| NFR-ACC-01 | Evaluation corpus/report (owner artifact) | Non-contract |
| NFR-OBS-01 | `ContractSchema.correlation_id` end-to-end | Defined |
| NFR-AI-01 | Evaluation report (classification F1) | Non-contract |
| NFR-AI-02 | Evaluation report (NER F1) | Non-contract |
| NFR-AI-03 | Evaluation report (RAG validity/abstention) | Non-contract |
| NFR-PRIV-01 | `offline_available` + local corpus | Defined |
| NFR-RET-01 | §18.7 retention policy/export/deletion | Defined |

**Coverage result:** 63 of 77 FR/NFR items are contract-bearing and defined; 14
are UI, deployment, benchmark, or evaluation artifacts that a schema must not
fake. No Must requirement is unaddressed.

---

## 22) Pre-release review log (2026-12-04)

### 22.1 Method

The document was audited line by line against SRS v2.1 (72 FR/NFR identifiers),
SRS §15 logical data model, the architecture PDF v1.0, Stage A, and FINAL. The
question for each item was: *if two members implement this independently, will
they produce the same payload?* If not, it was recorded as a gap.

### 22.2 Gaps found and closed

| # | Gap | Severity | Fix |
|---|-----|----------|-----|
| F-01 | `required_review_level` reused `ReviewStatus`, allowing `PENDING`/`REJECTED` as a level | P0 | §4.7 `ReviewLevel` |
| F-02 | `permissions` was free-text `List[str]`, unenforceable | P0 | §4.7 `Permission` + §5.1 matrix |
| F-03 | Legal corpus was forced into an organization-owned `Document` | P0 | §5.2 global exception + §5.11 |
| F-04 | Legal citation could not satisfy "Open in Official PDF" | P0 | §5.7 official fields |
| F-05 | Zero-hallucination fallback was free text, not a contract | P0 | §7.5 `AbstentionCode` |
| F-06 | UI could not distinguish generated vs quoted text (FR-RAG-08) | P0 | §7.2 `AnswerSegment` |
| F-07 | Parties registry (FR-EXT-02) was missing entirely | P0 | §5.10 `Party` |
| F-08 | Upload constraints (50 MB, formats) existed only in prose | P0 | §5.2 `UploadPolicy` + §18.4 |
| F-09 | `JobCreate.payload` was untyped `Any` | P0 | §19 payload union |
| F-10 | `UNSUPPORTED_CONTRACT_VERSION` was used but not declared | P0 | §11 |
| F-11 | Auth, org, case, profile, dashboard, export, notification contracts missing | P1 | §18 |
| F-12 | `LegalRAGIngestInput.source_file_path` contradicted the "reference, not path" rule | P1 | §6.4 |
| F-13 | `CaseStatus.CLOSED` did not exist in the SRS | P1 | §4.5 aligned to `ACTIVE`/`ARCHIVED` |
| F-14 | Rule severity and name-match behavior were left to each member | P1 | §20 |

### 22.3 Deliberately not changed

| Topic | Why |
|-------|-----|
| "No shared DB" (FINAL D-01) | Reinterpreted as "no shared instance; data crosses inside contracts". Already correct in §2. |
| Numeric retention period | SRS D-05 / NFR-RET-01 forbid inventing one. The contract carries `retention_days?` and blocks hard delete without approval. |
| `UNKNOWN` document type | Kept as a fallback, not a seventh class (CR-04). It never enters M3. |
| PDF vs FINAL authority | Resolved by the layer model: PDF is the AI transport reference, FINAL is the domain reference, this document is the shape authority. |
| `FindingStatus.DISMISSED` and `FindingReviewStatus.DISMISSED` | Both are intentional but mean different things: data invalidation vs reviewer decision. Clarified in §4.3. |
| Arabic UI strings | The document is English; UI localization is a Frontend deliverable. |

---

## 23) File layout and usage

```
D:\Graduation Project\
├── SANAD_UNIFIED_SCHEMA_v1.0.md          ← this document
├── MIGRATION_STAGE_A_AND_FINAL_TO_V1.md  ← migration guide
├── Data\                                 ← legal source PDFs
└── archive\
    └── ai_service\                       ← optional reference implementation
        ├── README.md
        ├── requirements.txt
        ├── pytest.ini
        ├── conftest.py
        ├── app\
        │   └── shared\
        │       ├── enums\
        │       │   └── statuses.py       ← canonical vocabulary
        │       └── schemas\
        │           ├── __init__.py       ← single import surface
        │           ├── common.py
        │           ├── documents.py
        │           ├── evidence.py
        │           ├── entities.py
        │           ├── findings.py
        │           ├── citations.py
        │           ├── auth.py
        │           ├── identity.py
        │           ├── jobs.py
        │           ├── member1.py
        │           ├── member2.py
        │           ├── member3.py
        │           ├── member4.py
        │           ├── assistant.py
        │           ├── conversations.py
        │           ├── approval.py
        │           ├── redaction.py
        │           ├── deadlines.py
        │           └── audit.py
        ├── tests\
        │   └── schemas\                  ← 121 contract tests
        ├── tools\
        │   └── export_json_schema.py
        └── dist\
            └── json_schema\              ← 95 JSON Schemas + bundle
```

### Quick start

```powershell
cd "D:\Graduation Project\archive\ai_service"
pip install -r requirements.txt
python -m pytest
python tools/export_json_schema.py
```

### Import (archived AI core)

```python
# Run from archive/ai_service
from app.shared.schemas import (
    Member1Output, Member2Output, Member3Input, Member3Output,
    CaseRAGIngestInput, LegalRAGIngestInput,
    AssistantRequest, AssistantResponse, AnswerPart,
    RetrievalAuthFilter, AuthContext,
)
```

> Sections 18–21 are not in that snapshot yet; implement them from this document.

### For the Backend (Node)

- Use `archive/ai_service/dist/json_schema/_bundle.json` with Ajv.
- Validate every request/response against the schema before business logic.
- An incompatible `contract_version` ⇒ `400 UNSUPPORTED_CONTRACT_VERSION`.

### For the Frontend

```bash
npx json-schema-to-typescript archive/ai_service/dist/json_schema/_bundle.json > src/types/sanad-contracts.ts
```

- Render each `answer_parts` entry separately with a source badge (CASE/LEGAL).
- Render `highlight_status=UNAVAILABLE` as "cannot highlight", not a fake box.
- Render `PARTIAL` as a partial answer with the reason for the missing part.

---

## 24) Definition of Done

Before we call a contract "ready":

- [x] Every enum used by a contract is defined once.
- [x] Every cross-boundary contract inherits `ContractSchema`.
- [x] Every contract passes a JSON round-trip (AI core).
- [x] Every security invariant has a negative test (AI core).
- [x] `pytest` is fully green (AI core).
- [x] JSON Schema is exported and validated (AI core).
- [x] The migration guide exists.
- [x] No contract is re-declared locally in any module.
- [x] Every Must FR/NFR is mapped in the coverage matrix (§21).
- [ ] The team confirms the open decisions (Section 17).
- [ ] The Backend ships a matching Prisma mapping.
- [ ] The Frontend generates types from the bundle.
- [ ] Every member replaces old imports with the unified contracts.
- [ ] New §18–21 contracts have contract tests (auth, upload, export, jobs).
- [ ] `PartiesRegistry` and `LegalSource`/`LegalArticle` have migrations.
- [ ] A negative test proves `HARD_DELETE` is blocked without an approved policy.

---

**End of document — v1.0**
