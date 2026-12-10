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
