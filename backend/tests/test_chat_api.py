from fastapi.testclient import TestClient
import numpy as np
import base64
import wave
from io import BytesIO
from types import SimpleNamespace

import pytest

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
    wav_bytes = BytesIO()
    with wave.open(wav_bytes, "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(16000)
        wav_file.writeframes(b"\0\0" * 160)
    encoded = base64.b64encode(wav_bytes.getvalue()).decode("ascii")

    monkeypatch.setattr(
        "backend.app.main.sf.read",
        lambda *args, **kwargs: (
            np.zeros(160, dtype=np.float32),
            16000,
        ),
    )
    monkeypatch.setattr(
        "backend.app.main.sf.info",
        lambda *args, **kwargs: SimpleNamespace(
            format="WAV",
            channels=1,
            samplerate=16000,
            duration=0.01,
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
        json={"audio_base64": encoded},
    )

    assert response.status_code == 200
    assert response.json()["conversation_id"] == 7
    assert response.json()["response"] == "Voice reply"


def test_voice_chat_rejects_non_wav(monkeypatch):
    monkeypatch.setattr(
        "backend.app.main._require_conversation",
        lambda conversation_id: {"id": conversation_id},
    )
    payload = base64.b64encode(b"not-a-wav!!!").decode("ascii")

    response = client.post(
        "/api/v1/conversations/7/voice",
        json={"audio_base64": payload},
    )

    assert response.status_code == 422
    assert "WAV" in response.json()["detail"]


@pytest.mark.parametrize(
    ("channels", "sample_rate", "duration", "expected_status"),
    [
        (2, 16000, 1.0, 422),
        (1, 8000, 1.0, 422),
        (1, 16000, 31.0, 413),
    ],
)
def test_voice_chat_validates_wav_format(
    monkeypatch,
    channels,
    sample_rate,
    duration,
    expected_status,
):
    monkeypatch.setattr(
        "backend.app.main._require_conversation",
        lambda conversation_id: {"id": conversation_id},
    )
    wav_bytes = BytesIO()
    with wave.open(wav_bytes, "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(16000)
        wav_file.writeframes(b"\0\0" * 160)
    monkeypatch.setattr(
        "backend.app.main.sf.info",
        lambda *args, **kwargs: SimpleNamespace(
            format="WAV",
            channels=channels,
            samplerate=sample_rate,
            duration=duration,
        ),
    )

    response = client.post(
        "/api/v1/conversations/7/voice",
        json={
            "audio_base64": base64.b64encode(
                wav_bytes.getvalue()
            ).decode("ascii")
        },
    )

    assert response.status_code == expected_status


def test_chat_endpoint_returns_assistant_response(monkeypatch):
    def fake_process_chat_message(message):
        assert message == "Hello IRRU"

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
        json={"message": "Hello IRRU"},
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
