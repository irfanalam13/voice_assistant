import base64
import binascii
import io
import sqlite3
import tempfile
from datetime import date as date_type
from pathlib import Path as FilePath
from typing import Annotated
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import (
    FastAPI,
    HTTPException,
    Path,
    Query,
    Response,
    status,
)
from fastapi.middleware.cors import CORSMiddleware
import soundfile as sf

from app.audio.speech_to_text import transcribe_audio

from app.memory import (
    DEFAULT_CONVERSATION_ID,
    create_conversation,
    delete_conversation,
    get_conversation,
    get_conversation_messages,
    list_conversations,
    rename_conversation,
)
from app import tasks
from app import reminders
from backend.app.schemas.chat import ChatRequest, ChatResponse
from backend.app.schemas.conversations import (
    ConversationChatResponse,
    ConversationCreateRequest,
    ConversationMessageRequest,
    ConversationMessageResponse,
    ConversationRenameRequest,
    ConversationResponse,
    ConversationVoiceRequest,
)
from backend.app.schemas.tasks import (
    TaskCreateRequest,
    TaskResponse,
    TaskUpdateRequest,
)
from backend.app.schemas.reminders import (
    ReminderCreateRequest,
    ReminderResponse,
    ReminderUpdateRequest,
    ReminderClaimResponse,
    ReminderRetryRequest,
    ReminderTokenRequest,
    ReminderDeliveryResult,
)
from app.planning.service import build_daily_briefing
from app.tools.desktop_control.controller import desktop_controller
from backend.app.services.chat import process_chat_message

app = FastAPI(
    title="IRRU API",
    description="Local-first API for IRRU, the personal AI assistant.",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Content-Type"],
)


MAX_VOICE_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_VOICE_DURATION_SECONDS = 30.0


@app.get("/api/v1/config/timezone")
def get_configured_timezone() -> dict[str, str]:
    import os

    timezone_name = os.getenv("IRRU_TIMEZONE", "Asia/Kathmandu").strip()
    try:
        ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError as error:
        raise HTTPException(
            status_code=500,
            detail=f"Configured timezone '{timezone_name}' is invalid.",
        ) from error
    return {"timezone": timezone_name}


@app.get("/api/v1/desktop/capabilities")
def desktop_capabilities_endpoint() -> dict:
    return desktop_controller.capabilities()


@app.get("/api/v1/desktop/status")
def desktop_status_endpoint() -> dict:
    return desktop_controller.status()


@app.post("/api/v1/desktop/stop")
def desktop_stop_endpoint() -> dict:
    return vars(desktop_controller.stop())


@app.get("/api/v1/planning/briefing")
def daily_briefing_endpoint(date: str | None = Query(default=None)) -> dict:
    if date is not None:
        try:
            parsed = date_type.fromisoformat(date)
        except ValueError as error:
            raise HTTPException(
                status_code=422,
                detail="Date must use YYYY-MM-DD format.",
            ) from error
        if parsed.isoformat() != date:
            raise HTTPException(
                status_code=422,
                detail="Date must use YYYY-MM-DD format.",
            )
    try:
        return build_daily_briefing(date)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@app.post("/api/v1/reminders", response_model=ReminderResponse, status_code=201)
