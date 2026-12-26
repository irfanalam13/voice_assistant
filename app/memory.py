
import json
import math
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from app.embeddings import EMBEDDING_MODEL, generate_embedding
from app.performance import measure_stage


BASE_DIR = Path(__file__).resolve().parents[1]
DATABASE_PATH = BASE_DIR / "data" / "jarvis_memory.db"
DEFAULT_CONVERSATION_ID = 1
DEFAULT_CONVERSATION_TITLE = "Imported History"
NEW_CONVERSATION_TITLE = "New Conversation"
_initialized_database_paths: set[str] = set()


def get_connection():
    """Create a connection to the SQLite database."""

    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")

    return connection


def _table_columns(connection: sqlite3.Connection, table: str) -> set[str]:
    return {
        row[1]
        for row in connection.execute(
            f'PRAGMA table_info("{table}")'
        ).fetchall()
    }


def _table_exists(connection: sqlite3.Connection, table: str) -> bool:
    row = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table,),
    ).fetchone()
    return row is not None


def _create_target_schema(connection: sqlite3.Connection) -> None:
    connection.execute("""
        CREATE TABLE IF NOT EXISTS conversations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            conversation_id INTEGER NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
            content TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (conversation_id)
                REFERENCES conversations(id) ON DELETE CASCADE
        )
    """)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS embeddings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            message_id INTEGER NOT NULL UNIQUE,
            vector TEXT NOT NULL,
            model TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (message_id)
                REFERENCES messages(id) ON DELETE CASCADE
        )
    """)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS facts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT NOT NULL,
            fact_key TEXT NOT NULL UNIQUE,
            fact_value TEXT NOT NULL,
            source_message_id INTEGER,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (source_message_id)
                REFERENCES messages(id) ON DELETE SET NULL
        )
    """)


def _ensure_default_conversation(connection: sqlite3.Connection) -> None:
    row = connection.execute(
        "SELECT id FROM conversations WHERE id = ?",
        (DEFAULT_CONVERSATION_ID,),
    ).fetchone()
    if row:
        return

    now = datetime.now(timezone.utc).isoformat()
    connection.execute(
        """
        INSERT INTO conversations (
            id, title, created_at, updated_at
        )
        VALUES (?, ?, ?, ?)
        """,
        (DEFAULT_CONVERSATION_ID, DEFAULT_CONVERSATION_TITLE, now, now),
    )


def _copy_legacy_messages(connection: sqlite3.Connection) -> None:
    boundary = connection.execute(
        "SELECT MIN(created_at), MAX(created_at) FROM legacy_conversations"
    ).fetchone()
    created_at = boundary[0] or datetime.now(timezone.utc).isoformat()
    updated_at = boundary[1] or created_at

    connection.execute(
        """
        INSERT INTO conversations (
            id, title, created_at, updated_at
        )
        VALUES (?, ?, ?, ?)
        """,
        (
            DEFAULT_CONVERSATION_ID,
            DEFAULT_CONVERSATION_TITLE,
            created_at,
            updated_at,
        ),
    )
    connection.execute("""
        INSERT INTO messages (
            id, conversation_id, role, content, created_at
        )
        SELECT
            id,
            ?,
            role,
            content,
            created_at
        FROM legacy_conversations
        ORDER BY id
    """, (DEFAULT_CONVERSATION_ID,))


def _copy_legacy_embeddings(connection: sqlite3.Connection) -> None:
    if _table_exists(connection, "legacy_embeddings"):
        connection.execute("""
            INSERT INTO embeddings (
                id, message_id, vector, model, created_at
            )
            SELECT id, conversation_id, vector, model, created_at
            FROM legacy_embeddings
            ORDER BY id
        """)


def _copy_legacy_facts(connection: sqlite3.Connection) -> None:
    if _table_exists(connection, "legacy_facts"):
        connection.execute("""
            INSERT INTO facts (
                id, category, fact_key, fact_value,
                source_message_id, updated_at
            )
            SELECT
                id, category, fact_key, fact_value,
                source_message_id, updated_at
            FROM legacy_facts
            ORDER BY id
        """)


