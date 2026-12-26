import sqlite3
import threading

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
    assert len(delivered) == 2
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
    assert second["reason"] == "already_delivered"


def test_failed_delivery_retry(reminder_db):
    reminder = reminders.create_reminder(
        "Retry",
        due_at="2020-01-01T10:00:00+00:00",
    )
    claim = reminders.claim_reminder_delivery(reminder["id"])
    retried = reminders.retry_reminder_delivery(
        reminder["id"],
        claim["reminder"]["delivered_at"],
    )
    assert retried["status"] == "pending"
    assert retried["delivered_at"] is None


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