def create_reminder_endpoint(request: ReminderCreateRequest) -> ReminderResponse:
    try:
        reminder = reminders.create_reminder(
            request.title,
            request.description,
            request.due_at,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except sqlite3.Error as error:
        raise HTTPException(status_code=500, detail="Reminder database operation failed.") from error
    return ReminderResponse(**reminder)


@app.get("/api/v1/reminders", response_model=list[ReminderResponse])
def list_reminders_endpoint(status: str | None = Query(default=None)) -> list[ReminderResponse]:
    try:
        return [ReminderResponse(**reminder) for reminder in reminders.list_reminders(status=status)]
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except sqlite3.Error as error:
        raise HTTPException(status_code=500, detail="Reminder database operation failed.") from error


@app.get("/api/v1/reminders/due", response_model=list[ReminderResponse])
def list_due_reminders_endpoint() -> list[ReminderResponse]:
    try:
        return [ReminderResponse(**reminder) for reminder in reminders.due_reminders()]
    except sqlite3.Error as error:
        raise HTTPException(status_code=500, detail="Reminder database operation failed.") from error


@app.get("/api/v1/reminders/{reminder_id}", response_model=ReminderResponse)
def get_reminder_endpoint(reminder_id: Annotated[int, Path(gt=0)]) -> ReminderResponse:
    reminder = reminders.get_reminder(reminder_id)
    if reminder is None:
        raise HTTPException(status_code=404, detail="Reminder not found.")
    return ReminderResponse(**reminder)


@app.patch("/api/v1/reminders/{reminder_id}", response_model=ReminderResponse)
def update_reminder_endpoint(
    reminder_id: Annotated[int, Path(gt=0)],
    request: ReminderUpdateRequest,
) -> ReminderResponse:
    try:
        due_at = (
            request.due_at
            if "due_at" in request.model_fields_set
            else reminders._UNSET
        )
        reminder = reminders.update_reminder(
            reminder_id,
            title=request.title,
            description=request.description,
            due_at=due_at,
            status=request.status,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except sqlite3.Error as error:
        raise HTTPException(status_code=500, detail="Reminder database operation failed.") from error
    if reminder is None:
        raise HTTPException(status_code=404, detail="Reminder not found.")
    return ReminderResponse(**reminder)


@app.post("/api/v1/reminders/{reminder_id}/cancel", response_model=ReminderResponse)
def cancel_reminder_endpoint(reminder_id: Annotated[int, Path(gt=0)]) -> ReminderResponse:
    reminder = reminders.cancel_reminder(reminder_id)
    if reminder is None:
        raise HTTPException(status_code=404, detail="Reminder not found.")
    return ReminderResponse(**reminder)


@app.post("/api/v1/reminders/{reminder_id}/delivered", response_model=ReminderResponse)
def deliver_reminder_endpoint(reminder_id: Annotated[int, Path(gt=0)]) -> ReminderResponse:
    reminder = reminders.claim_delivered(reminder_id)
    if reminder is None:
        raise HTTPException(status_code=404, detail="Reminder not found.")
    return ReminderResponse(**reminder)


@app.post("/api/v1/reminders/{reminder_id}/claim", response_model=ReminderClaimResponse)
def claim_reminder_endpoint(reminder_id: Annotated[int, Path(gt=0)]) -> ReminderClaimResponse:
    result = reminders.claim_reminder_delivery(reminder_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Reminder not found.")
    return ReminderClaimResponse(
        reminder=ReminderResponse(**result["reminder"]),
        claimed=result["claimed"],
        reason=result["reason"],
        claim_token=result.get("claim_token"),
    )


@app.post(
    "/api/v1/reminders/{reminder_id}/finalize",
    response_model=ReminderDeliveryResult,
)
def finalize_reminder_endpoint(
    reminder_id: Annotated[int, Path(gt=0)],
    request: ReminderTokenRequest,
) -> ReminderDeliveryResult:
    result = reminders.finalize_reminder_delivery(reminder_id, request.claim_token)
    return ReminderDeliveryResult(
        success=result["success"],
        reason=result["reason"],
        reminder=(
            ReminderResponse(**result["reminder"])
            if result.get("reminder") is not None
            else None
        ),
    )


@app.post(
    "/api/v1/reminders/{reminder_id}/release",
    response_model=ReminderDeliveryResult,
)
def release_reminder_endpoint(
    reminder_id: Annotated[int, Path(gt=0)],
    request: ReminderTokenRequest,
) -> ReminderDeliveryResult:
    result = reminders.release_reminder_delivery(reminder_id, request.claim_token)
    return ReminderDeliveryResult(
        success=result["success"],
        reason=result["reason"],
        reminder=(
            ReminderResponse(**result["reminder"])
            if result.get("reminder") is not None
            else None
        ),
    )


@app.post("/api/v1/reminders/{reminder_id}/retry", response_model=ReminderResponse)
def retry_reminder_endpoint(
    reminder_id: Annotated[int, Path(gt=0)],
    request: ReminderRetryRequest,
) -> ReminderResponse:
    raise HTTPException(
        status_code=410,
        detail="Legacy timestamp retry is disabled; use claim release.",
    )


@app.post("/api/v1/tasks", response_model=TaskResponse, status_code=201)
def create_task_endpoint(request: TaskCreateRequest) -> TaskResponse:
    try:
        task = tasks.create_task(
            title=request.title,
            description=request.description,
            priority=request.priority,
            due_at=request.due_at,
        )
        return TaskResponse(**task)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except sqlite3.Error as error:
        raise HTTPException(status_code=500, detail="Task database operation failed.") from error


@app.get("/api/v1/tasks", response_model=list[TaskResponse])
def list_tasks_endpoint(
    status: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
) -> list[TaskResponse]:
    try:
        return [
            TaskResponse(**task)
            for task in tasks.list_tasks(status=status, limit=limit)
        ]
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except sqlite3.Error as error:
        raise HTTPException(status_code=500, detail="Task database operation failed.") from error


@app.get("/api/v1/tasks/{task_id}", response_model=TaskResponse)
def get_task_endpoint(task_id: Annotated[int, Path(gt=0)]) -> TaskResponse:
    try:
        task = tasks.get_task(task_id)
    except sqlite3.Error as error:
        raise HTTPException(status_code=500, detail="Task database operation failed.") from error
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found.")
    return TaskResponse(**task)


@app.patch("/api/v1/tasks/{task_id}", response_model=TaskResponse)
def update_task_endpoint(
    task_id: Annotated[int, Path(gt=0)],
    request: TaskUpdateRequest,
) -> TaskResponse:
    try:
        due_at = (
            request.due_at
            if "due_at" in request.model_fields_set
            else tasks._UNSET
        )
        task = tasks.update_task(
            task_id,
            title=request.title,
            description=request.description,
            priority=request.priority,
            due_at=due_at,
            status=request.status,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except sqlite3.Error as error:
        raise HTTPException(status_code=500, detail="Task database operation failed.") from error
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found.")
    return TaskResponse(**task)


@app.post("/api/v1/tasks/{task_id}/complete", response_model=TaskResponse)
def complete_task_endpoint(
    task_id: Annotated[int, Path(gt=0)],
) -> TaskResponse:
    try:
        task = tasks.complete_task(task_id)
    except sqlite3.Error as error:
        raise HTTPException(status_code=500, detail="Task database operation failed.") from error
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found.")
    return TaskResponse(**task)


@app.delete("/api/v1/tasks/{task_id}")
def delete_task_endpoint(
    task_id: Annotated[int, Path(gt=0)],
    confirm: bool = Query(default=False),
) -> Response:
    if not confirm:
        raise HTTPException(
            status_code=409,
            detail="Explicit confirmation is required.",
        )
    try:
        deleted = tasks.delete_task(task_id)
    except sqlite3.Error as error:
        raise HTTPException(status_code=500, detail="Task database operation failed.") from error
    if not deleted:
        raise HTTPException(status_code=404, detail="Task not found.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _raise_api_error(error: Exception, detail: str) -> None:
    print(f"Conversation API request failed: {error}")
    raise HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail=detail,
    ) from error


def _require_conversation(conversation_id: int) -> dict:
    try:
        conversation = get_conversation(conversation_id)
    except Exception as error:
        _raise_api_error(error, "The conversation could not be retrieved.")

    if conversation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        )
    return conversation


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


@app.post(
    "/api/v1/conversations/{conversation_id}/voice",
    response_model=ConversationChatResponse,
    tags=["Chat", "Voice"],
)
def voice_chat(
    conversation_id: Annotated[int, Path(gt=0)],
    request: ConversationVoiceRequest,
) -> ConversationChatResponse:
    """Transcribe local WAV audio and process it in one conversation."""
    _require_conversation(conversation_id)
    try:
        audio_bytes = base64.b64decode(
            request.audio_base64,
            validate=True,
        )
    except (binascii.Error, ValueError) as error:
        raise HTTPException(
            status_code=422,
            detail="Voice audio encoding is invalid.",
        ) from error
    if not audio_bytes:
        raise HTTPException(
            status_code=422,
            detail="Voice audio cannot be empty.",
        )
    if len(audio_bytes) > MAX_VOICE_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail="Voice audio is too large.",
        )
    if not (
        len(audio_bytes) >= 12
        and audio_bytes[:4] == b"RIFF"
        and audio_bytes[8:12] == b"WAVE"
    ):
        raise HTTPException(
            status_code=422,
            detail="Voice upload must be a WAV file.",
        )

    temporary_path: FilePath | None = None
    try:
        audio_info = sf.info(io.BytesIO(audio_bytes))
        if audio_info.format != "WAV":
            raise HTTPException(
                status_code=422,
                detail="Voice upload must be a WAV file.",
            )
        if audio_info.channels != 1:
            raise HTTPException(
                status_code=422,
                detail="Voice audio must be mono.",
            )
        if audio_info.samplerate != 16000:
            raise HTTPException(
                status_code=422,
                detail="Voice audio must use a 16 kHz sample rate.",
            )
        if audio_info.duration > MAX_VOICE_DURATION_SECONDS:
            raise HTTPException(
                status_code=413,
                detail="Voice audio duration exceeds 30 seconds.",
            )
        audio, sample_rate = sf.read(
            io.BytesIO(audio_bytes),
            dtype="float32",
            always_2d=False,
        )
        if getattr(audio, "size", 0) == 0:
            raise HTTPException(
                status_code=422,
                detail="Voice audio cannot be empty.",
            )

        with tempfile.NamedTemporaryFile(
            suffix=".wav",
            delete=False,
        ) as temporary_file:
            temporary_path = FilePath(temporary_file.name)
        sf.write(
            temporary_path,
            audio,
            sample_rate,
            subtype="PCM_16",
        )
        message = transcribe_audio(temporary_path).strip()
        if not message:
            raise HTTPException(
                status_code=422,
                detail="No speech detected.",
            )
        result = process_chat_message(message, conversation_id)
        return ConversationChatResponse(**result)
    except HTTPException:
        raise
    except ValueError as error:
        if "No speech" in str(error):
            raise HTTPException(
                status_code=422,
                detail="No speech detected.",
            ) from error
        raise HTTPException(
            status_code=422,
            detail="Voice audio could not be processed.",
        ) from error
    except Exception as error:
        print(f"Voice chat processing failed: {error}")
        raise HTTPException(
            status_code=500,
            detail="The assistant could not process your voice message.",
        ) from error
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


@app.post(
    "/api/v1/conversations",
    response_model=ConversationResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Conversations"],
)
def create_conversation_endpoint(
    request: ConversationCreateRequest,
) -> ConversationResponse:
    try:
        return ConversationResponse(**create_conversation(request.title))
    except Exception as error:
        _raise_api_error(error, "The conversation could not be created.")


@app.get(
    "/api/v1/conversations",
    response_model=list[ConversationResponse],
    tags=["Conversations"],
)
def list_conversations_endpoint(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> list[ConversationResponse]:
    try:
        return [
            ConversationResponse(**conversation)
            for conversation in list_conversations(limit, offset)
        ]
    except Exception as error:
        _raise_api_error(error, "Conversations could not be listed.")


@app.get(
    "/api/v1/conversations/{conversation_id}",
    response_model=ConversationResponse,
    tags=["Conversations"],
)
def get_conversation_endpoint(
    conversation_id: Annotated[int, Path(gt=0)],
) -> ConversationResponse:
    return ConversationResponse(**_require_conversation(conversation_id))


@app.patch(
    "/api/v1/conversations/{conversation_id}",
    response_model=ConversationResponse,
    tags=["Conversations"],
)
def rename_conversation_endpoint(
    conversation_id: Annotated[int, Path(gt=0)],
    request: ConversationRenameRequest,
) -> ConversationResponse:
    _require_conversation(conversation_id)
    try:
        conversation = rename_conversation(conversation_id, request.title)
        if conversation is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Conversation not found.",
            )
        return ConversationResponse(**conversation)
    except HTTPException:
        raise
    except Exception as error:
        _raise_api_error(error, "The conversation could not be renamed.")


@app.delete(
    "/api/v1/conversations/{conversation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    tags=["Conversations"],
)
def delete_conversation_endpoint(
    conversation_id: Annotated[int, Path(gt=0)],
) -> Response:
    _require_conversation(conversation_id)
    if conversation_id == DEFAULT_CONVERSATION_ID:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The default conversation cannot be deleted.",
        )

    try:
        deleted = delete_conversation(conversation_id)
        if not deleted:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Conversation not found.",
            )
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    except HTTPException:
        raise
    except Exception as error:
        _raise_api_error(error, "The conversation could not be deleted.")


@app.get(
    "/api/v1/conversations/{conversation_id}/messages",
    response_model=list[ConversationMessageResponse],
    tags=["Conversations"],
)
def list_conversation_messages_endpoint(
    conversation_id: Annotated[int, Path(gt=0)],
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> list[ConversationMessageResponse]:
    _require_conversation(conversation_id)
    try:
        return [
            ConversationMessageResponse(**message)
            for message in get_conversation_messages(
                conversation_id,
                limit=limit,
                offset=offset,
            )
        ]
    except Exception as error:
        _raise_api_error(error, "Conversation messages could not be retrieved.")


@app.post(
    "/api/v1/conversations/{conversation_id}/messages",
    response_model=ConversationChatResponse,
    tags=["Conversations"],
)
def send_conversation_message_endpoint(
    conversation_id: Annotated[int, Path(gt=0)],
    request: ConversationMessageRequest,
) -> ConversationChatResponse:
    _require_conversation(conversation_id)
    try:
        result = process_chat_message(
            request.message,
            conversation_id=conversation_id,
        )
        return ConversationChatResponse(**result)
    except Exception as error:
        _raise_api_error(
            error,
            "The assistant could not process your message.",
        )
