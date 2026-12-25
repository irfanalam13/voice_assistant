from app import assistant
from app.memory import DEFAULT_CONVERSATION_ID


def test_voice_assistant_keeps_default_conversation_call_pattern(monkeypatch):
    saved = []
    routed = {}

    monkeypatch.setattr(assistant, "initialize_memory", lambda: None)
    monkeypatch.setattr(assistant, "record_audio", lambda *args, **kwargs: "audio.wav")
    monkeypatch.setattr(assistant, "transcribe_audio", lambda _: "Hello Jarvis")
    monkeypatch.setattr(assistant, "get_recent_messages", lambda limit: [])

    def save_message(role, content):
        saved.append((role, content))
        return len(saved)

    monkeypatch.setattr(assistant, "save_message", save_message)
    monkeypatch.setattr(assistant, "extract_facts", lambda _: [])
    monkeypatch.setattr(assistant, "get_total_messages", lambda: len(saved))
    monkeypatch.setattr(assistant, "speak", lambda _: None)

    def route_request(
        question,
        *,
        history,
        current_message_id,
        conversation_id,
    ):
        routed["conversation_id"] = conversation_id
        return {
            "status": "NOT_PERSONAL",
            "response": "Hello!",
        }

    monkeypatch.setattr(assistant, "route_request", route_request)

    assert assistant.run_voice_assistant() == "Hello!"
    assert saved == [
        ("user", "Hello Jarvis"),
        ("assistant", "Hello!"),
    ]
    assert routed["conversation_id"] == DEFAULT_CONVERSATION_ID