def _migrate_legacy_schema(connection: sqlite3.Connection) -> None:
    connection.execute(
        "ALTER TABLE conversations RENAME TO legacy_conversations"
    )
    if _table_exists(connection, "embeddings"):
        connection.execute(
            "ALTER TABLE embeddings RENAME TO legacy_embeddings"
        )
    if _table_exists(connection, "facts"):
        connection.execute("ALTER TABLE facts RENAME TO legacy_facts")

    _create_target_schema(connection)
    _copy_legacy_messages(connection)
    _copy_legacy_embeddings(connection)
    _copy_legacy_facts(connection)

    if _table_exists(connection, "legacy_embeddings"):
        connection.execute("DROP TABLE legacy_embeddings")
    if _table_exists(connection, "legacy_facts"):
        connection.execute("DROP TABLE legacy_facts")
    connection.execute("DROP TABLE legacy_conversations")


def _verify_database_integrity(connection: sqlite3.Connection) -> None:
    foreign_key_errors = connection.execute(
        "PRAGMA foreign_key_check"
    ).fetchall()
    if foreign_key_errors:
        raise sqlite3.IntegrityError(
            "Foreign-key check failed during memory migration."
        )

    integrity = connection.execute("PRAGMA integrity_check").fetchone()
    if not integrity or integrity[0] != "ok":
        raise sqlite3.IntegrityError(
            "SQLite integrity check failed during memory migration."
        )


def initialize_memory(force: bool = False) -> None:
    """Initialize or safely migrate once per database path in this process."""
    database_path = str(DATABASE_PATH.resolve())
    if not force and database_path in _initialized_database_paths:
        return

    with measure_stage("sqlite_initialize_and_integrity"):
        _initialize_memory()
    _initialized_database_paths.add(database_path)


def _initialize_memory() -> None:
    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        try:
            legacy = (
                _table_exists(connection, "conversations")
                and "role" in _table_columns(
                    connection, "conversations"
                )
            )

            if legacy:
                _migrate_legacy_schema(connection)
            else:
                _create_target_schema(connection)

            _ensure_default_conversation(connection)
            _verify_database_integrity(connection)
            connection.execute("COMMIT")
        except Exception:
            connection.execute("ROLLBACK")
            raise

    print(f"Memory database ready: {DATABASE_PATH}")


def _validate_conversation_id(conversation_id: int) -> None:
    if (
        not isinstance(conversation_id, int)
        or isinstance(conversation_id, bool)
        or conversation_id <= 0
    ):
        raise ValueError("Conversation ID must be a positive integer.")


def _validate_pagination(limit: int, offset: int = 0) -> None:
    if not isinstance(limit, int) or isinstance(limit, bool):
        raise ValueError("Limit must be a positive integer.")
    if limit <= 0:
        raise ValueError("Limit must be greater than zero.")
    if (
        not isinstance(offset, int)
        or isinstance(offset, bool)
        or offset < 0
    ):
        raise ValueError("Offset must be a non-negative integer.")


def _validate_title(title: str) -> str:
    if not isinstance(title, str) or not title.strip():
        raise ValueError("Conversation title cannot be empty.")
    return title.strip()


def create_conversation(title: str | None = None) -> dict:
    """Create a conversation, using a generated title when omitted."""

    if title is None:
        title = NEW_CONVERSATION_TITLE
    else:
        title = _validate_title(title)

    initialize_memory()
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as connection:
        cursor = connection.execute(
            """
            INSERT INTO conversations (title, created_at, updated_at)
            VALUES (?, ?, ?)
            """,
            (title, now, now),
        )
        conversation_id = cursor.lastrowid
        row = connection.execute(
            "SELECT * FROM conversations WHERE id = ?",
            (conversation_id,),
        ).fetchone()

    return dict(row)


def list_conversations(limit: int = 50, offset: int = 0) -> list[dict]:
    """List conversations, most recently active first."""

    _validate_pagination(limit, offset)
    initialize_memory()
    with get_connection() as connection:
        rows = connection.execute(
            """
            SELECT *
            FROM conversations
            ORDER BY updated_at DESC, id DESC
            LIMIT ? OFFSET ?
            """,
            (limit, offset),
        ).fetchall()
    return [dict(row) for row in rows]


def get_conversation(conversation_id: int) -> dict | None:
    """Retrieve one conversation by ID."""

    _validate_conversation_id(conversation_id)
    initialize_memory()
    with get_connection() as connection:
        row = connection.execute(
            "SELECT * FROM conversations WHERE id = ?",
            (conversation_id,),
        ).fetchone()
    return dict(row) if row else None


