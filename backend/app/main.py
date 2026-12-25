from fastapi import FastAPI, HTTPException

from backend.app.schemas.chat import ChatRequest, ChatResponse
from backend.app.services.chat import process_chat_message


app = FastAPI(
    title="Personal AI Assistant API",
    description="Local-first API for the personal AI assistant.",
    version="0.1.0",
)


@app.get("/health", tags=["Health"])
def health_check() -> dict[str, str]:
    """Check whether the backend API is running."""
    return {
        "status": "ok",
        "service": "personal-ai-assistance-api",
    }


@app.post(
    "/api/v1/chat",
    response_model=ChatResponse,
    tags=["Chat"],
)
def chat(request: ChatRequest) -> ChatResponse:
    """Send a text message to the personal AI assistant."""

    message = request.message.strip()

    if not message:
        raise HTTPException(
            status_code=422,
            detail="Message cannot be empty.",
        )

    try:
        result = process_chat_message(message)
        return ChatResponse(**result)

    except Exception as error:
        print(f"Chat processing failed: {error}")

        raise HTTPException(
            status_code=500,
            detail="The assistant could not process your message.",
        ) from error
