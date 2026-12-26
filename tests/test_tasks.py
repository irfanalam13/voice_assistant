import sqlite3

import pytest

from app import memory
from app import tasks


@pytest.fixture
def task_db(tmp_path, monkeypatch):
    db_path = tmp_path / "test_tasks.db"
    monkeypatch.setattr(memory, "DATABASE_PATH", db_path)

    tasks.initialize_tasks()

    return db_path


def test_create_task_with_defaults(task_db):
    task = tasks.create_task("Build Jarvis")

    assert task["title"] == "Build Jarvis"
    assert task["description"] == ""
    assert task["status"] == "pending"
    assert task["priority"] == "medium"
    assert task["due_at"] is None
    assert task["completed_at"] is None


def test_create_task_trims_text(task_db):
    task = tasks.create_task(
        "  Build Jarvis  ",
        description="  Implement task manager  ",
    )

    assert task["title"] == "Build Jarvis"
    assert task["description"] == "Implement task manager"


def test_create_task_rejects_empty_title(task_db):
    with pytest.raises(ValueError, match="title cannot be empty"):
        tasks.create_task("   ")


def test_create_task_rejects_invalid_priority(task_db):
    with pytest.raises(ValueError, match="Priority must be one of"):
        tasks.create_task("Build Jarvis", priority="critical")


def test_create_task_rejects_non_string_description(task_db):
    with pytest.raises(ValueError, match="description must be a string"):
        tasks.create_task("Build Jarvis", description=123)


def test_due_date_is_normalized_to_utc(task_db):
    task = tasks.create_task(
        "Submit assignment",
        due_at="2027-12-26T10:00:00+05:45",
    )

    assert task["due_at"] == "2027-12-26T04:15:00+00:00"


def test_due_date_requires_timezone(task_db):
    with pytest.raises(ValueError, match="include a timezone"):
        tasks.create_task(
            "Submit assignment",
            due_at="2026-12-26T10:00:00",
        )


def test_due_date_rejects_invalid_format(task_db):
    with pytest.raises(ValueError, match="valid ISO 8601"):
        tasks.create_task("Submit assignment", due_at="tomorrow")


def test_get_task_returns_none_for_missing_id(task_db):
    assert tasks.get_task(999) is None


def test_list_tasks_returns_created_tasks(task_db):
    tasks.create_task("First task")
    tasks.create_task("Second task")

    result = tasks.list_tasks()

    assert len(result) == 2
    assert {task["title"] for task in result} == {
        "First task",
        "Second task",
    }


def test_list_tasks_filters_by_status(task_db):
    first = tasks.create_task("First task")
    tasks.create_task("Second task")

    tasks.complete_task(first["id"])

    result = tasks.list_tasks(status="completed")

    assert len(result) == 1
    assert result[0]["title"] == "First task"


def test_list_tasks_rejects_invalid_status(task_db):
    with pytest.raises(ValueError, match="Status must be one of"):
        tasks.list_tasks(status="unknown")


def test_update_task_changes_fields(task_db):
    task = tasks.create_task("Old title")

    updated = tasks.update_task(
        task["id"],
        title="New title",
        priority="high",
        description="Updated description",
    )

    assert updated["title"] == "New title"
    assert updated["priority"] == "high"
    assert updated["description"] == "Updated description"


def test_update_task_can_clear_due_date(task_db):
    task = tasks.create_task(
        "Task",
        due_at="2027-12-26T10:00:00+05:45",
    )

    updated = tasks.update_task(task["id"], due_at=None)

    assert updated["due_at"] is None


def test_update_task_can_change_status(task_db):
    task = tasks.create_task("Task")

    updated = tasks.update_task(
        task["id"],
        status="in_progress",
    )

    assert updated["status"] == "in_progress"
    assert updated["completed_at"] is None


def test_update_missing_task_returns_none(task_db):
    assert tasks.update_task(999, title="Missing") is None


def test_complete_task_records_completion(task_db):
    task = tasks.create_task("Finish project")

    completed = tasks.complete_task(task["id"])

    assert completed["status"] == "completed"
    assert completed["completed_at"] is not None


def test_complete_task_is_idempotent(task_db):
    task = tasks.create_task("Finish project")

    first = tasks.complete_task(task["id"])
    second = tasks.complete_task(task["id"])

    assert first["completed_at"] == second["completed_at"]


def test_delete_task(task_db):
    task = tasks.create_task("Temporary task")

    assert tasks.delete_task(task["id"]) is True
    assert tasks.get_task(task["id"]) is None


def test_delete_missing_task_returns_false(task_db):
    assert tasks.delete_task(999) is False


def test_invalid_task_ids_are_rejected(task_db):
    for task_id in (0, -1, True, "1"):
        with pytest.raises(ValueError, match="positive integer"):
            tasks.get_task(task_id)


def test_tasks_persist_in_sqlite(task_db):
    task = tasks.create_task("Persistent task")

    with sqlite3.connect(task_db) as connection:
        row = connection.execute(
            "SELECT title, status FROM tasks WHERE id = ?",
            (task["id"],),
        ).fetchone()

    assert row == ("Persistent task", "pending")
