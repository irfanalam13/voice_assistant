from contextlib import contextmanager
from datetime import datetime, timezone
from datetime import timedelta
import secrets
from typing import Any

from app.memory import get_connection


REMINDER_STATUSES = {"pending", "delivered", "cancelled"}
_UNSET = object()
DEFAULT_DELIVERY_LEASE_SECONDS = 120


def _lease_seconds() -> int:
    import os

    try:
        value = int(os.getenv("IRRU_REMINDER_LEASE_SECONDS", DEFAULT_DELIVERY_LEASE_SECONDS))
    except (TypeError, ValueError):
        value = DEFAULT_DELIVERY_LEASE_SECONDS
    return max(1, value)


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
                delivered_at TEXT,
                delivery_claim_token TEXT,
                delivery_claimed_at TEXT,
                delivery_lease_expires_at TEXT
            )
            """
        )
        columns = {
            row[1]
            for row in connection.execute("PRAGMA table_info(reminders)").fetchall()
        }
        for column in (
            "delivery_claim_token",
            "delivery_claimed_at",
            "delivery_lease_expires_at",
        ):
            if column not in columns:
                connection.execute(f"ALTER TABLE reminders ADD COLUMN {column} TEXT")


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
    now = _now()
    initialize_reminders()
    with _database() as connection:
        connection.execute(
            """
            UPDATE reminders
            SET status = 'cancelled', updated_at = ?,
                delivery_claim_token = NULL, delivery_claimed_at = NULL,
                delivery_lease_expires_at = NULL
            WHERE id = ?
            """,
            (now, reminder_id),
        )
    return get_reminder(reminder_id)


def _normalize_now(now: str | datetime | None) -> datetime:
    if now is None:
        return datetime.now(timezone.utc)
    elif isinstance(now, datetime):
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("Current time must include a timezone.")
        return now.astimezone(timezone.utc)
    try:
        parsed = datetime.fromisoformat(str(now))
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError("Current time must be a valid timezone-aware datetime.") from error
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("Current time must include a timezone.")
    return parsed.astimezone(timezone.utc)


def due_reminders(now: str | datetime | None = None) -> list[dict]:
    now_value = _normalize_now(now).isoformat()
    initialize_reminders()
    with _database() as connection:
        rows = connection.execute(
            """
            SELECT * FROM reminders
            WHERE status = 'pending'
              AND due_at <= ?
              AND (
                delivery_lease_expires_at IS NULL
                OR delivery_lease_expires_at <= ?
              )
            ORDER BY due_at ASC
            """,
            (now_value, now_value),
        ).fetchall()
    return [dict(row) for row in rows]


def claim_reminder_delivery(
    reminder_id: int,
    *,
    now: str | datetime | None = None,
) -> dict | None:
    _validate_id(reminder_id)
    initialize_reminders()
    now_value = _normalize_now(now)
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
            return {
                "reminder": reminder,
                "claimed": False,
                "reason": "already_delivered",
                "claim_token": None,
            }
        if reminder["status"] != "pending":
            connection.commit()
            return {"reminder": reminder, "claimed": False, "reason": "not_pending", "claim_token": None}
        expires = reminder.get("delivery_lease_expires_at")
        if expires:
            try:
                expires_value = datetime.fromisoformat(expires)
            except (TypeError, ValueError, OverflowError):
                expires_value = None
            if expires_value is not None:
                if expires_value.tzinfo is None:
                    expires_value = expires_value.replace(tzinfo=timezone.utc)
                if expires_value.astimezone(timezone.utc) > now_value:
                    connection.commit()
                    return {
                        "reminder": reminder,
                        "claimed": False,
                        "reason": "lease_active",
                        "claim_token": None,
                    }
        token = secrets.token_urlsafe(32)
        claimed_at = now_value.isoformat()
        expires_at = (now_value + timedelta(seconds=_lease_seconds())).isoformat()
        cursor = connection.execute(
            """
            UPDATE reminders
            SET delivery_claim_token = ?, delivery_claimed_at = ?,
                delivery_lease_expires_at = ?, updated_at = ?
            WHERE id = ? AND status = 'pending'
            """,
            (token, claimed_at, expires_at, claimed_at, reminder_id),
        )
        if cursor.rowcount != 1:
            connection.commit()
            row = connection.execute(
                "SELECT * FROM reminders WHERE id = ?", (reminder_id,)
            ).fetchone()
            return (
                {"reminder": dict(row), "claimed": False, "reason": "already_claimed", "claim_token": None}
                if row else None
            )
        connection.commit()
        row = connection.execute(
            "SELECT * FROM reminders WHERE id = ?", (reminder_id,)
        ).fetchone()
        return (
            {
                "reminder": dict(row),
                "claimed": True,
                "reason": None,
                "claim_token": token,
            }
            if row else None
        )
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def claim_delivered(reminder_id: int) -> dict | None:
    """Legacy compatibility: acquire a lease and finalize it immediately."""
    result = claim_reminder_delivery(reminder_id)
    if not result or not result["claimed"]:
        return result["reminder"] if result else None
    finalized = finalize_reminder_delivery(
        reminder_id,
        result["claim_token"],
        now=datetime.now(timezone.utc),
    )
    return finalized["reminder"] if finalized.get("success") else result["reminder"]


def finalize_reminder_delivery(
    reminder_id: int,
    claim_token: str,
    *,
    now: str | datetime | None = None,
) -> dict:
    _validate_id(reminder_id)
    if not isinstance(claim_token, str) or not claim_token.strip():
        return {"success": False, "reason": "invalid_token", "reminder": get_reminder(reminder_id)}
    now_value = _normalize_now(now)
    initialize_reminders()
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT * FROM reminders WHERE id = ?", (reminder_id,)
        ).fetchone()
        if row is None:
            connection.rollback()
            return {"success": False, "reason": "not_found", "reminder": None}
        reminder = dict(row)
        if reminder["status"] == "cancelled":
            connection.rollback()
            return {"success": False, "reason": "cancelled", "reminder": reminder}
        if reminder["status"] == "delivered":
            connection.commit()
            return {"success": False, "reason": "already_delivered", "reminder": reminder}
        if reminder.get("delivery_claim_token") != claim_token:
            connection.rollback()
            return {"success": False, "reason": "token_mismatch", "reminder": reminder}
        expires = reminder.get("delivery_lease_expires_at")
        if not expires:
            connection.rollback()
            return {"success": False, "reason": "lease_missing", "reminder": reminder}
        expires_value = datetime.fromisoformat(expires)
        if expires_value.tzinfo is None:
            expires_value = expires_value.replace(tzinfo=timezone.utc)
        if expires_value.astimezone(timezone.utc) <= now_value:
            connection.rollback()
            return {"success": False, "reason": "lease_expired", "reminder": reminder}
        delivered_at = now_value.isoformat()
        cursor = connection.execute(
            """
            UPDATE reminders
            SET status = 'delivered', delivered_at = ?, updated_at = ?,
                delivery_claim_token = NULL, delivery_claimed_at = NULL,
                delivery_lease_expires_at = NULL
            WHERE id = ? AND status = 'pending'
              AND delivery_claim_token = ?
              AND delivery_lease_expires_at > ?
            """,
            (
                delivered_at,
                delivered_at,
                reminder_id,
                claim_token,
                now_value.isoformat(),
            ),
        )
        if cursor.rowcount != 1:
            connection.rollback()
            row = connection.execute(
                "SELECT * FROM reminders WHERE id = ?", (reminder_id,)
            ).fetchone()
            return {
                "success": False,
                "reason": "stale_claim",
                "reminder": dict(row) if row else None,
            }
        connection.commit()
        row = connection.execute(
            "SELECT * FROM reminders WHERE id = ?", (reminder_id,)
        ).fetchone()
        return {"success": True, "reason": None, "reminder": dict(row)}
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def release_reminder_delivery(
    reminder_id: int,
    claim_token: str,
) -> dict:
    _validate_id(reminder_id)
    if not isinstance(claim_token, str) or not claim_token.strip():
        return {"success": False, "reason": "invalid_token", "reminder": get_reminder(reminder_id)}
    initialize_reminders()
    now_value = _now()
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        cursor = connection.execute(
            """
            UPDATE reminders
            SET delivery_claim_token = NULL, delivery_claimed_at = NULL,
                delivery_lease_expires_at = NULL, updated_at = ?
            WHERE id = ? AND status = 'pending'
              AND delivery_claim_token = ?
            """,
            (now_value, reminder_id, claim_token),
        )
        if cursor.rowcount != 1:
            connection.rollback()
            row = connection.execute(
                "SELECT * FROM reminders WHERE id = ?", (reminder_id,)
            ).fetchone()
            reminder = dict(row) if row else None
            reason = "not_found" if reminder is None else "token_mismatch"
            return {"success": False, "reason": reason, "reminder": reminder}
        connection.commit()
        row = connection.execute(
            "SELECT * FROM reminders WHERE id = ?", (reminder_id,)
        ).fetchone()
        return {"success": True, "reason": None, "reminder": dict(row)}
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def retry_reminder_delivery(reminder_id: int, delivered_at: str) -> dict | None:
    """Legacy timestamp retry is disabled; token-owned release/finalize are required."""
    _validate_id(reminder_id)
    return get_reminder(reminder_id)
