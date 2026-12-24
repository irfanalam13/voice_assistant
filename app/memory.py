
import json
import math
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from app.embeddings import EMBEDDING_MODEL, generate_embedding


BASE_DIR = Path(__file__).resolve().parents[1]
DATABASE_PATH = BASE_DIR / "data" / "jarvis_memory.db"


def get_connection():
    """Create a connection to the SQLite database."""

    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")

    return connection


def initialize_memory():
    """Initialize conversation and embedding tables."""

    with get_connection() as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                role TEXT NOT NULL
                    CHECK(role IN ('user', 'assistant')),
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS embeddings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id INTEGER NOT NULL UNIQUE,
                vector TEXT NOT NULL,
                model TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (conversation_id)
                    REFERENCES conversations(id)
                    ON DELETE CASCADE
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
                    REFERENCES conversations(id) ON DELETE SET NULL
            )
        """)

    print(f"Memory database ready: {DATABASE_PATH}")


def save_message(role: str, content: str):
    """Save a message and generate its embedding."""

    if role not in ("user", "assistant"):
        raise ValueError("Invalid message role.")

    if not content or not content.strip():
        raise ValueError("Message cannot be empty.")

    initialize_memory()

    created_at = datetime.now(timezone.utc).isoformat()
    content = content.strip()

    # Save the original conversation first.
    with get_connection() as connection:
        cursor = connection.execute(
            """
            INSERT INTO conversations (role, content, created_at)
            VALUES (?, ?, ?)
            """,
            (role, content, created_at),
        )

        message_id = cursor.lastrowid

    # Generate the embedding separately.
    # If embedding generation fails, the original message remains saved.
    try:
        vector = generate_embedding(content)

        with get_connection() as connection:
            connection.execute(
                """
                INSERT OR REPLACE INTO embeddings
                (conversation_id, vector, model, created_at)
                VALUES (?, ?, ?, ?)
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


def get_recent_messages(limit: int = 20) -> list[dict]:
    """Retrieve recent messages in chronological order."""

    if limit < 1:
        raise ValueError("Limit must be greater than zero.")

    with get_connection() as connection:
        rows = connection.execute(
            """
            SELECT role, content, created_at
            FROM conversations
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()

    return [dict(row) for row in reversed(rows)]


def get_total_messages() -> int:
    """Return the total number of stored messages."""

    with get_connection() as connection:
        result = connection.execute(
            "SELECT COUNT(*) FROM conversations"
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
            SELECT c.id, c.content, c.created_at
            FROM conversations c
            LEFT JOIN embeddings e
                ON c.id = e.conversation_id
            WHERE e.id IS NULL OR e.model != ?
            ORDER BY c.id
        """, (EMBEDDING_MODEL,)).fetchall()

    indexed = 0

    for row in rows:
        print(f"Indexing old message #{row['id']}...")

        vector = generate_embedding(row["content"])

        with get_connection() as connection:
            connection.execute(
                """
                INSERT INTO embeddings
                (conversation_id, vector, model, created_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(conversation_id) DO UPDATE SET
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
) -> list[dict]:
    """Find previous conversations with similar semantic meaning."""

    if not query or not query.strip():
        raise ValueError("Search query cannot be empty.")

    if limit < 1:
        raise ValueError("Limit must be greater than zero.")

    query_vector = generate_embedding(query)

    with get_connection() as connection:
        rows = connection.execute("""
            SELECT c.id, c.role, c.content, c.created_at, e.vector
            FROM conversations c
            JOIN embeddings e ON c.id = e.conversation_id
            WHERE c.role = 'user'
        """).fetchall()

    results = []

    for row in rows:
        stored_vector = json.loads(row["vector"])

        score = cosine_similarity(
            query_vector,
            stored_vector,
        )

        results.append({
            "id": row["id"],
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
) -> list[dict]:
    """
    Retrieve semantically relevant user messages with their corresponding
    assistant replies.

    An assistant reply belongs to a user message only when no newer user
    message appears between them.
    """
    if not isinstance(query, str) or not query.strip():
        raise ValueError("Search query cannot be empty")

    if not isinstance(limit, int) or isinstance(limit, bool) or limit <= 0:
        raise ValueError("Limit must be greater than zero")

    query_vector = generate_embedding(query.strip())

    connection = get_connection()

    try:
        rows = connection.execute(
            """                
            SELECT
                user_msg.id,
                user_msg.content AS user_message,
                user_msg.created_at,
                embeddings.vector AS vector,

                (
                    SELECT assistant_msg.content
                    FROM conversations AS assistant_msg
                    WHERE assistant_msg.role = 'assistant'
                      AND assistant_msg.id > user_msg.id
                      AND NOT EXISTS (
                          SELECT 1
                          FROM conversations AS next_user
                          WHERE next_user.role = 'user'
                            AND next_user.id > user_msg.id
                            AND next_user.id < assistant_msg.id
                      )
                    ORDER BY assistant_msg.id
                    LIMIT 1
                ) AS assistant_message

            FROM conversations AS user_msg

            INNER JOIN embeddings
                ON embeddings.conversation_id = user_msg.id

            WHERE user_msg.role = 'user'
              AND (? IS NULL OR user_msg.id != ?)
              AND embeddings.model = ?
            """,
            (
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
