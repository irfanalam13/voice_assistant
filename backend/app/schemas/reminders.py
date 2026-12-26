from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


ReminderStatus = Literal["pending", "delivered", "cancelled"]


class ReminderCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    description: str = Field(default="", max_length=5000)
    due_at: datetime

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Reminder title cannot be empty.")
        return value

    @field_validator("due_at")
    @classmethod
    def validate_due_at(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Due date must include a timezone.")
        return value


class ReminderUpdateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=300)
    description: str | None = Field(default=None, max_length=5000)
    due_at: datetime | None = None
    status: ReminderStatus | None = None

    @model_validator(mode="after")
    def reject_cleared_due_at(self):
        if "due_at" in self.model_fields_set and self.due_at is None:
            raise ValueError("Reminder due_at cannot be cleared; provide a timezone-aware due date.")
        return self

    @field_validator("due_at")
    @classmethod
    def validate_due_at(cls, value: datetime | None) -> datetime | None:
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("Due date must include a timezone.")
        return value


class ReminderResponse(BaseModel):
    id: int
    title: str
    description: str
    due_at: str
    status: ReminderStatus
    created_at: str
    updated_at: str
    delivered_at: str | None


class ReminderClaimResponse(BaseModel):
    reminder: ReminderResponse
    claimed: bool
    reason: str | None = None
    claim_token: str | None = None


class ReminderRetryRequest(BaseModel):
    delivered_at: str = Field(min_length=1)


class ReminderTokenRequest(BaseModel):
    claim_token: str = Field(min_length=16, max_length=256)

    @field_validator("claim_token")
    @classmethod
    def validate_claim_token(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Claim token cannot be empty.")
        return value


class ReminderDeliveryResult(BaseModel):
    success: bool
    reason: str | None = None
    reminder: ReminderResponse | None = None
