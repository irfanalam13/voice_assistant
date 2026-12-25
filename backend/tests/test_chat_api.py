from fastapi.testclient import TestClient

from backend.app.main import app


client = TestClient(app)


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
