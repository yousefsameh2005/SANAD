"""Single import surface for every SANAD AI contract.

The team should import from `app.shared.schemas` (or the specific module) and
never redefine a contract locally.
"""

from app.shared.enums.statuses import *  # noqa: F401,F403

from app.shared.schemas.common import (
    BaseSchema,
    ContractSchema,
    CorrelationMixin,
    ErrorDetail,
    IDMixin,
    JobErrorDetail,
    Page,
    Pagination,
    TimestampMixin,
)
from app.shared.schemas.documents import (
    BBox,
    Document,
    DocumentChunk,
    DocumentChunkReference,
    DocumentMetadata,
    DocumentPage,
    DocumentVersion,
    TextBlock,
    TextSpan,
)
from app.shared.schemas.evidence import (
    Evidence,
    EvidenceBase,
    EvidenceReference,
    ExtractionProvenance,
    SourceLocation,
)
from app.shared.schemas.entities import (
    EntityExtractionBatch,
    EntityReview,
    ExtractedEntity,
    NormalizedValue,
)
from app.shared.schemas.findings import AnalysisRun, Finding, VerificationResult
from app.shared.schemas.citations import (
    CaseCitation,
    CitationResolution,
    CitationVerificationResult,
    LegalCitation,
)
from app.shared.schemas.auth import (
    AuthContext,
    AuthorizedDocumentVersion,
    RetrievalAuthFilter,
)
from app.shared.schemas.identity import (
    Case,
    CaseMember,
    Organization,
    OrganizationInvitation,
    OrganizationMember,
    User,
)
from app.shared.schemas.jobs import (
    Job,
    JobBase,
    JobCreate,
    JobStatusResponse,
    JobStepProgress,
)
from app.shared.schemas.member1 import (
    Member1Error,
    Member1Input,
    Member1Output,
    Member1Result,
    PageOutput,
    TextBlockOutput,
)
from app.shared.schemas.member2 import (
    Member2Error,
    Member2Input,
    Member2Output,
    Member2Result,
)
from app.shared.schemas.member3 import (
    CaseDocumentSnapshot,
    Member3Error,
    Member3Input,
    Member3Output,
    Member3Result,
    ReviewSnapshot,
)
from app.shared.schemas.member4 import (
    CaseRAGIngestInput,
    CaseRAGIngestOutput,
    LegalRAGIngestInput,
    LegalRAGIngestOutput,
    PageText,
    RetrievalMetadata,
    RetrievalRequest,
    RetrievalResponse,
)
from app.shared.schemas.assistant import (
    AnswerPart,
    AssistantRequest,
    AssistantResponse,
    RoutingMetadata,
)
from app.shared.schemas.conversations import (
    AssistantMessage,
    Conversation,
    ConversationMessage,
)
from app.shared.schemas.approval import (
    FactApproval,
    FactStateTransition,
    FactUpdateRequest,
    FactUpdateResult,
)
from app.shared.schemas.redaction import (
    RedactionPreviewRequest,
    RedactionPreviewResponse,
    RedactionRegion,
    RedactionRequest,
    RedactionResponse,
    RedactionVerification,
)
from app.shared.schemas.deadlines import (
    DeadlineCandidate,
    DeadlineConfirmationRequest,
    DeadlineConfirmationResponse,
    DeadlineExtractionRequest,
    DeadlineExtractionResponse,
    DeadlineRule,
)
from app.shared.schemas.audit import AuditEvent

__all__ = [
    # common
    "BaseSchema",
    "ContractSchema",
    "CorrelationMixin",
    "ErrorDetail",
    "IDMixin",
    "JobErrorDetail",
    "Page",
    "Pagination",
    "TimestampMixin",
    # documents
    "BBox",
    "Document",
    "DocumentChunk",
    "DocumentChunkReference",
    "DocumentMetadata",
    "DocumentPage",
    "DocumentVersion",
    "TextBlock",
    "TextSpan",
    # evidence
    "Evidence",
    "EvidenceBase",
    "EvidenceReference",
    "ExtractionProvenance",
    "SourceLocation",
    # entities
    "EntityExtractionBatch",
    "EntityReview",
    "ExtractedEntity",
    "NormalizedValue",
    # findings
    "AnalysisRun",
    "Finding",
    "VerificationResult",
    # citations
    "CaseCitation",
    "CitationResolution",
    "CitationVerificationResult",
    "LegalCitation",
    # auth
    "AuthContext",
    "AuthorizedDocumentVersion",
    "RetrievalAuthFilter",
    # identity
    "Case",
    "CaseMember",
    "Organization",
    "OrganizationInvitation",
    "OrganizationMember",
    "User",
    # jobs
    "Job",
    "JobBase",
    "JobCreate",
    "JobStatusResponse",
    "JobStepProgress",
    # member 1
    "Member1Error",
    "Member1Input",
    "Member1Output",
    "Member1Result",
    "PageOutput",
    "TextBlockOutput",
    # member 2
    "Member2Error",
    "Member2Input",
    "Member2Output",
    "Member2Result",
    # member 3
    "CaseDocumentSnapshot",
    "Member3Error",
    "Member3Input",
    "Member3Output",
    "Member3Result",
    "ReviewSnapshot",
    # member 4
    "CaseRAGIngestInput",
    "CaseRAGIngestOutput",
    "LegalRAGIngestInput",
    "LegalRAGIngestOutput",
    "PageText",
    "RetrievalMetadata",
    "RetrievalRequest",
    "RetrievalResponse",
    # assistant
    "AnswerPart",
    "AssistantRequest",
    "AssistantResponse",
    "RoutingMetadata",
    # conversations
    "AssistantMessage",
    "Conversation",
    "ConversationMessage",
    # approval
    "FactApproval",
    "FactStateTransition",
    "FactUpdateRequest",
    "FactUpdateResult",
    # redaction
    "RedactionPreviewRequest",
    "RedactionPreviewResponse",
    "RedactionRegion",
    "RedactionRequest",
    "RedactionResponse",
    "RedactionVerification",
    # deadlines
    "DeadlineCandidate",
    "DeadlineConfirmationRequest",
    "DeadlineConfirmationResponse",
    "DeadlineExtractionRequest",
    "DeadlineExtractionResponse",
    "DeadlineRule",
    # audit
    "AuditEvent",
]

