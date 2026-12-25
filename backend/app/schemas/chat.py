from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    message: str = Field(
        min_length=1,
        max_length=10000,
        description="Message to send to the personal AI assistant.",
    )


class ChatResponse(BaseModel):
    status: str
    response: str
    user_message_id: int
    assistant_message_id: int
