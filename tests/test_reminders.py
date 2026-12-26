import sqlite3
import threading
from datetime import datetime, timezone

import pytest

from app import memory, reminders


@pytest.fixture
def reminder_db(tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "DATABASE_PATH", tmp_path / "reminders.db")
    reminders.initialize_reminders()
    return tmp_path


def test_reminder_crud_and_clear_status(reminder_db):
    reminder = reminders.create_reminder(
        "Call teacher",
        due_at="2027-12-26T10:00:00+05:45",
    )
    assert reminder["status"] == "pending"
    assert reminder["due_at"] == "2027-12-26T04:15:00+00:00"
    updated = reminders.update_reminder(reminder["id"], title="Call instructor")
    assert updated["title"] == "Call instructor"
    cancelled = reminders.cancel_reminder(reminder["id"])
    assert cancelled["status"] == "cancelled"


@pytest.mark.parametrize(
    "due_at",
    ["tomorrow", "2027-02-30T10:00:00+05:45", "2027-12-26T10:00:00"],
)
def test_reminder_rejects_invalid_dates_and_timezones(reminder_db, due_at):
    with pytest.raises(ValueError):
        reminders.create_reminder("Invalid", due_at=due_at)


def test_due_and_idempotent_delivery(reminder_db):
    reminder = reminders.create_reminder(
        "Due now",
        due_at="2020-01-01T10:00:00+00:00",
    )
    assert reminders.due_reminders("2020-01-01T11:00:00+00:00")
    first = reminders.claim_delivered(reminder["id"])
    second = reminders.claim_delivered(reminder["id"])
    assert first["status"] == "delivered"
    assert second["status"] == "delivered"
    assert first["delivered_at"] == second["delivered_at"]


