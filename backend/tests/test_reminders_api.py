from fastapi.testclient import TestClient

from app import memory, reminders
from backend.app.main import app


client = TestClient(app)


def test_reminder_api_crud_due_and_delivery(tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "DATABASE_PATH", tmp_path / "reminders.db")
    created = client.post(
        "/api/v1/reminders",
        json={"title": "Call", "due_at": "2020-01-01T10:00:00+00:00"},
    )
    assert created.status_code == 201
    reminder_id = created.json()["id"]

    listing = client.get("/api/v1/reminders")
    assert listing.status_code == 200
    assert listing.json()[0]["title"] == "Call"

    due = client.get("/api/v1/reminders/due")
    assert due.status_code == 200
    assert any(item["id"] == reminder_id for item in due.json())

    delivered = client.post(f"/api/v1/reminders/{reminder_id}/delivered")
    assert delivered.status_code == 200
    assert delivered.json()["status"] == "delivered"

    duplicate = client.post(f"/api/v1/reminders/{reminder_id}/delivered")
    assert duplicate.status_code == 200
    assert duplicate.json()["delivered_at"] == delivered.json()["delivered_at"]


def test_reminder_api_validation(tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "DATABASE_PATH", tmp_path / "reminders-validation.db")
    naive = client.post(
        "/api/v1/reminders",
        json={"title": "Naive", "due_at": "2027-12-26T10:00:00"},
    )
    assert naive.status_code == 422

    missing = client.get("/api/v1/reminders/999")
    assert missing.status_code == 404
