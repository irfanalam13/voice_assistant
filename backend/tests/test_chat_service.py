import pytest

from backend.app.services import chat as chat_service


def test_process_chat_message_uses_existing_assistant_pipeline(monkeypatch):
    calls = []

    monkeypatch.setattr(
        chat_service,
        "initialize_memory",
        lambda: calls.append("initialize"),
    )
    monkeypatch.setattr(
        chat_service,
        "get_conversation",
        lambda conversation_id: {
            "id": conversation_id,
            "title": "Test",
        },
    )
    monkeypatch.setattr(
        chat_service,
        "get_recent_messages",
        lambda limit, conversation_id: (
            calls.append(("history", limit, conversation_id)) or []
        ),
    )

    def fake_save_message(role, content, conversation_id):
        calls.append(("save", role, content, conversation_id))
        return 11 if role == "user" else 12

    monkeypatch.setattr(chat_service, "save_message", fake_save_message)

    monkeypatch.setattr(
        chat_service,
        "extract_facts",
        lambda message: [],
    )

    def fake_route_request(
        message,
        history,
        current_message_id,
        conversation_id,
    ):
        calls.append(("route", message, current_message_id, conversation_id))
        return {
            "status": "NOT_PERSONAL",
            "response": "Hello! How can I help?",
        }

    monkeypatch.setattr(chat_service, "route_request", fake_route_request)

    result = chat_service.process_chat_message(
        "  Hello IRRU  ",
        conversation_id=17,
    )

    assert result == {
        "status": "NOT_PERSONAL",
        "response": "Hello! How can I help?",
        "conversation_id": 17,
        "user_message_id": 11,
        "assistant_message_id": 12,
    }

    assert calls[0] == "initialize"
    assert calls[1] == ("history", 10, 17)
    assert     ("save", "user", "Hello IRRU", 17) in calls
    assert     ("route", "Hello IRRU", 11, 17) in calls
    assert ("save", "assistant", "Hello! How can I help?", 17) in calls


def test_fact_extraction_failure_does_not_stop_chat(monkeypatch):
    monkeypatch.setattr(chat_service, "initialize_memory", lambda: None)
    monkeypatch.setattr(
        chat_service,
        "get_conversation",
        lambda conversation_id: {"id": conversation_id},
    )
    monkeypatch.setattr(
        chat_service,
        "get_recent_messages",
        lambda limit, conversation_id: [],
    )
    monkeypatch.setattr(
        chat_service,
        "save_message",
        lambda role, content, conversation_id: (
            1 if role == "user" else 2
        ),
    )

    def fail_extraction(message):
        raise RuntimeError("Ollama unavailable")

    monkeypatch.setattr(chat_service, "extract_facts", fail_extraction)

    monkeypatch.setattr(
        chat_service,
        "route_request",
        lambda *args, **kwargs: {
            "status": "NOT_PERSONAL",
            "response": "I am still working.",
        },
    )

    result = chat_service.process_chat_message("Hello")

    assert result["response"] == "I am still working."
    assert result["user_message_id"] == 1
    assert result["assistant_message_id"] == 2
    assert result["conversation_id"] == chat_service.DEFAULT_CONVERSATION_ID


def test_empty_message_is_rejected():
    with pytest.raises(ValueError, match="Message cannot be empty"):
        chat_service.process_chat_message("   ")


def test_unknown_conversation_is_rejected_before_processing(monkeypatch):
    monkeypatch.setattr(chat_service, "initialize_memory", lambda: None)
    monkeypatch.setattr(chat_service, "get_conversation", lambda _: None)

    with pytest.raises(ValueError, match="Conversation does not exist"):
        chat_service.process_chat_message("Hello", conversation_id=42)