def rename_conversation(
    conversation_id: int,
    title: str,
) -> dict | None:
    """Rename a conversation and update its activity timestamp."""

    _validate_conversation_id(conversation_id)
    title = _validate_title(title)
    initialize_memory()
    updated_at = datetime.now(timezone.utc).isoformat()
    with get_connection() as connection:
        cursor = connection.execute(
            """
            UPDATE conversations
            SET title = ?, updated_at = ?
            WHERE id = ?
            """,
            (title, updated_at, conversation_id),
        )
        if cursor.rowcount == 0:
            return None
        row = connection.execute(
            "SELECT * FROM conversations WHERE id = ?",
            (conversation_id,),
        ).fetchone()
    return dict(row)


def delete_conversation(conversation_id: int) -> bool:
    """Delete a conversation and its messages, protecting the default."""

    _validate_conversation_id(conversation_id)
    if conversation_id == DEFAULT_CONVERSATION_ID:
        raise ValueError("The default conversation cannot be deleted.")

    initialize_memory()
    with get_connection() as connection:
        cursor = connection.execute(
            "DELETE FROM conversations WHERE id = ?",
            (conversation_id,),
        )
    return cursor.rowcount > 0


def save_message(
    role: str,
    content: str,
    conversation_id: int = DEFAULT_CONVERSATION_ID,
):
    """Persist a message and index user messages for semantic retrieval."""

    _validate_conversation_id(conversation_id)
    if role not in ("user", "assistant"):
        raise ValueError("Invalid message role.")

    if not isinstance(content, str) or not content.strip():
        raise ValueError("Message cannot be empty.")

    initialize_memory()

    created_at = datetime.now(timezone.utc).isoformat()
    content = content.strip()

    with measure_stage("message_persistence"):
        with get_connection() as connection:
            exists = connection.execute(
                "SELECT 1 FROM conversations WHERE id = ?",
                (conversation_id,),
            ).fetchone()
            if not exists:
                raise ValueError("Conversation does not exist.")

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
                    created_at,
                ),
            )
            message_id = cursor.lastrowid
            connection.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ?",
                (created_at, conversation_id),
            )

    # Semantic search indexes user queries and looks up replies by SQL.
    # Persist the message first so embedding-service failures cannot lose it.
    if role == "user":
        try:
            with measure_stage("message_embedding_generation"):
                vector = generate_embedding(content)

            with measure_stage("embedding_persistence"):
                with get_connection() as connection:
                    connection.execute(
                        """
                        INSERT INTO embeddings
                        (message_id, vector, model, created_at)
                        VALUES (?, ?, ?, ?)
                        ON CONFLICT(message_id) DO UPDATE SET
                            vector = excluded.vector,
                            model = excluded.model,
                            created_at = excluded.created_at
                        """,
                        (
                            message_id,
                            json.dumps(vector),
                            EMBEDDING_MODEL,
                            created_at,
                        ),
                    )

            print(f"Memory embedding saved for message #{message_id}")

        except Exception as error:
            print(f"Warning: Message saved without embedding: {error}")

    return message_id


