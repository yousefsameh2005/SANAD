"""SANAD AI — Canonical enums for the whole team.

Single source of truth. Every module (AI, Backend, Frontend) must use these
values. Do not re-declare a local enum with the same meaning.

Version: 1.0
"""

from enum import Enum


# ---------------------------------------------------------------------------
# Jobs / processing
# ---------------------------------------------------------------------------
class JobStatus(str, Enum):
    QUEUED = "QUEUED"
    PROCESSING = "PROCESSING"
    RETRYING = "RETRYING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class ProcessingStatus(str, Enum):
    PENDING = "PENDING"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    CANCELLED = "CANCELLED"


class DocumentLifecycleStatus(str, Enum):
    """SRS FR-DOC-04. System-level lifecycle, not a per-module status."""

    RECEIVED = "RECEIVED"
    VALIDATING = "VALIDATING"
    QUEUED = "QUEUED"
    OCR_PROCESSING = "OCR_PROCESSING"
    EXTRACTING = "EXTRACTING"
    AWAITING_REVIEW = "AWAITING_REVIEW"
    VERIFIED = "VERIFIED"
    ANALYZING = "ANALYZING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    ARCHIVED = "ARCHIVED"


class JobType(str, Enum):
    DOCUMENT_PROCESSING = "DOCUMENT_PROCESSING"
    LEGAL_EXTRACTION = "LEGAL_EXTRACTION"
    CONSISTENCY_ANALYSIS = "CONSISTENCY_ANALYSIS"
    LEGAL_RAG_INGESTION = "LEGAL_RAG_INGESTION"
    CASE_RAG_INGESTION = "CASE_RAG_INGESTION"
    FACT_UPDATE = "FACT_UPDATE"
    REDACTION = "REDACTION"
    DEADLINE_EXTRACTION = "DEADLINE_EXTRACTION"
    REINDEX = "REINDEX"


# ---------------------------------------------------------------------------
# Documents
# ---------------------------------------------------------------------------
class CorpusType(str, Enum):
    """Where the document lives / which retrieval track owns it."""

    CASE = "CASE"
    LEGAL = "LEGAL"


class LegalDocumentType(str, Enum):
    """SRS FR-OCR-02: the six approved classifier categories + fallback."""

    SALE_CONTRACT = "SALE_CONTRACT"
    LEASE_CONTRACT = "LEASE_CONTRACT"
    JUDGMENT = "JUDGMENT"
    OFFICIAL_NOTICE = "OFFICIAL_NOTICE"
    POWER_OF_ATTORNEY = "POWER_OF_ATTORNEY"
    NATIONAL_ID = "NATIONAL_ID"
    UNKNOWN = "UNKNOWN"


class LegalSourceType(str, Enum):
    """MD §4.7 / FR-RAG-01: which official statute a legal source is."""

    CIVIL_CODE = "CIVIL_CODE"
    CONSTITUTION = "CONSTITUTION"
    OTHER_STATUTE = "OTHER_STATUTE"


class ProcessingTier(int, Enum):
    """SRS §2.4: Tier 1 deep analysis, Tier 2 light ingestion."""

    TIER_1 = 1
    TIER_2 = 2


class DocumentMetadataKind(str, Enum):
    LEGAL_SOURCE = "LEGAL_SOURCE"
    CASE_DOCUMENT = "CASE_DOCUMENT"


# ---------------------------------------------------------------------------
# RAG / routing
# ---------------------------------------------------------------------------
class RagType(str, Enum):
    LEGAL = "LEGAL"
    CASE = "CASE"


class RouterOutcome(str, Enum):
    LEGAL = "LEGAL"
    CASE = "CASE"
    MIXED = "MIXED"
    CLARIFICATION_REQUIRED = "CLARIFICATION_REQUIRED"
    UNSUPPORTED = "UNSUPPORTED"


