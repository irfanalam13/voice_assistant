from fastapi.testclient import TestClient

from app import memory
from app import reminders, tasks
from backend.app.main import app


client = TestClient(app)


def test_planning_briefing_api_structure(tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "DATABASE_PATH", tmp_path / "planning-api.db")
    monkeypatch.setenv("IRRU_TIMEZONE", "Asia/Kathmandu")
    response = client.get("/api/v1/planning/briefing?date=2027-01-10")
    assert response.status_code == 200
    body = response.json()
    assert body["local_date"] == "2027-01-10"
    assert body["timezone"] == "Asia/Kathmandu"
    for key in (
        "overdue_tasks",
        "today_tasks",
        "upcoming_tasks",
        "tasks_without_deadlines",
        "completed_today",
        "today_reminders",
        "upcoming_reminders",
        "recommended_priorities",
        "counts",
    ):
        assert key in body


def test_planning_briefing_api_validates_date(tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "DATABASE_PATH", tmp_path / "planning-invalid.db")
    assert client.get("/api/v1/planning/briefing?date=2027-02-30").status_code == 422
    assert client.get("/api/v1/planning/briefing?date=2027/01/10").status_code == 422


def test_planning_briefing_does_not_modify_records(tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "DATABASE_PATH", tmp_path / "planning-readonly.db")
    monkeypatch.setenv("IRRU_TIMEZONE", "Asia/Kathmandu")
    tasks.initialize_tasks()
    reminders.initialize_reminders()
    task = tasks.create_task("Read only", due_at="2027-01-10T10:00:00+00:00")
    reminder = reminders.create_reminder(
        "Read only reminder",
        due_at="2027-01-10T10:00:00+00:00",
    )
    before_tasks = tasks.list_tasks(limit=100)
    before_reminders = reminders.list_reminders()
    response = client.get("/api/v1/planning/briefing?date=2027-01-10")
    assert response.status_code == 200
    assert tasks.list_tasks(limit=100) == before_tasks
    assert reminders.list_reminders() == before_reminders
    assert tasks.get_task(task["id"])["title"] == "Read only"
    assert reminders.get_reminder(reminder["id"])["title"] == "Read only reminder"
