import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import memory
from backend.app import main
from backend.app.main import app
from backend.app.services import chat as chat_service


@pytest.fixture
def api_client(tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "DATABASE_PATH", tmp_path / "api.db")
    monkeypatch.setattr(memory, "generate_embedding", lambda _: [1.0, 0.0])
    monkeypatch.setattr(chat_service, "extract_facts", lambda _: [])
    monkeypatch.setattr(
        chat_service,
        "route_request",
        lambda message, **kwargs: {
            "status": "NOT_PERSONAL",
            "response": f"Reply to: {message}",
        },
    )
    memory.initialize_memory()
    return TestClient(app)


def test_conversation_create_list_get_rename_and_delete(api_client):
    created = api_client.post(
        "/api/v1/conversations",
        json={"title": "Project discussion"},
    )

    assert created.status_code == 201
    conversation = created.json()
    assert conversation["title"] == "Project discussion"
    assert set(conversation) == {
        "id",
        "title",
        "created_at",
        "updated_at",
    }

    listed = api_client.get("/api/v1/conversations")
    assert listed.status_code == 200
    assert conversation in listed.json()

    fetched = api_client.get(f"/api/v1/conversations/{conversation['id']}")
    assert fetched.status_code == 200
    assert fetched.json() == conversation

    renamed = api_client.patch(
        f"/api/v1/conversations/{conversation['id']}",
        json={"title": "Renamed discussion"},
    )
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "Renamed discussion"

    deleted = api_client.delete(
        f"/api/v1/conversations/{conversation['id']}"
    )
    assert deleted.status_code == 204
    assert api_client.get(
        f"/api/v1/conversations/{conversation['id']}"
    ).status_code == 404


def test_conversation_pagination_and_input_validation(api_client):
    first = api_client.post(
        "/api/v1/conversations",
        json={"title": "First"},
    ).json()
    second = api_client.post(
        "/api/v1/conversations",
        json={"title": "Second"},
    ).json()

    page_one = api_client.get("/api/v1/conversations?limit=1&offset=0")
    page_two = api_client.get("/api/v1/conversations?limit=1&offset=1")
    assert page_one.status_code == 200
    assert page_two.status_code == 200
    assert page_one.json()[0]["id"] == second["id"]
    assert page_two.json()[0]["id"] == first["id"]

    assert api_client.get("/api/v1/conversations?limit=0").status_code == 422
    assert api_client.get("/api/v1/conversations?offset=-1").status_code == 422
    assert api_client.get("/api/v1/conversations?limit=101").status_code == 422

    assert api_client.post(
        "/api/v1/conversations",
        json={"title": "  "},
    ).status_code == 422
    assert api_client.post(
        "/api/v1/conversations",
        json={"title": "t" * 201},
    ).status_code == 422
    assert api_client.patch(
        f"/api/v1/conversations/{first['id']}",
        json={"title": "  "},
    ).status_code == 422
    assert api_client.get("/api/v1/conversations/0").status_code == 422


def test_default_conversation_cannot_be_deleted(api_client):
    response = api_client.delete(
        f"/api/v1/conversations/{memory.DEFAULT_CONVERSATION_ID}"
    )

    assert response.status_code == 409
    assert response.json()["detail"] == (
        "The default conversation cannot be deleted."
    )


def test_unknown_conversations_return_404_for_crud_and_messages(api_client):
    assert api_client.get("/api/v1/conversations/999").status_code == 404
    assert api_client.patch(
        "/api/v1/conversations/999",
        json={"title": "Missing"},
    ).status_code == 404
    assert api_client.delete("/api/v1/conversations/999").status_code == 404
    assert api_client.get(
        "/api/v1/conversations/999/messages"
    ).status_code == 404
    assert api_client.post(
        "/api/v1/conversations/999/messages",
        json={"message": "Hello"},
    ).status_code == 404


def test_conversation_messages_are_paginated_and_chat_saves_both_replies(
    api_client,
):
    conversation = api_client.post(
        "/api/v1/conversations",
        json={"title": "API chat"},
    ).json()
    conversation_id = conversation["id"]

    sent = api_client.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        json={"message": "How does SQLite work?"},
    )

    assert sent.status_code == 200
    response_body = sent.json()
    assert response_body["conversation_id"] == conversation_id
    assert response_body["response"] == "Reply to: How does SQLite work?"
    assert response_body["user_message_id"] != response_body[
        "assistant_message_id"
    ]

    messages = api_client.get(
        f"/api/v1/conversations/{conversation_id}/messages"
    )
    assert messages.status_code == 200
    assert [item["role"] for item in messages.json()] == [
        "user",
        "assistant",
    ]
    assert [item["id"] for item in messages.json()] == [
        response_body["user_message_id"],
        response_body["assistant_message_id"],
    ]
    assert all(item["conversation_id"] == conversation_id for item in messages.json())
    assert api_client.get(
        f"/api/v1/conversations/{conversation_id}/messages?limit=0"
    ).status_code == 422

    empty = api_client.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        json={"message": " "},
    )
    assert empty.status_code == 422
    too_long = api_client.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        json={"message": "m" * 10001},
    )
    assert too_long.status_code == 422


def test_chat_service_isolates_history_and_routes_semantic_scope(
    api_client, monkeypatch
):
    first = api_client.post(
        "/api/v1/conversations",
        json={"title": "First context"},
    ).json()
    second = api_client.post(
        "/api/v1/conversations",
        json={"title": "Second context"},
    ).json()

    memory.save_message("user", "First conversation history", first["id"])
    memory.save_message("user", "Second conversation history", second["id"])

    observed = {}

    def inspect_route(message, *, history, current_message_id, conversation_id):
        observed["history"] = history
        observed["conversation_id"] = conversation_id
        return {"status": "NOT_PERSONAL", "response": "Scoped answer"}

    monkeypatch.setattr(chat_service, "route_request", inspect_route)
    response = api_client.post(
        f"/api/v1/conversations/{first['id']}/messages",
        json={"message": "Continue this thread"},
    )

    assert response.status_code == 200
    assert observed["conversation_id"] == first["id"]
    assert [message["content"] for message in observed["history"]] == [
        "First conversation history",
    ]

    first_messages = api_client.get(
        f"/api/v1/conversations/{first['id']}/messages"
    ).json()
    second_messages = api_client.get(
        f"/api/v1/conversations/{second['id']}/messages"
    ).json()
    assert first_messages[-1]["content"] == "Scoped answer"
    assert len(second_messages) == 1


@pytest.mark.parametrize(
    "internal_error",
    [
        sqlite3.OperationalError("sensitive database detail"),
        ValueError("sensitive internal detail"),
    ],
)
def test_internal_errors_do_not_leak_to_api_clients(
    api_client,
    monkeypatch,
    internal_error,
):
    def fail_listing(limit, offset):
        raise internal_error

    monkeypatch.setattr(main, "list_conversations", fail_listing)
    response = api_client.get("/api/v1/conversations")

    assert response.status_code == 500
    assert response.json() == {
        "detail": "Conversations could not be listed."
    }
    assert "sensitive database detail" not in response.text