class RetrievalPolicy(str, Enum):
    AUTHORIZED_ONLY = "AUTHORIZED_ONLY"
    APPROVED_SOURCES_ONLY = "APPROVED_SOURCES_ONLY"


class AssistantMode(str, Enum):
    AUTO = "AUTO"
    CASE = "CASE"
    LEGAL = "LEGAL"
    HYBRID = "HYBRID"


class AnswerStatus(str, Enum):
    ANSWERED = "ANSWERED"
    PARTIAL = "PARTIAL"
    ABSTAINED = "ABSTAINED"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    FAILED = "FAILED"


class AnswerPartStatus(str, Enum):
    ANSWERED = "ANSWERED"
    ABSTAINED = "ABSTAINED"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    FAILED = "FAILED"


class AnswerSegmentKind(str, Enum):
    """MD §4.7 / FR-RAG-08: the UI must tell explanation from quoted source."""

    GENERATED = "GENERATED"
    QUOTED = "QUOTED"


class AbstentionCode(str, Enum):
    """MD §4.7 / FR-RAG-05, FR-RAG-08: the machine-readable reason for not
    answering. The code is the contract; the human sentence is presentation."""

    NOT_IN_CASE_DOCUMENTS = "NOT_IN_CASE_DOCUMENTS"
    NO_LEGAL_SOURCE = "NO_LEGAL_SOURCE"
    LOW_CONFIDENCE = "LOW_CONFIDENCE"
    CROSS_CASE_REQUEST = "CROSS_CASE_REQUEST"
    OUT_OF_SCOPE = "OUT_OF_SCOPE"
    PROMPT_INJECTION_BLOCKED = "PROMPT_INJECTION_BLOCKED"
    PARTIAL_TRACK_FAILURE = "PARTIAL_TRACK_FAILURE"
    PROCESSING_FAILED = "PROCESSING_FAILED"


# ---------------------------------------------------------------------------
# Evidence / extraction
# ---------------------------------------------------------------------------
class CitationSourceType(str, Enum):
    CASE_DOCUMENT = "CASE_DOCUMENT"
    LEGAL_SOURCE = "LEGAL_SOURCE"


class EvidenceType(str, Enum):
    EXTRACTED_TEXT = "EXTRACTED_TEXT"
    STRUCTURED_ENTITY = "STRUCTURED_ENTITY"
    FINDING = "FINDING"
    CITATION = "CITATION"
    DEADLINE = "DEADLINE"
    REDACTION = "REDACTION"


class EntityType(str, Enum):
    """Field-oriented legal entity taxonomy (PDF v1.0 §3.4 + SRS FR-EXT)."""

    PERSON_NAME = "PERSON_NAME"
    NATIONAL_ID = "NATIONAL_ID"
    DATE = "DATE"
    AMOUNT = "AMOUNT"
    ADDRESS = "ADDRESS"
    COURT_NAME = "COURT_NAME"
    COURT_REFERENCE = "COURT_REFERENCE"
    CONTRACT_CLAUSE = "CONTRACT_CLAUSE"
    LEGAL_REFERENCE = "LEGAL_REFERENCE"
    EVENT = "EVENT"
    OBLIGATION = "OBLIGATION"
    RIGHT = "RIGHT"
    OTHER = "OTHER"


class EntityRole(str, Enum):
    """Semantic role of the entity inside the case. Kept separate from type."""

    PARTY = "PARTY"
    SELLER = "SELLER"
    BUYER = "BUYER"
    LESSOR = "LESSOR"
    LESSEE = "LESSEE"
    LAWYER = "LAWYER"
    JUDGE = "JUDGE"
    WITNESS = "WITNESS"
    NOTARY = "NOTARY"
    COURT = "COURT"
    UNKNOWN = "UNKNOWN"


