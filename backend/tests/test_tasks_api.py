from fastapi.testclient import TestClient

from app import memory, tasks
from backend.app.main import app


client = TestClient(app)


def test_configured_timezone(monkeypatch):
    monkeypatch.setenv("IRRU_TIMEZONE", "America/New_York")
    response = client.get("/api/v1/config/timezone")
    assert response.status_code == 200
    assert response.json() == {"timezone": "America/New_York"}


def test_task_api_crud(tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "DATABASE_PATH", tmp_path / "tasks.db")

    created = client.post(
        "/api/v1/tasks",
        json={
            "title": "Study Python",
            "priority": "high",
        },
    )
    assert created.status_code == 201
    task_id = created.json()["id"]

    listing = client.get("/api/v1/tasks?status=pending")
    assert listing.status_code == 200
    assert listing.json()[0]["title"] == "Study Python"

    completed = client.post(f"/api/v1/tasks/{task_id}/complete")
    assert completed.status_code == 200
    assert completed.json()["status"] == "completed"

    updated = client.patch(
        f"/api/v1/tasks/{task_id}",
        json={"priority": "urgent"},
    )
    assert updated.status_code == 200
    assert updated.json()["priority"] == "urgent"


def test_task_delete_requires_confirmation(tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "DATABASE_PATH", tmp_path / "delete.db")
    created = client.post(
        "/api/v1/tasks",
        json={"title": "Temporary"},
    )
    task_id = created.json()["id"]

    response = client.delete(f"/api/v1/tasks/{task_id}")
    assert response.status_code == 409
    assert tasks.get_task(task_id) is not None

    confirmed = client.delete(
        f"/api/v1/tasks/{task_id}?confirm=true"
    )
    assert confirmed.status_code == 204
    assert tasks.get_task(task_id) is None


def test_task_api_validates_timezone(tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "DATABASE_PATH", tmp_path / "timezone.db")

    response = client.post(
        "/api/v1/tasks",
        json={
            "title": "Timezone task",
            "due_at": "2026-12-26T10:00:00",
        },
    )

    assert response.status_code == 422
