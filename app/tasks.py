from datetime import datetime, timezone
from contextlib import contextmanager

from app.memory import get_connection


TASK_STATUSES = {
    "pending",
    "in_progress",
    "completed",
    "cancelled",
}

TASK_PRIORITIES = {
    "low",
    "medium",
    "high",
    "urgent",
}

_UNSET = object()


@contextmanager
def _database():
    """Open a database connection with reliable commit and cleanup."""

    connection = get_connection()

    try:
        with connection:
            yield connection
    finally:
        connection.close()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _validate_task_id(task_id: int) -> None:
    if (
        not isinstance(task_id, int)
        or isinstance(task_id, bool)
        or task_id <= 0
    ):
        raise ValueError("Task ID must be a positive integer.")


def _validate_title(title: str) -> str:
    if not isinstance(title, str) or not title.strip():
        raise ValueError("Task title cannot be empty.")

    return title.strip()


def _validate_priority(priority: str) -> str:
    if priority not in TASK_PRIORITIES:
        raise ValueError(
            f"Priority must be one of: {', '.join(sorted(TASK_PRIORITIES))}."
        )

    return priority


def _validate_status(status: str) -> str:
    if status not in TASK_STATUSES:
        raise ValueError(
            f"Status must be one of: {', '.join(sorted(TASK_STATUSES))}."
        )

    return status


def _validate_due_at(due_at: str | datetime | None) -> str | None:
    if due_at is None:
        return None

    if isinstance(due_at, datetime):
        parsed = due_at
    elif isinstance(due_at, str):
        try:
            parsed = datetime.fromisoformat(due_at.strip())
        except ValueError as error:
            raise ValueError(
                "Due date must be a valid ISO 8601 datetime."
            ) from error
    else:
        raise ValueError("Due date must be a string, datetime, or None.")

    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("Due date must include a timezone.")

    normalized = parsed.astimezone(timezone.utc)
    if normalized <= datetime.now(timezone.utc):
        raise ValueError("Due date cannot be in the past.")
    return normalized.isoformat()


def initialize_tasks() -> None:
    """Create the task table if it does not already exist."""

    with _database() as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'pending'
                    CHECK(status IN (
                        'pending',
                        'in_progress',
                        'completed',
                        'cancelled'
                    )),
                priority TEXT NOT NULL DEFAULT 'medium'
                    CHECK(priority IN (
                        'low',
                        'medium',
                        'high',
                        'urgent'
                    )),
                due_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                completed_at TEXT
            )
        """)


def create_task(
    title: str,
    description: str = "",
    priority: str = "medium",
    due_at: str | datetime | None = None,
) -> dict:
    """Create a task and return its stored record."""

    title = _validate_title(title)
    priority = _validate_priority(priority)

    if not isinstance(description, str):
        raise ValueError("Task description must be a string.")

    due_at = _validate_due_at(due_at)
    now = _now()

    initialize_tasks()

    with _database() as connection:
        cursor = connection.execute(
            """
            INSERT INTO tasks (
                title,
                description,
                priority,
                due_at,
                created_at,
                updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                title,
                description.strip(),
                priority,
                due_at,
                now,
                now,
            ),
        )

        task_id = cursor.lastrowid

    return get_task(task_id)


def get_task(task_id: int) -> dict | None:
    """Retrieve one task by ID."""

    _validate_task_id(task_id)
    initialize_tasks()

    with _database() as connection:
        row = connection.execute(
            "SELECT * FROM tasks WHERE id = ?",
            (task_id,),
        ).fetchone()

    return dict(row) if row else None


def list_tasks(
    status: str | None = None,
    limit: int = 100,
    priority: str | None = None,
) -> list[dict]:
    """List tasks, optionally filtered by status."""

    if status is not None:
        _validate_status(status)
    if priority is not None:
        _validate_priority(priority)

    if (
        not isinstance(limit, int)
        or isinstance(limit, bool)
        or limit <= 0
    ):
        raise ValueError("Limit must be a positive integer.")

    initialize_tasks()

    query = """
        SELECT *
        FROM tasks
    """

    parameters = []

    filters = []
    if status is not None:
        filters.append("status = ?")
        parameters.append(status)
    if priority is not None:
        filters.append("priority = ?")
        parameters.append(priority)
    if filters:
        query += " WHERE " + " AND ".join(filters)

    query += """
        ORDER BY
            CASE WHEN due_at IS NULL THEN 1 ELSE 0 END,
            due_at ASC,
            created_at DESC
        LIMIT ?
    """

    parameters.append(limit)

    with _database() as connection:
        rows = connection.execute(
            query,
            parameters,
        ).fetchall()

    return [dict(row) for row in rows]


def list_all_tasks(
    status: str | None = None,
    priority: str | None = None,
) -> list[dict]:
    """Retrieve all task records for read-only consumers without pagination."""

    if status is not None:
        _validate_status(status)
    if priority is not None:
        _validate_priority(priority)

    initialize_tasks()
    query = "SELECT * FROM tasks"
    parameters = []
    filters = []
    if status is not None:
        filters.append("status = ?")
        parameters.append(status)
    if priority is not None:
        filters.append("priority = ?")
        parameters.append(priority)
    if filters:
        query += " WHERE " + " AND ".join(filters)
    query += """
        ORDER BY
            CASE WHEN due_at IS NULL THEN 1 ELSE 0 END,
            due_at ASC,
            created_at DESC
    """

    with _database() as connection:
        rows = connection.execute(query, parameters).fetchall()
    return [dict(row) for row in rows]


def update_task(
    task_id: int,
    *,
    title: str | None = None,
    description: str | None = None,
    priority: str | None = None,
    due_at=_UNSET,
    status: str | None = None,
) -> dict | None:
    """Update explicitly supplied task fields."""

    _validate_task_id(task_id)

    updates = {}

    if title is not None:
        updates["title"] = _validate_title(title)

    if description is not None:
        if not isinstance(description, str):
            raise ValueError("Task description must be a string.")
        updates["description"] = description.strip()

    if priority is not None:
        updates["priority"] = _validate_priority(priority)

    if due_at is not _UNSET:
        updates["due_at"] = _validate_due_at(due_at)

    if status is not None:
        updates["status"] = _validate_status(status)

        updates["completed_at"] = (
            _now() if status == "completed" else None
        )

    if not updates:
        return get_task(task_id)

    updates["updated_at"] = _now()

    initialize_tasks()

    assignments = ", ".join(
        f"{column} = ?" for column in updates
    )

    values = list(updates.values()) + [task_id]

    with _database() as connection:
        cursor = connection.execute(
            f"""
            UPDATE tasks
            SET {assignments}
            WHERE id = ?
            """,
            values,
        )

        if cursor.rowcount == 0:
            return None

    return get_task(task_id)


def complete_task(task_id: int) -> dict | None:
    """Mark a task as completed."""

    task = get_task(task_id)

    if task is None:
        return None

    if task["status"] == "completed":
        return task

    return update_task(task_id, status="completed")


def delete_task(task_id: int) -> bool:
    """Delete a task by ID. Return whether a record was deleted."""

    _validate_task_id(task_id)
    initialize_tasks()

    with _database() as connection:
        cursor = connection.execute(
            "DELETE FROM tasks WHERE id = ?",
            (task_id,),
        )

    return cursor.rowcount > 0