class EntityValueType(str, Enum):
    TEXT = "TEXT"
    PERSON = "PERSON"
    DATE = "DATE"
    MONEY = "MONEY"
    ID = "ID"
    ADDRESS = "ADDRESS"
    CLAUSE = "CLAUSE"
    REFERENCE = "REFERENCE"
    NUMBER = "NUMBER"
    BOOLEAN = "BOOLEAN"


class ReviewStatus(str, Enum):
    """PDF v1.0 §3.5. Preliminary review is not final legal approval."""

    PENDING = "PENDING"
    PRELIMINARY_ACCEPTED = "PRELIMINARY_ACCEPTED"
    LAWYER_VERIFIED = "LAWYER_VERIFIED"
    REJECTED = "REJECTED"


class FactState(str, Enum):
    """Lifecycle of an extracted fact/entity."""

    EXTRACTED = "EXTRACTED"
    VERIFICATION_COMPLETED = "VERIFICATION_COMPLETED"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    APPROVED = "APPROVED"
    CORRECTED = "CORRECTED"
    REJECTED = "REJECTED"
    STALE = "STALE"


# ---------------------------------------------------------------------------
# Findings
# ---------------------------------------------------------------------------
class FindingType(str, Enum):
    DATE_CONFLICT = "DATE_CONFLICT"
    NAME_MISMATCH = "NAME_MISMATCH"
    ID_DISCREPANCY = "ID_DISCREPANCY"
    AMOUNT_CONFLICT = "AMOUNT_CONFLICT"
    MISSING_CLAUSE = "MISSING_CLAUSE"
    CONTRADICTORY_STATEMENT = "CONTRADICTORY_STATEMENT"
    MISSING_INFORMATION = "MISSING_INFORMATION"
    SUSPICIOUS_INCONSISTENCY = "SUSPICIOUS_INCONSISTENCY"
    OTHER = "OTHER"


class FindingSeverity(str, Enum):
    """Impact severity — NOT a review status."""

    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class FindingStatus(str, Enum):
    ACTIVE = "ACTIVE"
    STALE = "STALE"
    RESOLVED = "RESOLVED"
    DISMISSED = "DISMISSED"


class FindingReviewStatus(str, Enum):
    UNREVIEWED = "UNREVIEWED"
    CONFIRMED = "CONFIRMED"
    DISMISSED = "DISMISSED"
    FOLLOW_UP = "FOLLOW_UP"


# ---------------------------------------------------------------------------
# Locations / coordinates
# ---------------------------------------------------------------------------
class CoordinateSystem(str, Enum):
    """PDF v1.0 §3.1: normalized 0..1, top-left origin."""

    NORMALIZED_TOP_LEFT = "NORMALIZED_TOP_LEFT"


class OffsetBasis(str, Enum):
    """What the character offsets are relative to. Never leave this implicit."""

    BLOCK_RAW_TEXT = "BLOCK_RAW_TEXT"
    PAGE_RAW_TEXT = "PAGE_RAW_TEXT"
    CHUNK_RAW_TEXT = "CHUNK_RAW_TEXT"


class HighlightStatus(str, Enum):
    AVAILABLE = "AVAILABLE"
    BLOCK_LEVEL = "BLOCK_LEVEL"
    UNAVAILABLE = "UNAVAILABLE"


class IndexStatus(str, Enum):
    PENDING = "PENDING"
    INDEXED = "INDEXED"
    STALE = "STALE"
    FAILED = "FAILED"
    DELETED = "DELETED"


# ---------------------------------------------------------------------------
# Identity / authorization
# ---------------------------------------------------------------------------
class OrganizationStatus(str, Enum):
    ACTIVE = "ACTIVE"
    SUSPENDED = "SUSPENDED"
    ARCHIVED = "ARCHIVED"


class PlatformRole(str, Enum):
    USER = "USER"
    PLATFORM_ADMIN = "PLATFORM_ADMIN"


class FirmRole(str, Enum):
    FIRM_ADMIN = "FIRM_ADMIN"
    LAWYER = "LAWYER"
    ASSISTANT = "ASSISTANT"


