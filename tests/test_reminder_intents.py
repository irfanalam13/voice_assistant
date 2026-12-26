import pytest

from app import memory, reminders
from app.tools.intent_router import detect_tool_intent


@pytest.fixture
def reminder_db(tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "DATABASE_PATH", tmp_path / "reminders.db")
    reminders.initialize_reminders()
    return tmp_path


@pytest.mark.parametrize(
    "message",
    [
        "Remind me to call my teacher tomorrow at 9 AM",
        "Set a reminder to study Python in 2 hours",
        "Remind me today at 8 PM to finish my assignment",
    ],
)
def test_natural_language_reminder_creation(reminder_db, message):
    intent = detect_tool_intent(message)
    assert intent["tool_name"] == "reminder_create"
    assert intent["arguments"]["title"]
    assert intent["arguments"]["due_at"].endswith("+00:00")


def test_reminder_listing(reminder_db):
    assert detect_tool_intent("Show my reminders")["tool_name"] == "reminder_list"


def test_ambiguous_reminder_reference(reminder_db):
    reminders.create_reminder("Study Python", due_at="2027-12-26T10:00:00+00:00")
    reminders.create_reminder("Python practice", due_at="2027-12-27T10:00:00+00:00")
    intent = detect_tool_intent("Cancel my Python reminder")
    assert intent["tool_name"] == "reminder_needs_clarification"


def test_reminder_cancellation(reminder_db):
    reminders.create_reminder("Meeting", due_at="2027-12-26T10:00:00+00:00")
    intent = detect_tool_intent("Cancel my meeting reminder")
    assert intent["tool_name"] == "reminder_cancel"
