"""Conversation history for the single assistant."""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from uuid import UUID

from pydantic import Field, model_validator

from app.shared.enums.statuses import AnswerStatus, ConversationRole, RagType
from app.shared.schemas.assistant import AnswerPart, RoutingMetadata
from app.shared.schemas.citations import CitationResolution
from app.shared.schemas.common import BaseSchema, IDMixin
from app.shared.schemas.member4 import RetrievalMetadata


class Conversation(IDMixin):
    organization_id: UUID
    case_id: Optional[UUID] = None
    user_id: UUID
    title: Optional[str] = None
    message_count: int = Field(default=0, ge=0)
    last_activity_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    archived: bool = False


class ConversationMessage(IDMixin):
    conversation_id: UUID
    role: ConversationRole
    content: str = Field(min_length=1)
    metadata: Dict[str, Any] = Field(default_factory=dict)


class AssistantMessage(ConversationMessage):
    role: ConversationRole = ConversationRole.ASSISTANT
    status: AnswerStatus
    answer_parts: List[AnswerPart] = Field(min_length=1)
    rag_used: List[RagType] = Field(default_factory=list)
    citations: CitationResolution = Field(default_factory=CitationResolution)
    retrieval_metadata: List[RetrievalMetadata] = Field(default_factory=list)
    routing_metadata: RoutingMetadata
    abstention_reason: Optional[str] = None
    model_info: Dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_assistant_message(self) -> "AssistantMessage":
        if self.role != ConversationRole.ASSISTANT:
            raise ValueError("AssistantMessage.role must be ASSISTANT")
        return self