class MembershipStatus(str, Enum):
    INVITED = "INVITED"
    ACTIVE = "ACTIVE"
    DISABLED = "DISABLED"


class InvitationStatus(str, Enum):
    PENDING = "PENDING"
    ACCEPTED = "ACCEPTED"
    EXPIRED = "EXPIRED"
    REVOKED = "REVOKED"


class CaseStatus(str, Enum):
    ACTIVE = "ACTIVE"
    ARCHIVED = "ARCHIVED"
    CLOSED = "CLOSED"


class CaseRole(str, Enum):
    OWNER = "OWNER"
    LAWYER = "LAWYER"
    ASSISTANT = "ASSISTANT"
    VIEWER = "VIEWER"


class PartyRole(str, Enum):
    PLAINTIFF = "PLAINTIFF"
    DEFENDANT = "DEFENDANT"
    SELLER = "SELLER"
    BUYER = "BUYER"
    LESSOR = "LESSOR"
    LESSEE = "LESSEE"
    LAWYER = "LAWYER"
    JUDGE = "JUDGE"
    WITNESS = "WITNESS"
    NOTARY = "NOTARY"
    OTHER = "OTHER"


# ---------------------------------------------------------------------------
# Approval / redaction / deadlines / audit
# ---------------------------------------------------------------------------
class ApprovalAction(str, Enum):
    APPROVED = "APPROVED"
    CORRECTED = "CORRECTED"
    REJECTED = "REJECTED"


class RedactionCategory(str, Enum):
    NATIONAL_ID = "NATIONAL_ID"
    PHONE_NUMBER = "PHONE_NUMBER"
    ADDRESS = "ADDRESS"
    EMAIL = "EMAIL"
    BANK_ACCOUNT = "BANK_ACCOUNT"
    PASSPORT = "PASSPORT"
    OTHER = "OTHER"


class RedactionVerificationStatus(str, Enum):
    PENDING = "PENDING"
    PASSED = "PASSED"
    FAILED = "FAILED"


class DeadlineVerificationStatus(str, Enum):
    PROPOSED = "PROPOSED"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    LAWYER_VERIFIED = "LAWYER_VERIFIED"
    REJECTED = "REJECTED"


class DeadlineAction(str, Enum):
    CONFIRM = "CONFIRM"
    CORRECT = "CORRECT"
    REJECT = "REJECT"


class AuditAction(str, Enum):
    LOGIN = "LOGIN"
    LOGOUT = "LOGOUT"
    CASE_CREATE = "CASE_CREATE"
    CASE_UPDATE = "CASE_UPDATE"
    CASE_ARCHIVE = "CASE_ARCHIVE"
    DOCUMENT_UPLOAD = "DOCUMENT_UPLOAD"
    DOCUMENT_VIEW = "DOCUMENT_VIEW"
    DOCUMENT_DOWNLOAD = "DOCUMENT_DOWNLOAD"
    ENTITY_APPROVE = "ENTITY_APPROVE"
    ENTITY_EDIT = "ENTITY_EDIT"
    FINDING_VIEW = "FINDING_VIEW"
    ANALYSIS_RUN = "ANALYSIS_RUN"
    CHAT_QUERY = "CHAT_QUERY"
    REDACTION_GENERATE = "REDACTION_GENERATE"
    DEADLINE_CONFIRM = "DEADLINE_CONFIRM"
    MEMBER_INVITE = "MEMBER_INVITE"
    MEMBER_REMOVE = "MEMBER_REMOVE"
    ROLE_CHANGE = "ROLE_CHANGE"
    EXPORT = "EXPORT"
    ACCESS_DENIED = "ACCESS_DENIED"
    # --- added to match the unified schema v1.0 section 4.6 / 5.10 (additive) ---
    DOCUMENT_ARCHIVE = "DOCUMENT_ARCHIVE"
    DEADLINE_REJECT = "DEADLINE_REJECT"
    INVITATION_CREATE = "INVITATION_CREATE"
    INVITATION_REVOKE = "INVITATION_REVOKE"
    RETENTION_DELETE = "RETENTION_DELETE"
    PARTY_UPDATE = "PARTY_UPDATE"


