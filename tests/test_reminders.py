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
