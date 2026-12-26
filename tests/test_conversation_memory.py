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

    memory.initialize_memory()
    return db_path


def test_initialize_memory_is_cached_per_database_path(tmp_path, monkeypatch):
    db_path = tmp_path / "cached_initialize.db"
    monkeypatch.setattr(memory, "DATABASE_PATH", db_path)
    monkeypatch.setattr(memory, "_initialized_database_paths", set())
    calls = []

    def fake_initialize():
        calls.append(db_path)

    monkeypatch.setattr(memory, "_initialize_memory", fake_initialize)

    memory.initialize_memory()
    memory.initialize_memory()

    assert calls == [db_path]

    memory.initialize_memory(force=True)

    assert calls == [db_path, db_path]


def add_message(
    db_path,
    role,
    content,
    vector=None,
    model=None,
    conversation_id=memory.DEFAULT_CONVERSATION_ID,
):
    with sqlite3.connect(db_path) as connection:
        cursor = connection.execute(
            """
            INSERT INTO messages (
                conversation_id, role, content, created_at
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                conversation_id,
                role,
                content,
                "2026-12-24T00:00:00+00:00",
            ),
        )
        message_id = cursor.lastrowid

        if vector is not None:
            connection.execute(
                """
                INSERT INTO embeddings
                (message_id, vector, model, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (
                    message_id,
                    json.dumps(vector),
                    model or memory.EMBEDDING_MODEL,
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


def test_search_excludes_embeddings_from_other_models(
    memory_db, monkeypatch
):
    add_message(
        memory_db, "user", "Old model question",
        [1.0, 0.0], model="old-model",
    )
    add_message(memory_db, "assistant", "Old model answer")

    add_message(
        memory_db, "user", "Current model question", [0.0, 1.0]
    )
    add_message(memory_db, "assistant", "Current model answer")

    monkeypatch.setattr(
        memory, "generate_embedding", lambda _: [0.0, 1.0]
    )

    results = memory.search_conversation_pairs("Current model question")

    assert len(results) == 1
    assert results[0]["user_message"] == "Current model question"
    assert results[0]["assistant_message"] == "Current model answer"


def test_index_missing_embeddings_reindexes_outdated_models(
    memory_db, monkeypatch
):
    message_id = add_message(
        memory_db, "user", "Old model question",
        [1.0, 0.0], model="old-model",
    )

    monkeypatch.setattr(memory, "EMBEDDING_MODEL", "new-model")
    monkeypatch.setattr(
        memory, "generate_embedding", lambda _: [0.0, 1.0]
    )

    assert memory.index_missing_embeddings() == 1

    with sqlite3.connect(memory_db) as connection:
        row = connection.execute(
            "SELECT vector, model FROM embeddings WHERE message_id = ?",
            (message_id,),
        ).fetchone()

    assert json.loads(row[0]) == [0.0, 1.0]
    assert row[1] == "new-model"


def test_save_message_uses_configured_embedding_model(
    memory_db, monkeypatch
):
    monkeypatch.setattr(memory, "EMBEDDING_MODEL", "configured-model")
    monkeypatch.setattr(
        memory, "generate_embedding", lambda _: [0.1, 0.2]
    )

    message_id = memory.save_message("user", "A new message")

    with sqlite3.connect(memory_db) as connection:
        row = connection.execute(
            "SELECT vector, model FROM embeddings WHERE message_id = ?",
            (message_id,),
        ).fetchone()

    assert json.loads(row[0]) == [0.1, 0.2]
    assert row[1] == "configured-model"


def test_only_user_messages_are_embedded_for_semantic_search(
    memory_db, monkeypatch
):
    embedded_texts = []
    monkeypatch.setattr(
        memory,
        "generate_embedding",
        lambda text: embedded_texts.append(text) or [1.0, 0.0],
    )

    user_id = memory.save_message("user", "A searchable question")
    assistant_id = memory.save_message("assistant", "A corresponding reply")

    with sqlite3.connect(memory_db) as connection:
        stored = connection.execute(
            """
            SELECT message_id FROM embeddings ORDER BY message_id
            """
        ).fetchall()
        roles = connection.execute(
            """
            SELECT id, role FROM messages ORDER BY id
            """
        ).fetchall()

    assert embedded_texts == ["A searchable question"]
    assert stored == [(user_id,)]
    assert roles == [(user_id, "user"), (assistant_id, "assistant")]
    assert memory.index_missing_embeddings() == 0


def test_message_persists_when_embedding_service_is_unavailable(
    memory_db, monkeypatch, capsys
):
    def unavailable(_):
        raise RuntimeError("embedding service unavailable")

    monkeypatch.setattr(memory, "generate_embedding", unavailable)

    message_id = memory.save_message("user", "Keep this message")

    assert memory.get_conversation_messages(1)[0]["id"] == message_id
    assert memory.get_total_embeddings() == 0
    assert "Message saved without embedding" in capsys.readouterr().out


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


def test_fresh_database_initializes_target_schema(tmp_path, monkeypatch):
    db_path = tmp_path / "fresh.db"
    monkeypatch.setattr(memory, "DATABASE_PATH", db_path)

    memory.initialize_memory()

    with sqlite3.connect(db_path) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        assert {"conversations", "messages", "embeddings", "facts"} <= tables
        assert connection.execute(
            "SELECT id, title FROM conversations"
        ).fetchall() == [
            (memory.DEFAULT_CONVERSATION_ID, memory.DEFAULT_CONVERSATION_TITLE)
        ]
        assert connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall() == []
        assert connection.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0] == "ok"


def test_legacy_database_preserves_ids_data_and_relationships(
    tmp_path, monkeypatch
):
    db_path = tmp_path / "legacy.db"
    monkeypatch.setattr(memory, "DATABASE_PATH", db_path)

    with sqlite3.connect(db_path) as connection:
        connection.execute("""
            CREATE TABLE conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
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
                created_at TEXT NOT NULL,
                FOREIGN KEY (conversation_id)
                    REFERENCES conversations(id) ON DELETE CASCADE
            )
        """)
        connection.execute("""
            CREATE TABLE facts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL,
                fact_key TEXT NOT NULL UNIQUE,
                fact_value TEXT NOT NULL,
                source_message_id INTEGER,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (source_message_id)
                    REFERENCES conversations(id) ON DELETE SET NULL
            )
        """)
        connection.execute(
            """
            INSERT INTO conversations (
                id, role, content, created_at
            )
            VALUES
                (7, 'user', 'My project is Jarvis', '2026-01-01T01:00:00+00:00'),
                (12, 'assistant', 'Noted', '2026-01-01T01:01:00+00:00')
            """
        )
        connection.execute(
            """
            INSERT INTO embeddings (
                id, conversation_id, vector, model, created_at
            )
            VALUES
                (3, 7, '[1.0, 0.0]', 'nomic-test', '2026-01-01T01:00:00+00:00'),
                (9, 12, '[0.0, 1.0]', 'nomic-test', '2026-01-01T01:01:00+00:00')
            """
        )
        connection.execute(
            """
            INSERT INTO facts (
                id, category, fact_key, fact_value,
                source_message_id, updated_at
            )
            VALUES (
                5, 'project', 'current_project', 'Jarvis',
                7, '2026-01-01T01:02:00+00:00'
            )
            """
        )

    memory.initialize_memory()

    with sqlite3.connect(db_path) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        messages = connection.execute(
            "SELECT id, conversation_id, role, content, created_at "
            "FROM messages ORDER BY id"
        ).fetchall()
        assert messages == [
            (
                7,
                memory.DEFAULT_CONVERSATION_ID,
                "user",
                "My project is Jarvis",
                "2026-01-01T01:00:00+00:00",
            ),
            (
                12,
                memory.DEFAULT_CONVERSATION_ID,
                "assistant",
                "Noted",
                "2026-01-01T01:01:00+00:00",
            ),
        ]
        assert connection.execute(
            "SELECT id, message_id, vector, model, created_at "
            "FROM embeddings ORDER BY id"
        ).fetchall() == [
            (
                3,
                7,
                "[1.0, 0.0]",
                "nomic-test",
                "2026-01-01T01:00:00+00:00",
            ),
            (
                9,
                12,
                "[0.0, 1.0]",
                "nomic-test",
                "2026-01-01T01:01:00+00:00",
            ),
        ]
        assert connection.execute(
            "SELECT id, category, fact_key, fact_value, "
            "source_message_id, updated_at FROM facts"
        ).fetchall() == [
            (
                5,
                "project",
                "current_project",
                "Jarvis",
                7,
                "2026-01-01T01:02:00+00:00",
            )
        ]
        assert connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall() == []
        assert connection.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0] == "ok"


def test_migration_is_idempotent_and_preserves_tasks(tmp_path, monkeypatch):
    db_path = tmp_path / "repeat.db"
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
        connection.execute("""
            CREATE TABLE facts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL,
                fact_key TEXT NOT NULL UNIQUE,
                fact_value TEXT NOT NULL,
                source_message_id INTEGER,
                updated_at TEXT NOT NULL
            )
        """)
        connection.execute("""
            CREATE TABLE tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL,
                priority TEXT NOT NULL,
                due_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                completed_at TEXT
            )
        """)
        connection.execute(
            """
            INSERT INTO conversations (
                id, role, content, created_at
            )
            VALUES (4, 'user', 'Keep me', '2026-02-01T00:00:00+00:00')
            """
        )
        connection.execute(
            """
            INSERT INTO embeddings (
                id, conversation_id, vector, model, created_at
            )
            VALUES (
                6, 4, '[1.0]', 'test-model', '2026-02-01T00:00:00+00:00'
            )
            """
        )
        connection.execute(
            """
            INSERT INTO tasks (
                id, title, description, status, priority,
                due_at, created_at, updated_at, completed_at
            )
            VALUES (
                8, 'Preserve task', 'unchanged', 'pending', 'high',
                NULL, '2026-02-01T00:00:00+00:00',
                '2026-02-01T00:00:00+00:00', NULL
            )
            """
        )

    memory.initialize_memory()
    memory.initialize_memory()

    with sqlite3.connect(db_path) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        assert connection.execute(
            "SELECT COUNT(*) FROM messages"
        ).fetchone()[0] == 1
        assert connection.execute(
            "SELECT COUNT(*) FROM embeddings"
        ).fetchone()[0] == 1
        assert connection.execute(
            "SELECT id, title, description, status, priority "
            "FROM tasks"
        ).fetchall() == [(8, "Preserve task", "unchanged", "pending", "high")]
        assert connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall() == []


def test_migration_failure_rolls_back_all_changes(tmp_path, monkeypatch):
    db_path = tmp_path / "rollback.db"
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
        connection.execute(
            """
            INSERT INTO conversations (role, content, created_at)
            VALUES ('user', 'rollback me', '2026-03-01T00:00:00+00:00')
            """
        )

    def fail_copy(connection):
        raise sqlite3.OperationalError("injected migration failure")

    monkeypatch.setattr(memory, "_copy_legacy_messages", fail_copy)

    with pytest.raises(sqlite3.OperationalError, match="injected"):
        memory.initialize_memory()

    with sqlite3.connect(db_path) as connection:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        assert "conversations" in tables
        assert "messages" not in tables
        assert "legacy_conversations" not in tables
        assert connection.execute(
            "SELECT role, content FROM conversations"
        ).fetchall() == [("user", "rollback me")]


def test_create_and_list_conversations_with_pagination(memory_db):
    first = memory.create_conversation("  First chat  ")
    second = memory.create_conversation()

    assert first["title"] == "First chat"
    assert second["title"] == memory.NEW_CONVERSATION_TITLE
    assert memory.get_conversation(first["id"]) == first
    assert memory.list_conversations(limit=1)[0]["id"] == second["id"]
    assert memory.list_conversations(limit=1, offset=1)[0]["id"] == first["id"]


def test_rename_conversation_updates_title(memory_db):
    conversation = memory.create_conversation("Old title")

    renamed = memory.rename_conversation(
        conversation["id"],
        "  New title  ",
    )

    assert renamed["title"] == "New title"
    assert renamed["updated_at"] >= conversation["updated_at"]
    assert memory.rename_conversation(999, "Missing") is None


def test_conversation_creation_and_rename_reject_empty_titles(memory_db):
    for title in ("", "   ", 123):
        with pytest.raises(ValueError, match="title cannot be empty"):
            memory.create_conversation(title)
        with pytest.raises(ValueError, match="title cannot be empty"):
            memory.rename_conversation(
                memory.DEFAULT_CONVERSATION_ID,
                title,
            )


@pytest.mark.parametrize("conversation_id", [0, -1, True, "1", None])
def test_conversation_operations_reject_invalid_ids(
    memory_db, conversation_id
):
    with pytest.raises(ValueError, match="positive integer"):
        memory.get_conversation(conversation_id)
    with pytest.raises(ValueError, match="positive integer"):
        memory.rename_conversation(conversation_id, "Valid title")
    with pytest.raises(ValueError, match="positive integer"):
        memory.delete_conversation(conversation_id)
    with pytest.raises(ValueError, match="positive integer"):
        memory.get_recent_messages(conversation_id=conversation_id)
    with pytest.raises(ValueError, match="positive integer"):
        memory.get_total_messages(conversation_id)
    with pytest.raises(ValueError, match="positive integer"):
        memory.save_message("user", "Hi", conversation_id)


def test_delete_conversation_protects_default(memory_db):
    with pytest.raises(ValueError, match="default conversation"):
        memory.delete_conversation(memory.DEFAULT_CONVERSATION_ID)

    assert memory.get_conversation(memory.DEFAULT_CONVERSATION_ID) is not None
    assert memory.delete_conversation(999) is False


def test_saving_messages_isolates_recent_history_and_updates_activity(
    memory_db, monkeypatch
):
    monkeypatch.setattr(memory, "generate_embedding", lambda _: [1.0, 0.0])
    conversation = memory.create_conversation("Separate history")

    with sqlite3.connect(memory_db) as connection:
        connection.execute(
            "UPDATE conversations SET updated_at = ? WHERE id = ?",
            ("2000-01-01T00:00:00+00:00", conversation["id"]),
        )

    default_id = memory.save_message("user", "Default message")
    session_id = memory.save_message(
        "user",
        "Session message",
        conversation["id"],
    )

    assert default_id != session_id
    assert memory.get_recent_messages()[-1]["content"] == "Default message"
    history = memory.get_recent_messages(
        conversation_id=conversation["id"]
    )
    assert len(history) == 1
    assert history[0]["role"] == "user"
    assert history[0]["content"] == "Session message"
    updated = memory.get_conversation(conversation["id"])
    assert updated["updated_at"] > "2000-01-01T00:00:00+00:00"


def test_message_saving_rejects_empty_content_and_unknown_conversation(
    memory_db,
):
    for content in ("", "   ", None, 123):
        with pytest.raises(ValueError, match="Message cannot be empty"):
            memory.save_message("user", content)

    with pytest.raises(ValueError, match="does not exist"):
        memory.save_message("user", "Hello", 999)


def test_message_counts_are_scoped_to_conversation(memory_db):
    conversation = memory.create_conversation("Count separately")

    memory.save_message("user", "Default")
    memory.save_message("user", "Session user", conversation["id"])
    memory.save_message("assistant", "Session assistant", conversation["id"])

    assert memory.get_total_messages() == 1
    assert memory.get_total_messages(conversation["id"]) == 2


def test_deleting_conversation_cascades_messages_embeddings_and_nulls_facts(
    memory_db, monkeypatch
):
    monkeypatch.setattr(memory, "generate_embedding", lambda _: [1.0])
    conversation = memory.create_conversation("Delete safely")
    message_id = memory.save_message(
        "user",
        "Source for fact",
        conversation["id"],
    )
    memory.save_fact(
        "profile",
        "deletion_test_fact",
        "preserve this fact",
        source_message_id=message_id,
    )

    assert memory.delete_conversation(conversation["id"]) is True

    with sqlite3.connect(memory_db) as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM messages WHERE conversation_id = ?",
            (conversation["id"],),
        ).fetchone()[0] == 0
        assert connection.execute(
            "SELECT COUNT(*) FROM embeddings WHERE message_id = ?",
            (message_id,),
        ).fetchone()[0] == 0
        assert connection.execute(
            "SELECT fact_value, source_message_id FROM facts "
            "WHERE fact_key = ?",
            ("deletion_test_fact",),
        ).fetchone() == ("preserve this fact", None)
        assert connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall() == []


