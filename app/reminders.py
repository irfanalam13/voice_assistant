from contextlib import contextmanager
from datetime import datetime, timezone

from app.memory import get_connection


REMINDER_STATUSES = {"pending", "delivered", "cancelled"}
_UNSET = object()


@contextmanager
def _database():
    connection = get_connection()
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _validate_id(reminder_id: int) -> None:
    if not isinstance(reminder_id, int) or isinstance(reminder_id, bool) or reminder_id <= 0:
        raise ValueError("Reminder ID must be a positive integer.")


def _validate_title(title: str) -> str:
    if not isinstance(title, str) or not title.strip():
        raise ValueError("Reminder title cannot be empty.")
    return title.strip()


def _validate_due_at(due_at: str | datetime) -> str:
    if isinstance(due_at, datetime):
        parsed = due_at
    elif isinstance(due_at, str):
        try:
            parsed = datetime.fromisoformat(due_at.strip())
        except (TypeError, ValueError, OverflowError) as error:
            raise ValueError("Due date must be a valid ISO 8601 datetime.") from error
    else:
        raise ValueError("Due date must be a string or datetime.")
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("Due date must include a timezone.")
    return parsed.astimezone(timezone.utc).isoformat()


def initialize_reminders() -> None:
    with _database() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS reminders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                due_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending'
                    CHECK(status IN ('pending', 'delivered', 'cancelled')),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                delivered_at TEXT
            )
            """
        )


def create_reminder(title: str, description: str = "", due_at: str | datetime = None) -> dict:
    title = _validate_title(title)
    if not isinstance(description, str):
        raise ValueError("Reminder description must be a string.")
    if due_at is None:
        raise ValueError("A reminder due date is required.")
    due_at = _validate_due_at(due_at)
    now = _now()
    initialize_reminders()
    with _database() as connection:
        cursor = connection.execute(
            """
            INSERT INTO reminders (
                title, description, due_at, status, created_at, updated_at, delivered_at
            ) VALUES (?, ?, ?, 'pending', ?, ?, NULL)
            """,
            (title, description.strip(), due_at, now, now),
        )
        reminder_id = cursor.lastrowid
    return get_reminder(reminder_id)


def get_reminder(reminder_id: int) -> dict | None:
    _validate_id(reminder_id)
    initialize_reminders()
    with _database() as connection:
        row = connection.execute("SELECT * FROM reminders WHERE id = ?", (reminder_id,)).fetchone()
    return dict(row) if row else None


def list_reminders(status: str | None = None) -> list[dict]:
    if status is not None and status not in REMINDER_STATUSES:
        raise ValueError("Status must be pending, delivered, or cancelled.")
    initialize_reminders()
    query = "SELECT * FROM reminders"
    parameters = []
    if status is not None:
        query += " WHERE status = ?"
        parameters.append(status)
    query += " ORDER BY due_at ASC, created_at DESC"
    with _database() as connection:
        rows = connection.execute(query, parameters).fetchall()
    return [dict(row) for row in rows]


def update_reminder(
    reminder_id: int,
    *,
    title: str | None = None,
    description: str | None = None,
    due_at=_UNSET,
    status: str | None = None,
) -> dict | None:
    _validate_id(reminder_id)
    updates = {}
    if title is not None:
        updates["title"] = _validate_title(title)
    if description is not None:
        if not isinstance(description, str):
            raise ValueError("Reminder description must be a string.")
        updates["description"] = description.strip()
    if due_at is not _UNSET:
        updates["due_at"] = _validate_due_at(due_at)
    if status is not None:
        if status not in REMINDER_STATUSES:
            raise ValueError("Status must be pending, delivered, or cancelled.")
        updates["status"] = status
        if status != "delivered":
            updates["delivered_at"] = None
    if not updates:
        return get_reminder(reminder_id)
    updates["updated_at"] = _now()
    initialize_reminders()
    assignments = ", ".join(f"{column} = ?" for column in updates)
    values = list(updates.values()) + [reminder_id]
    with _database() as connection:
        cursor = connection.execute(
            f"UPDATE reminders SET {assignments} WHERE id = ?",
            values,
        )
        if cursor.rowcount == 0:
            return None
    return get_reminder(reminder_id)


def cancel_reminder(reminder_id: int) -> dict | None:
    reminder = get_reminder(reminder_id)
    if reminder is None:
        return None
    if reminder["status"] == "cancelled":
        return reminder
    return update_reminder(reminder_id, status="cancelled")


def due_reminders(now: str | datetime | None = None) -> list[dict]:
    if now is None:
        now_value = _now()
    elif isinstance(now, datetime):
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("Current time must include a timezone.")
        now_value = now.astimezone(timezone.utc).isoformat()
    else:
        parsed = datetime.fromisoformat(now)
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError("Current time must include a timezone.")
        now_value = parsed.astimezone(timezone.utc).isoformat()
    initialize_reminders()
    with _database() as connection:
        rows = connection.execute(
            """
            SELECT * FROM reminders
            WHERE status = 'pending' AND due_at <= ?
            ORDER BY due_at ASC
            """,
            (now_value,),
        ).fetchall()
    return [dict(row) for row in rows]


def claim_reminder_delivery(reminder_id: int) -> dict | None:
    _validate_id(reminder_id)
    initialize_reminders()
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT * FROM reminders WHERE id = ?",
            (reminder_id,),
        ).fetchone()
        if row is None:
            connection.rollback()
            return None
        reminder = dict(row)
        if reminder["status"] == "delivered":
            connection.commit()
            return {"reminder": reminder, "claimed": False, "reason": "already_delivered"}
        if reminder["status"] != "pending":
            connection.commit()
            return {"reminder": reminder, "claimed": False, "reason": "not_pending"}
        delivered_at = _now()
        cursor = connection.execute(
            """
            UPDATE reminders
            SET status = 'delivered', delivered_at = ?, updated_at = ?
            WHERE id = ? AND status = 'pending'
            """,
            (delivered_at, delivered_at, reminder_id),
        )
        if cursor.rowcount != 1:
            connection.commit()
            row = connection.execute(
                "SELECT * FROM reminders WHERE id = ?", (reminder_id,)
            ).fetchone()
            return (
                {"reminder": dict(row), "claimed": False, "reason": "already_claimed"}
                if row else None
            )
        connection.commit()
        row = connection.execute(
            "SELECT * FROM reminders WHERE id = ?", (reminder_id,)
        ).fetchone()
        return (
            {"reminder": dict(row), "claimed": True, "reason": None}
            if row else None
        )
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def claim_delivered(reminder_id: int) -> dict | None:
    """Backward-compatible helper returning the reminder record."""
    result = claim_reminder_delivery(reminder_id)
    return result["reminder"] if result else None


def retry_reminder_delivery(reminder_id: int, delivered_at: str) -> dict | None:
    _validate_id(reminder_id)
    if not isinstance(delivered_at, str) or not delivered_at:
        raise ValueError("The delivery claim timestamp is required.")
    initialize_reminders()
    with _database() as connection:
        row = connection.execute(
            "SELECT * FROM reminders WHERE id = ?", (reminder_id,)
        ).fetchone()
        if row is None:
            return None
        reminder = dict(row)
        if reminder["status"] != "delivered" or reminder["delivered_at"] != delivered_at:
            return reminder
        now = _now()
        connection.execute(
            """
            UPDATE reminders
            SET status = 'pending', delivered_at = NULL, updated_at = ?
            WHERE id = ? AND status = 'delivered' AND delivered_at = ?
            """,
            (now, reminder_id, delivered_at),
        )
    return get_reminder(reminder_id)
