import json
import sqlite3

import pytest

from app import memory


@pytest.fixture
def memory_db(tmp_path, monkeypatch):
    db_path = tmp_path / "test_memory.db"
    monkeypatch.setattr(memory, "DATABASE_PATH", db_path)

    with sqlite3.connect(db_path) as connection:
        connection.execute("""
            CREATE TABLE conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        connection.execute("""
            CREATE TABLE embeddings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id INTEGER NOT NULL UNIQUE,
                vector TEXT NOT NULL,
                model TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)

    return db_path


def add_message(db_path, role, content, vector=None):
    with sqlite3.connect(db_path) as connection:
        cursor = connection.execute(
            """
            INSERT INTO conversations (role, content, created_at)
            VALUES (?, ?, ?)
            """,
            (role, content, "2026-12-24T00:00:00+00:00"),
        )
        message_id = cursor.lastrowid

        if vector is not None:
            connection.execute(
                """
                INSERT INTO embeddings
                (conversation_id, vector, model, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (
                    message_id,
                    json.dumps(vector),
                    "test-model",
                    "2026-12-24T00:00:00+00:00",
                ),
            )

    return message_id


def test_search_returns_matching_user_and_assistant_exchange(
    memory_db, monkeypatch
):
    add_message(memory_db, "user", "How do I use Django?", [1.0, 0.0])
    add_message(memory_db, "assistant", "Django is a Python web framework.")

    monkeypatch.setattr(
        memory, "generate_embedding", lambda _: [1.0, 0.0]
    )

    results = memory.search_conversation_pairs("Django framework")

    assert len(results) == 1
    assert results[0]["user_message"] == "How do I use Django?"
    assert results[0]["assistant_message"] == (
        "Django is a Python web framework."
    )
    assert results[0]["similarity"] == 1.0


def test_search_does_not_pair_with_an_unrelated_assistant_message(
    memory_db, monkeypatch
):
    add_message(memory_db, "user", "First question", [1.0, 0.0])
    add_message(memory_db, "user", "Second question", [0.0, 1.0])
    add_message(memory_db, "assistant", "Answer to second question.")

    monkeypatch.setattr(
        memory, "generate_embedding", lambda _: [1.0, 0.0]
    )

    results = memory.search_conversation_pairs("First question")

    assert len(results) == 1
    assert results[0]["user_message"] == "First question"
    assert results[0]["assistant_message"] is None


def test_search_can_exclude_current_message(memory_db, monkeypatch):
    current_id = add_message(
        memory_db, "user", "Current question", [1.0, 0.0]
    )
    add_message(memory_db, "assistant", "Current answer.")

    monkeypatch.setattr(
        memory, "generate_embedding", lambda _: [1.0, 0.0]
    )

    results = memory.search_conversation_pairs(
        "Current question",
        exclude_message_id=current_id,
    )

    assert results == []


def test_search_returns_empty_when_no_messages_are_indexed(
    memory_db, monkeypatch
):
    monkeypatch.setattr(
        memory, "generate_embedding", lambda _: [1.0, 0.0]
    )

    assert memory.search_conversation_pairs("Anything") == []


def test_search_rejects_empty_query(memory_db):
    with pytest.raises(ValueError, match="Search query cannot be empty"):
        memory.search_conversation_pairs("   ")


def test_search_rejects_invalid_limit(memory_db):
    with pytest.raises(ValueError, match="Limit must be greater than zero"):
        memory.search_conversation_pairs("Django", limit=0)

def test_search_pairs_multiple_conversations_correctly(
    memory_db, monkeypatch
):
    add_message(memory_db, "user", "First question", [1.0, 0.0])
    add_message(memory_db, "assistant", "First answer")

    add_message(memory_db, "user", "Unanswered question", [0.8, 0.2])

    add_message(memory_db, "user", "Third question", [0.9, 0.1])
    add_message(memory_db, "assistant", "Third answer")

    monkeypatch.setattr(
        memory, "generate_embedding", lambda _: [1.0, 0.0]
    )

    results = memory.search_conversation_pairs(
        "First question",
        limit=5,
    )

    results_by_question = {
        item["user_message"]: item["assistant_message"]
        for item in results
    }

    assert results_by_question["First question"] == "First answer"
    assert results_by_question["Unanswered question"] is None
    assert results_by_question["Third question"] == "Third answer"
    
    
def test_cosine_similarity_rejects_different_dimensions():
    with pytest.raises(ValueError, match="same dimensions"):
        memory.cosine_similarity([1.0, 2.0], [1.0])


def test_cosine_similarity_rejects_empty_vectors():
    with pytest.raises(ValueError, match="cannot be empty"):
        memory.cosine_similarity([], [])


def test_cosine_similarity_rejects_non_finite_values():
    with pytest.raises(ValueError, match="finite numbers"):
        memory.cosine_similarity([1.0, float("nan")], [1.0, 2.0])