class AuditOutcome(str, Enum):
    SUCCESS = "SUCCESS"
    DENIED = "DENIED"
    FAILURE = "FAILURE"


class ConversationRole(str, Enum):
    USER = "USER"
    ASSISTANT = "ASSISTANT"
    SYSTEM = "SYSTEM"


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------
class ErrorCode(str, Enum):
    VALIDATION_ERROR = "VALIDATION_ERROR"
    UNSUPPORTED_FORMAT = "UNSUPPORTED_FORMAT"
    FILE_TOO_LARGE = "FILE_TOO_LARGE"
    FILE_NOT_FOUND = "FILE_NOT_FOUND"
    OCR_FAILED = "OCR_FAILED"
    OCR_LOW_QUALITY = "OCR_LOW_QUALITY"
    EXTRACTION_EMPTY = "EXTRACTION_EMPTY"
    CLASSIFICATION_LOW_CONFIDENCE = "CLASSIFICATION_LOW_CONFIDENCE"
    NO_ENTITIES_EXTRACTED = "NO_ENTITIES_EXTRACTED"
    EVIDENCE_MISMATCH = "EVIDENCE_MISMATCH"
    EVIDENCE_NOT_FOUND = "EVIDENCE_NOT_FOUND"
    LOW_CONFIDENCE_THRESHOLD = "LOW_CONFIDENCE_THRESHOLD"
    INSUFFICIENT_ENTITIES = "INSUFFICIENT_ENTITIES"
    UNAUTHORIZED_ACCESS = "UNAUTHORIZED_ACCESS"
    AUTH_CONTEXT_EXPIRED = "AUTH_CONTEXT_EXPIRED"
    AUTH_SIGNATURE_INVALID = "AUTH_SIGNATURE_INVALID"
    RETRIEVAL_FILTER_EMPTY = "RETRIEVAL_FILTER_EMPTY"
    CASE_ACCESS_DENIED = "CASE_ACCESS_DENIED"
    CROSS_TENANT_ACCESS_DENIED = "CROSS_TENANT_ACCESS_DENIED"
    NO_RELEVANT_SOURCES = "NO_RELEVANT_SOURCES"
    CITATION_UNRESOLVED = "CITATION_UNRESOLVED"
    ROUTING_FAILED = "ROUTING_FAILED"
    MODEL_TIMEOUT = "MODEL_TIMEOUT"
    MODEL_UNAVAILABLE = "MODEL_UNAVAILABLE"
    VECTOR_STORE_ERROR = "VECTOR_STORE_ERROR"
    DATABASE_ERROR = "DATABASE_ERROR"
    JOB_TIMEOUT = "JOB_TIMEOUT"
    JOB_CANCELLED = "JOB_CANCELLED"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    STALE_RESULT = "STALE_RESULT"
    REDACTION_FAILED = "REDACTION_FAILED"
    REDACTION_VERIFICATION_FAILED = "REDACTION_VERIFICATION_FAILED"
    DEADLINE_RULE_NOT_FOUND = "DEADLINE_RULE_NOT_FOUND"
    DEADLINE_CONFIRMATION_REQUIRED = "DEADLINE_CONFIRMATION_REQUIRED"
    INDEXING_FAILED = "INDEXING_FAILED"
    PROMPT_INJECTION_DETECTED = "PROMPT_INJECTION_DETECTED"
    # --- added to match the unified schema v1.0 section 11 (additive) ---
    PERMISSION_DENIED = "PERMISSION_DENIED"
    UNSUPPORTED_CONTRACT_VERSION = "UNSUPPORTED_CONTRACT_VERSION"
    FILE_TYPE_NOT_ALLOWED = "FILE_TYPE_NOT_ALLOWED"
    EMPTY_UPLOAD = "EMPTY_UPLOAD"
    DUPLICATE_DOCUMENT = "DUPLICATE_DOCUMENT"
    SESSION_REVOKED = "SESSION_REVOKED"
    ACCOUNT_LOCKED = "ACCOUNT_LOCKED"
    INVITATION_EXPIRED = "INVITATION_EXPIRED"
    INVITATION_REVOKED = "INVITATION_REVOKED"
    CROSS_CASE_RETRIEVAL_BLOCKED = "CROSS_CASE_RETRIEVAL_BLOCKED"
    REVIEW_LEVEL_INSUFFICIENT = "REVIEW_LEVEL_INSUFFICIENT"
    PARTIES_UNRESOLVED = "PARTIES_UNRESOLVED"
    REDACTION_CATEGORY_UNSUPPORTED = "REDACTION_CATEGORY_UNSUPPORTED"
    DEADLINE_ALREADY_VERIFIED = "DEADLINE_ALREADY_VERIFIED"
    RETENTION_POLICY_REQUIRED = "RETENTION_POLICY_REQUIRED"
    LEGAL_HOLD_ACTIVE = "LEGAL_HOLD_ACTIVE"


