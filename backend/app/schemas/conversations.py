from typing import Literal

from pydantic import BaseModel, Field, field_validator

from backend.app.schemas.chat import ChatResponse


class ConversationCreateRequest(BaseModel):
    title: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
        description="Optional conversation title.",
    )

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = value.strip()
        if not value:
            raise ValueError("Conversation title cannot be empty.")
        return value


class ConversationRenameRequest(BaseModel):
    title: str = Field(
        min_length=1,
        max_length=200,
        description="New conversation title.",
    )

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Conversation title cannot be empty.")
        return value


class ConversationMessageRequest(BaseModel):
    message: str = Field(
        min_length=1,
        max_length=10000,
        description="Message to send in this conversation.",
    )

    @field_validator("message")
    @classmethod
    def validate_message(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Message cannot be empty.")
        return value


class ConversationVoiceRequest(BaseModel):
    audio_base64: str = Field(
        min_length=12,
        max_length=7_000_000,
    )


class ConversationResponse(BaseModel):
    id: int
    title: str
    created_at: str
    updated_at: str


class ConversationMessageResponse(BaseModel):
    id: int
    conversation_id: int
    role: Literal["user", "assistant"]
    content: str
    created_at: str


class ConversationChatResponse(ChatResponse):
    conversation_id: int