def test_concurrent_delivery_claims(reminder_db):
    reminder = reminders.create_reminder(
        "Concurrent",
        due_at="2020-01-01T10:00:00+00:00",
    )
    results = []
    barrier = threading.Barrier(2)

    def claim():
        barrier.wait()
        results.append(reminders.claim_delivered(reminder["id"]))

    threads = [threading.Thread(target=claim) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    delivered = [item for item in results if item and item["status"] == "delivered"]
    assert delivered
    assert len({item["delivered_at"] for item in delivered}) == 1


def test_claim_result_distinguishes_claimed_and_already_delivered(reminder_db):
    reminder = reminders.create_reminder(
        "Claim result",
        due_at="2020-01-01T10:00:00+00:00",
    )
    first = reminders.claim_reminder_delivery(reminder["id"])
    second = reminders.claim_reminder_delivery(reminder["id"])
    assert first["claimed"] is True
    assert second["claimed"] is False
    assert second["reason"] == "lease_active"


def test_failed_delivery_retry(reminder_db):
    reminder = reminders.create_reminder(
        "Retry",
        due_at="2020-01-01T10:00:00+00:00",
    )
    claim = reminders.claim_reminder_delivery(reminder["id"])
    released = reminders.release_reminder_delivery(
        reminder["id"], claim["claim_token"]
    )
    assert released["success"] is True
    assert released["reminder"]["status"] == "pending"
    assert released["reminder"]["delivery_claim_token"] is None


def test_cancelled_during_polling_cannot_be_claimed(reminder_db):
    reminder = reminders.create_reminder(
        "Cancel race",
        due_at="2020-01-01T10:00:00+00:00",
    )
    assert reminders.due_reminders("2020-01-01T11:00:00+00:00")
    reminders.cancel_reminder(reminder["id"])
    claim = reminders.claim_reminder_delivery(reminder["id"])
    assert claim["claimed"] is False
    assert claim["reason"] == "not_pending"


NOW = datetime(2027, 1, 1, tzinfo=timezone.utc)


def test_lease_expiry_takeover_finalize_and_release(reminder_db):
    reminder = reminders.create_reminder(
        "Lease",
        due_at="2020-01-01T10:00:00+00:00",
    )
    first = reminders.claim_reminder_delivery(reminder["id"], now=NOW)
    assert first["claimed"] is True
    active = reminders.claim_reminder_delivery(
        reminder["id"], now=NOW + __import__("datetime").timedelta(seconds=30)
    )
    assert active["reason"] == "lease_active"
    takeover = reminders.claim_reminder_delivery(
        reminder["id"], now=NOW + __import__("datetime").timedelta(seconds=121)
    )
    assert takeover["claimed"] is True
    assert takeover["claim_token"] != first["claim_token"]
    wrong = reminders.finalize_reminder_delivery(
        reminder["id"], "wrong-token", now=NOW
    )
    assert wrong["success"] is False


def test_expired_and_unexpired_due_lease_filter(reminder_db):
    reminder = reminders.create_reminder(
        "Due lease",
        due_at="2020-01-01T10:00:00+00:00",
    )
    claim = reminders.claim_reminder_delivery(reminder["id"], now=NOW)
    assert reminder["id"] not in [item["id"] for item in reminders.due_reminders(NOW)]
    expired = NOW + __import__("datetime").timedelta(seconds=121)
    assert reminder["id"] in [item["id"] for item in reminders.due_reminders(expired)]


def test_cancelled_and_delivered_cannot_claim(reminder_db):
    cancelled = reminders.create_reminder("Cancelled", due_at="2020-01-01T10:00:00+00:00")
    reminders.cancel_reminder(cancelled["id"])
    assert reminders.claim_reminder_delivery(cancelled["id"], now=NOW)["reason"] == "not_pending"

    delivered = reminders.create_reminder("Delivered", due_at="2020-01-01T10:00:00+00:00")
    claim = reminders.claim_reminder_delivery(delivered["id"], now=NOW)
    finalized = reminders.finalize_reminder_delivery(
        delivered["id"], claim["claim_token"], now=NOW
    )
    assert finalized["success"] is True
    assert reminders.claim_reminder_delivery(delivered["id"], now=NOW)["reason"] == "already_delivered"


def test_finalize_expiry_stale_token_and_release(reminder_db):
    reminder = reminders.create_reminder("Finalize", due_at="2020-01-01T10:00:00+00:00")
    first = reminders.claim_reminder_delivery(reminder["id"], now=NOW)
    expired = NOW + __import__("datetime").timedelta(seconds=121)
    assert reminders.finalize_reminder_delivery(
        reminder["id"], first["claim_token"], now=expired
    )["reason"] == "lease_expired"
    second = reminders.claim_reminder_delivery(reminder["id"], now=expired)
    stale = reminders.finalize_reminder_delivery(
        reminder["id"], first["claim_token"], now=expired
    )
    assert stale["success"] is False
    released = reminders.release_reminder_delivery(reminder["id"], second["claim_token"])
    assert released["success"] is True
    assert released["reminder"]["status"] == "pending"
    assert reminders.release_reminder_delivery(reminder["id"], "wrong-token")["reason"] == "token_mismatch"


def test_additive_migration_preserves_records_and_is_repeatable(reminder_db):
    reminder = reminders.create_reminder("Existing", due_at="2020-01-01T10:00:00+00:00")
    reminders.initialize_reminders()
    reminders.initialize_reminders()
    assert reminders.get_reminder(reminder["id"])["title"] == "Existing"


def test_migration_adds_columns_to_existing_table(reminder_db):
    connection = memory.get_connection()
    connection.execute("DROP TABLE reminders")
    connection.execute(
        """
        CREATE TABLE reminders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            due_at TEXT NOT NULL,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            delivered_at TEXT
        )
        """
    )
    connection.execute(
        """
        INSERT INTO reminders (
            title, description, due_at, status, created_at, updated_at, delivered_at
        ) VALUES ('Legacy', '', '2020-01-01T10:00:00+00:00',
                  'pending', '2020-01-01T00:00:00+00:00',
                  '2020-01-01T00:00:00+00:00', NULL)
        """
    )
    connection.commit()
    connection.close()
    reminders.initialize_reminders()
    reminder = reminders.list_reminders()[0]
    assert reminder["title"] == "Legacy"
    assert reminder["delivery_claim_token"] is None


def test_concurrent_lease_claims(reminder_db):
    reminder = reminders.create_reminder(
        "Concurrent lease",
        due_at="2020-01-01T10:00:00+00:00",
    )
    barrier = threading.Barrier(2)
    results = []

    def claim():
        barrier.wait()
        results.append(
            reminders.claim_reminder_delivery(reminder["id"], now=NOW)
        )

    threads = [threading.Thread(target=claim) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sum(1 for result in results if result["claimed"]) == 1
    assert sum(1 for result in results if not result["claimed"]) == 1


def test_old_owner_cannot_release_newer_claim(reminder_db):
    reminder = reminders.create_reminder(
        "Older release",
        due_at="2020-01-01T10:00:00+00:00",
    )
    older = reminders.claim_reminder_delivery(reminder["id"], now=NOW)
    newer = reminders.claim_reminder_delivery(
        reminder["id"],
        now=NOW + __import__("datetime").timedelta(seconds=121),
    )
    assert newer["claimed"] is True
    released = reminders.release_reminder_delivery(
        reminder["id"], older["claim_token"]
    )
    assert released["success"] is False
    assert reminders.get_reminder(reminder["id"])["delivery_claim_token"] == newer["claim_token"]


def test_delivered_and_cancelled_records_survive_migration(reminder_db):
    delivered = reminders.create_reminder(
        "Delivered legacy",
        due_at="2020-01-01T10:00:00+00:00",
    )
    cancelled = reminders.create_reminder(
        "Cancelled legacy",
        due_at="2020-01-01T10:00:00+00:00",
    )
    reminders.cancel_reminder(cancelled["id"])
    claim = reminders.claim_reminder_delivery(delivered["id"], now=NOW)
    reminders.finalize_reminder_delivery(
        delivered["id"], claim["claim_token"], now=NOW
    )
    reminders.initialize_reminders()
    assert reminders.get_reminder(delivered["id"])["status"] == "delivered"
    assert reminders.get_reminder(cancelled["id"])["status"] == "cancelled"


def test_expired_lease_cannot_be_finalized_by_older_owner(reminder_db):
    reminder = reminders.create_reminder(
        "Expired finalize",
        due_at="2020-01-01T10:00:00+00:00",
    )
    claim = reminders.claim_reminder_delivery(reminder["id"], now=NOW)
    expired = NOW + __import__("datetime").timedelta(seconds=121)
    result = reminders.finalize_reminder_delivery(
        reminder["id"], claim["claim_token"], now=expired
    )
    assert result["success"] is False
    assert result["reason"] == "lease_expired"