# ---------------------------------------------------------------------------
# Team-wide enums of section 4.7 that were missing (additive)
# ---------------------------------------------------------------------------
class ReviewLevel(str, Enum):
    """A required review *level*, never a status (F-01)."""

    PRELIMINARY_ACCEPTED = "PRELIMINARY_ACCEPTED"
    LAWYER_VERIFIED = "LAWYER_VERIFIED"


class Permission(str, Enum):
    """Closed permission set for FR-SEC-02 (F-02)."""

    CASE_VIEW = "CASE_VIEW"
    CASE_EDIT = "CASE_EDIT"
    CASE_ARCHIVE = "CASE_ARCHIVE"
    CASE_ASSIGN = "CASE_ASSIGN"
    DOCUMENT_UPLOAD = "DOCUMENT_UPLOAD"
    DOCUMENT_VIEW = "DOCUMENT_VIEW"
    DOCUMENT_DOWNLOAD = "DOCUMENT_DOWNLOAD"
    ENTITY_REVIEW_PRELIMINARY = "ENTITY_REVIEW_PRELIMINARY"
    ENTITY_REVIEW_FINAL = "ENTITY_REVIEW_FINAL"
    ANALYSIS_RUN = "ANALYSIS_RUN"
    CHAT_QUERY = "CHAT_QUERY"
    REDACTION_GENERATE = "REDACTION_GENERATE"
    EXPORT = "EXPORT"


class FileFormat(str, Enum):
    """FR-DOC-01 allowed upload formats."""

    PDF = "PDF"
    PNG = "PNG"
    JPG = "JPG"
    JPEG = "JPEG"


class NameMatchAlgorithm(str, Enum):
    EXACT = "EXACT"
    NORMALIZED_EXACT = "NORMALIZED_EXACT"
    JARO_WINKLER = "JARO_WINKLER"
    LEVENSHTEIN = "LEVENSHTEIN"


class RetentionAction(str, Enum):
    ARCHIVE = "ARCHIVE"
    SOFT_DELETE = "SOFT_DELETE"
    HARD_DELETE = "HARD_DELETE"


class NotificationType(str, Enum):
    DEADLINE_DUE = "DEADLINE_DUE"
    DEADLINE_CHANGED = "DEADLINE_CHANGED"
    JOB_FAILED = "JOB_FAILED"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    INVITATION_RECEIVED = "INVITATION_RECEIVED"
    ACCESS_REVOKED = "ACCESS_REVOKED"


class ExportFormat(str, Enum):
    PDF = "PDF"
    DOCX = "DOCX"
    JSON = "JSON"