def test_semantic_pairing_never_crosses_conversation_boundaries(
    memory_db, monkeypatch
):
    first = memory.create_conversation("First")
    second = memory.create_conversation("Second")

    user_id = add_message(
        memory_db,
        "user",
        "Find a recipe",
        [1.0, 0.0],
        conversation_id=first["id"],
    )
    add_message(
        memory_db,
        "assistant",
        "Reply from a different session",
        conversation_id=second["id"],
    )

    monkeypatch.setattr(
        memory, "generate_embedding", lambda _: [1.0, 0.0]
    )

    all_results = memory.search_conversation_pairs("recipe")
    first_result = next(item for item in all_results if item["id"] == user_id)
    assert first_result["conversation_id"] == first["id"]
    assert first_result["assistant_message"] is None

    first_only = memory.search_conversation_pairs(
        "recipe",
        conversation_id=first["id"],
    )
    assert len(first_only) == 1
    assert first_only[0]["assistant_message"] is None


def test_semantic_search_defaults_to_all_conversations_and_can_be_scoped(
    memory_db, monkeypatch
):
    first = memory.create_conversation("Semantic first")
    second = memory.create_conversation("Semantic second")
    add_message(
        memory_db,
        "user",
        "Question one",
        [1.0, 0.0],
        conversation_id=first["id"],
    )
    add_message(
        memory_db,
        "user",
        "Question two",
        [1.0, 0.0],
        conversation_id=second["id"],
    )
    monkeypatch.setattr(
        memory, "generate_embedding", lambda _: [1.0, 0.0]
    )

    all_results = memory.search_memories("Question")
    scoped_results = memory.search_memories(
        "Question",
        conversation_id=first["id"],
    )

    assert {result["conversation_id"] for result in all_results} == {
        first["id"],
        second["id"],
    }
    assert {result["conversation_id"] for result in scoped_results} == {
        first["id"],
    }