# ---------------------------------------------------------------------------
# Additions completing unified schema v1.0 (sections 5.10, 5.11, 18-20). Nothing
# above this line was changed.
# ---------------------------------------------------------------------------
from app.shared.schemas.assistant import AnswerSegment
from app.shared.schemas.legal_corpus import (
    LegalSource,
    LegalArticle,
    find_duplicate_articles,
)
from app.shared.schemas.parties import (
    Party,
    is_valid_national_id,
)
from app.shared.schemas.rules import (
    NameMatch,
    DEFAULT_SEVERITY,
    NAME_MATCH_THRESHOLD,
    NAME_REVIEW_FLOOR,
    normalize_arabic_name,
    name_match_decision,
    validate_rule_identity,
)
from app.shared.schemas.permissions import (
    StrictAuthContext,
    permissions_ceiling,
    exceeds_ceiling,
    FIRM_ROLE_CEILING,
    ALL_PERMISSIONS,
)
from app.shared.schemas.upload import (
    UploadPolicy,
    check_upload,
    detect_format,
    MAX_UPLOAD_BYTES,
    UPLOAD_ERROR_HTTP,
)
from app.shared.schemas.job_payloads import (
    DocumentProcessingPayload,
    ReindexRequest,
    ReindexResult,
    DeadlineExtractionInput,
    DeadlineExtractionOutput,
    TypedJobCreate,
    JOB_MODELS,
    validate_job_payload,
    validate_job_result,
)
from app.shared.schemas.rest_api import (
    ApiError,
    PageMeta,
    Paginated,
    validate_password_policy,
    RegisterRequest,
    LoginRequest,
    TokenResponse,
    PasswordResetRequest,
    PasswordResetConfirm,
    LoginFailure,
    SessionRevoked,
    OrganizationCreateRequest,
    InviteMemberRequest,
    AcceptInvitationRequest,
    UpdateMemberRoleRequest,
    MemberSummary,
    OrganizationSettings,
    DeadlineSummary,
    CaseCreateRequest,
    CaseUpdateRequest,
    CaseArchiveRequest,
    CaseAssignmentRequest,
    CaseSummary,
    CaseMemberSummary,
    DocumentUploadResponse,
    ProfileUpdateRequest,
    SavedItem,
    SavedSearch,
    SavedItemsResponse,
    DashboardSummary,
    ExportRequest,
    ExportResponse,
    RetentionPolicy,
    DeletionRequest,
    DeletionResponse,
    check_deletion_allowed,
    Notification,
    NotificationPreference,
    notification_type_for_deadline,
)

__all__ = list(__all__) + [
    "AnswerSegment",
    "LegalSource",
    "LegalArticle",
    "find_duplicate_articles",
    "Party",
    "is_valid_national_id",
    "NameMatch",
    "DEFAULT_SEVERITY",
    "NAME_MATCH_THRESHOLD",
    "NAME_REVIEW_FLOOR",
    "normalize_arabic_name",
    "name_match_decision",
    "validate_rule_identity",
    "StrictAuthContext",
    "permissions_ceiling",
    "exceeds_ceiling",
    "FIRM_ROLE_CEILING",
    "ALL_PERMISSIONS",
    "UploadPolicy",
    "check_upload",
    "detect_format",
    "MAX_UPLOAD_BYTES",
    "UPLOAD_ERROR_HTTP",
    "DocumentProcessingPayload",
    "ReindexRequest",
    "ReindexResult",
    "DeadlineExtractionInput",
    "DeadlineExtractionOutput",
    "TypedJobCreate",
    "JOB_MODELS",
    "validate_job_payload",
    "validate_job_result",
    "ApiError",
    "PageMeta",
    "Paginated",
    "validate_password_policy",
    "RegisterRequest",
    "LoginRequest",
    "TokenResponse",
    "PasswordResetRequest",
    "PasswordResetConfirm",
    "LoginFailure",
    "SessionRevoked",
    "OrganizationCreateRequest",
    "InviteMemberRequest",
    "AcceptInvitationRequest",
    "UpdateMemberRoleRequest",
    "MemberSummary",
    "OrganizationSettings",
    "DeadlineSummary",
    "CaseCreateRequest",
    "CaseUpdateRequest",
    "CaseArchiveRequest",
    "CaseAssignmentRequest",
    "CaseSummary",
    "CaseMemberSummary",
    "DocumentUploadResponse",
    "ProfileUpdateRequest",
    "SavedItem",
    "SavedSearch",
    "SavedItemsResponse",
    "DashboardSummary",
    "ExportRequest",
    "ExportResponse",
    "RetentionPolicy",
    "DeletionRequest",
    "DeletionResponse",
    "check_deletion_allowed",
    "Notification",
    "NotificationPreference",
    "notification_type_for_deadline",
]
