import pytest

from app import memory, tasks
from app.tools.intent_router import detect_tool_intent


@pytest.fixture
def task_db(tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "DATABASE_PATH", tmp_path / "tasks.db")
    tasks.initialize_tasks()
    return tmp_path


def test_natural_language_task_creation(task_db):
    intent = detect_tool_intent("Create a task to study Python")
    assert intent["tool_name"] == "task_create"
    assert intent["arguments"]["title"] == "study Python"


def test_high_priority_creation(task_db):
    intent = detect_tool_intent(
        "Add a high-priority task to finish my assignment"
    )
    assert intent["tool_name"] == "task_create"
    assert intent["arguments"]["title"] == "finish my assignment"
    assert intent["arguments"]["priority"] == "high"


def test_task_listing_filters(task_db):
    assert detect_tool_intent("Show pending tasks")["arguments"] == {
        "status": "pending"
    }
    assert detect_tool_intent("Show completed tasks")["arguments"] == {
        "status": "completed"
    }


def test_complete_task_resolves_unique_title(task_db):
    tasks.create_task("Python assignment")
    intent = detect_tool_intent(
        "Mark my Python assignment as completed"
    )
    assert intent["tool_name"] == "task_complete"
    assert intent["arguments"]["task_id"] > 0


def test_ambiguous_task_reference_requests_clarification(task_db):
    tasks.create_task("Study Python")
    tasks.create_task("Python assignment")
    intent = detect_tool_intent("Mark Python as completed")
    assert intent["tool_name"] == "task_needs_clarification"


def test_delete_requires_explicit_confirmation(task_db):
    tasks.create_task("Old assignment")
    intent = detect_tool_intent("Delete task Old assignment")
    assert intent["tool_name"] == "task_needs_clarification"

    intent = detect_tool_intent("Delete task Old assignment confirmed")
    assert intent["tool_name"] == "task_delete"
    assert intent["arguments"]["confirmed"] is True


def test_relative_due_date_uses_configured_timezone(task_db):
    intent = detect_tool_intent(
        "Create a task to submit report due tomorrow at 5pm"
    )
    assert intent["tool_name"] == "task_create"
    assert intent["arguments"]["due_at"].endswith("+00:00")


def test_information_question_does_not_create_task(task_db):
    assert detect_tool_intent("Explain how Python tasks work") is None