def get_recent_messages(
    limit: int = 20,
    conversation_id: int = DEFAULT_CONVERSATION_ID,
) -> list[dict]:
    """Retrieve recent messages in chronological order."""

    _validate_pagination(limit)
    _validate_conversation_id(conversation_id)
    initialize_memory()

    with get_connection() as connection:
        rows = connection.execute(
            """
            SELECT role, content, created_at
            FROM messages
            WHERE conversation_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (conversation_id, limit),
        ).fetchall()

    return [dict(row) for row in reversed(rows)]


def get_conversation_messages(
    conversation_id: int,
    limit: int = 50,
    offset: int = 0,
) -> list[dict]:
    """Retrieve paginated messages in chronological order."""

    _validate_conversation_id(conversation_id)
    _validate_pagination(limit, offset)
    initialize_memory()

    with get_connection() as connection:
        rows = connection.execute(
            """
            SELECT id, conversation_id, role, content, created_at
            FROM messages
            WHERE conversation_id = ?
            ORDER BY id
            LIMIT ? OFFSET ?
            """,
            (conversation_id, limit, offset),
        ).fetchall()
    return [dict(row) for row in rows]


def get_total_messages(
    conversation_id: int = DEFAULT_CONVERSATION_ID,
) -> int:
    """Return the number of messages in one conversation."""

    _validate_conversation_id(conversation_id)
    initialize_memory()
    with get_connection() as connection:
        result = connection.execute(
            """
            SELECT COUNT(*) FROM messages
            WHERE conversation_id = ?
            """,
            (conversation_id,),
        ).fetchone()

    return result[0]


def get_total_embeddings() -> int:
    """Return the total number of stored embeddings."""

    with get_connection() as connection:
        result = connection.execute(
            "SELECT COUNT(*) FROM embeddings"
        ).fetchone()

    return result[0]


def index_missing_embeddings() -> int:
    """Generate embeddings for older messages without embeddings."""

    initialize_memory()

    with get_connection() as connection:
        rows = connection.execute("""
            SELECT m.id, m.content, m.created_at
            FROM messages m
            LEFT JOIN embeddings e
                ON m.id = e.message_id
            WHERE m.role = 'user'
              AND (e.id IS NULL OR e.model != ?)
            ORDER BY m.id
        """, (EMBEDDING_MODEL,)).fetchall()

    indexed = 0

    for row in rows:
        print(f"Indexing old message #{row['id']}...")

        vector = generate_embedding(row["content"])

        with get_connection() as connection:
            connection.execute(
                """
                INSERT INTO embeddings
                (message_id, vector, model, created_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(message_id) DO UPDATE SET
                    vector = excluded.vector,
                    model = excluded.model,
                    created_at = excluded.created_at
                """,
                (
                    row["id"],
                    json.dumps(vector),
                    EMBEDDING_MODEL,
                    datetime.now(timezone.utc).isoformat(),
                ),
            )

        indexed += 1

    return indexed


def cosine_similarity(
    vector_a: list[float],
    vector_b: list[float],
) -> float:
    """Calculate cosine similarity between two embedding vectors."""

    if not vector_a or not vector_b:
        raise ValueError("Embedding vectors cannot be empty.")

    if len(vector_a) != len(vector_b):
        raise ValueError(
            "Embedding vectors must have the same dimensions."
        )

    for vector in (vector_a, vector_b):
        if any(
            not isinstance(value, (int, float))
            or isinstance(value, bool)
            or not math.isfinite(value)
            for value in vector
        ):
            raise ValueError(
                "Embedding vectors must contain finite numbers."
            )

    dot_product = sum(
        a * b for a, b in zip(vector_a, vector_b)
    )

    norm_a = math.sqrt(sum(value * value for value in vector_a))
    norm_b = math.sqrt(sum(value * value for value in vector_b))

    if norm_a == 0 or norm_b == 0:
        return 0.0

    return dot_product / (norm_a * norm_b)

def search_memories(
    query: str,
    limit: int = 5,
    conversation_id: int | None = None,
) -> list[dict]:
    """Search all conversations, or limit semantic results to one session."""

    if not query or not query.strip():
        raise ValueError("Search query cannot be empty.")

    _validate_pagination(limit)
    if conversation_id is not None:
        _validate_conversation_id(conversation_id)

    query_vector = generate_embedding(query)
    initialize_memory()

    with get_connection() as connection:
        rows = connection.execute("""
            SELECT
                m.id, m.conversation_id, m.role, m.content,
                m.created_at, e.vector
            FROM messages m
            JOIN embeddings e ON m.id = e.message_id
            WHERE (? IS NULL OR m.conversation_id = ?)
              AND m.role = 'user'
        """, (conversation_id, conversation_id)).fetchall()

    results = []

    for row in rows:
        stored_vector = json.loads(row["vector"])

        score = cosine_similarity(
            query_vector,
            stored_vector,
        )

        results.append({
            "id": row["id"],
            "conversation_id": row["conversation_id"],
            "role": row["role"],
            "content": row["content"],
            "created_at": row["created_at"],
            "similarity": round(score, 4),
        })

    results.sort(
        key=lambda item: item["similarity"],
        reverse=True,
    )

    return results[:limit]


def save_fact(
    category: str,
    fact_key: str,
    fact_value: str,
    source_message_id: int | None = None,
) -> None:
    """Save a personal fact or update an existing fact."""

    category = category.strip().lower()
    fact_key = fact_key.strip().lower()
    fact_value = fact_value.strip()

    if not category or not fact_key or not fact_value:
        raise ValueError("Category, fact key, and fact value are required.")

    updated_at = datetime.now(timezone.utc).isoformat()

    with measure_stage("fact_persistence"):
        with get_connection() as connection:
            connection.execute(
                """
                INSERT INTO facts (
                    category,
                    fact_key,
                    fact_value,
                    source_message_id,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(fact_key) DO UPDATE SET
                    category = excluded.category,
                    fact_value = excluded.fact_value,
                    source_message_id = COALESCE(
                        excluded.source_message_id,
                        facts.source_message_id
                    ),
                    updated_at = excluded.updated_at
                """,
                (
                    category,
                    fact_key,
                    fact_value,
                    source_message_id,
                    updated_at,
                ),
            )

    print(f"Fact saved: {fact_key}")


def get_facts(category: str | None = None) -> list[dict]:
    """Retrieve all personal facts or filter by category."""

    with get_connection() as connection:
        if category:
            rows = connection.execute(
                """
                SELECT id, category, fact_key, fact_value,
                       source_message_id, updated_at
                FROM facts
                WHERE category = ?
                ORDER BY fact_key
                """,
                (category.strip().lower(),),
            ).fetchall()
        else:
            rows = connection.execute(
                """
                SELECT id, category, fact_key, fact_value,
                       source_message_id, updated_at
                FROM facts
                ORDER BY category, fact_key
                """
            ).fetchall()

    return [dict(row) for row in rows]



def search_conversation_pairs(
    query: str,
    limit: int = 5,
    exclude_message_id: int | None = None,
    conversation_id: int | None = None,
) -> list[dict]:
    """
    Retrieve semantically relevant user messages with their corresponding
    assistant replies. Searches all conversations unless one is specified.

    An assistant reply belongs to a user message only when no newer user
    message appears between them in that same conversation.
    """
    if not isinstance(query, str) or not query.strip():
        raise ValueError("Search query cannot be empty")

    _validate_pagination(limit)
    if conversation_id is not None:
        _validate_conversation_id(conversation_id)

    query_vector = generate_embedding(query.strip())
    initialize_memory()

    connection = get_connection()

    try:
        rows = connection.execute(
            """                
            SELECT
                user_msg.id,
                user_msg.conversation_id,
                user_msg.content AS user_message,
                user_msg.created_at,
                embeddings.vector AS vector,

                (
                    SELECT assistant_msg.content
                    FROM messages AS assistant_msg
                    WHERE assistant_msg.role = 'assistant'
                      AND assistant_msg.conversation_id =
                          user_msg.conversation_id
                      AND assistant_msg.id > user_msg.id
                      AND NOT EXISTS (
                          SELECT 1
                          FROM messages AS next_user
                          WHERE next_user.role = 'user'
                            AND next_user.conversation_id =
                                user_msg.conversation_id
                            AND next_user.id > user_msg.id
                            AND next_user.id < assistant_msg.id
                      )
                    ORDER BY assistant_msg.id
                    LIMIT 1
                ) AS assistant_message

            FROM messages AS user_msg

            INNER JOIN embeddings
                ON embeddings.message_id = user_msg.id

            WHERE (? IS NULL OR user_msg.conversation_id = ?)
              AND user_msg.role = 'user'
              AND (? IS NULL OR user_msg.id != ?)
              AND embeddings.model = ?
            """,
            (
                conversation_id,
                conversation_id,
                exclude_message_id,
                exclude_message_id,
                EMBEDDING_MODEL,
            ),
        ).fetchall()

        results = []

        for row in rows:
            stored_vector = json.loads(row["vector"])

            similarity = cosine_similarity(query_vector, stored_vector)

            # Ignore unrelated conversations with zero similarity.
            if similarity <= 0:
                continue

            results.append({
                "id": row["id"],
                "conversation_id": row["conversation_id"],
                "user_message": row["user_message"],
                "assistant_message": row["assistant_message"],
                "created_at": row["created_at"],
                "similarity": round(similarity, 4),
            })

        results.sort(
            key=lambda item: item["similarity"],
            reverse=True,
        )

        return results[:limit]

    finally:
        connection.close()
