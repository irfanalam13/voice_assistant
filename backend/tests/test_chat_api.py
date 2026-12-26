from fastapi.testclient import TestClient
import numpy as np
import base64

from backend.app.main import app


client = TestClient(app)


def test_voice_chat_endpoint_transcribes_and_processes_in_conversation(
    monkeypatch,
):
    monkeypatch.setattr(
        "backend.app.main._require_conversation",
        lambda conversation_id: {"id": conversation_id},
    )
    monkeypatch.setattr(
        "backend.app.main.get_conversation",
        lambda conversation_id: {
            "id": conversation_id,
            "title": "Voice",
        },
    )
    monkeypatch.setattr(
        "backend.app.main.sf.read",
        lambda *args, **kwargs: (
            np.zeros(160, dtype=np.float32),
            16000,
        ),
    )
    monkeypatch.setattr(
        "backend.app.main.sf.write",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(
        "backend.app.main.transcribe_audio",
        lambda path: "Voice question",
    )

    def fake_process(message, conversation_id):
        assert message == "Voice question"
        assert conversation_id == 7
        return {
            "status": "NOT_PERSONAL",
            "response": "Voice reply",
            "conversation_id": 7,
            "user_message_id": 201,
            "assistant_message_id": 202,
        }

    monkeypatch.setattr(
        "backend.app.main.process_chat_message",
        fake_process,
    )

    response = client.post(
        "/api/v1/conversations/7/voice",
        json={"audio_base64": base64.b64encode(b"RIFF").decode("ascii")},
    )

    assert response.status_code == 200
    assert response.json()["conversation_id"] == 7
    assert response.json()["response"] == "Voice reply"


def test_chat_endpoint_returns_assistant_response(monkeypatch):
    def fake_process_chat_message(message):
        assert message == "Hello Jarvis"

        return {
            "status": "NOT_PERSONAL",
            "response": "Hello! How can I help?",
            "user_message_id": 101,
            "assistant_message_id": 102,
        }

    monkeypatch.setattr(
        "backend.app.main.process_chat_message",
        fake_process_chat_message,
    )

    response = client.post(
        "/api/v1/chat",
        json={"message": "Hello Jarvis"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "status": "NOT_PERSONAL",
        "response": "Hello! How can I help?",
        "user_message_id": 101,
        "assistant_message_id": 102,
    }


def test_chat_endpoint_rejects_empty_message():
    response = client.post(
        "/api/v1/chat",
        json={"message": "   "},
    )

    assert response.status_code == 422


def test_chat_endpoint_rejects_missing_message():
    response = client.post(
        "/api/v1/chat",
        json={},
    )

    assert response.status_code == 422
