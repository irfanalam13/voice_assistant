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


def test_reminder_claim_distinguishes_new_and_already_claimed(tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "DATABASE_PATH", tmp_path / "reminder-claim.db")
    created = client.post(
        "/api/v1/reminders",
        json={"title": "Claim", "due_at": "2020-01-01T10:00:00+00:00"},
    )
    reminder_id = created.json()["id"]
    first = client.post(f"/api/v1/reminders/{reminder_id}/claim")
    second = client.post(f"/api/v1/reminders/{reminder_id}/claim")
    assert first.status_code == 200
    assert first.json()["claimed"] is True
    assert second.status_code == 200
    assert second.json()["claimed"] is False
    assert second.json()["reason"] == "lease_active"


def test_failed_delivery_can_be_retried(tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "DATABASE_PATH", tmp_path / "reminder-retry.db")
    created = client.post(
        "/api/v1/reminders",
        json={"title": "Retry", "due_at": "2020-01-01T10:00:00+00:00"},
    )
    reminder_id = created.json()["id"]
    claim = client.post(f"/api/v1/reminders/{reminder_id}/claim").json()
    released = client.post(
        f"/api/v1/reminders/{reminder_id}/release",
        json={"claim_token": claim["claim_token"]},
    )
    assert released.status_code == 200
    assert released.json()["success"] is True
    legacy = client.post(
        f"/api/v1/reminders/{reminder_id}/retry",
        json={"delivered_at": "2020-01-01T10:00:00+00:00"},
    )
    assert legacy.status_code == 410


def test_reminder_due_at_cannot_be_cleared(tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "DATABASE_PATH", tmp_path / "reminder-clear.db")
    created = client.post(
        "/api/v1/reminders",
        json={"title": "No clear", "due_at": "2027-12-26T10:00:00+00:00"},
    )
    response = client.patch(
        f"/api/v1/reminders/{created.json()['id']}",
        json={"due_at": None},
    )
    assert response.status_code == 422


def test_lease_finalize_and_release_api(tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "DATABASE_PATH", tmp_path / "reminder-lease-api.db")
    created = client.post(
        "/api/v1/reminders",
        json={"title": "Lease", "due_at": "2020-01-01T10:00:00+00:00"},
    )
    reminder_id = created.json()["id"]
    claim = client.post(f"/api/v1/reminders/{reminder_id}/claim").json()
    assert claim["claimed"] is True
    assert claim["claim_token"]

    wrong = client.post(
        f"/api/v1/reminders/{reminder_id}/finalize",
        json={"claim_token": "x" * 32},
    )
    assert wrong.status_code == 200
    assert wrong.json()["success"] is False

    finalized = client.post(
        f"/api/v1/reminders/{reminder_id}/finalize",
        json={"claim_token": claim["claim_token"]},
    )
    assert finalized.status_code == 200
    assert finalized.json()["success"] is True
    assert finalized.json()["reminder"]["status"] == "delivered"


def test_release_api_returns_pending(tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "DATABASE_PATH", tmp_path / "reminder-release-api.db")
    created = client.post(
        "/api/v1/reminders",
        json={"title": "Release", "due_at": "2020-01-01T10:00:00+00:00"},
    )
    reminder_id = created.json()["id"]
    claim = client.post(f"/api/v1/reminders/{reminder_id}/claim").json()
    released = client.post(
        f"/api/v1/reminders/{reminder_id}/release",
        json={"claim_token": claim["claim_token"]},
    )
    assert released.status_code == 200
    assert released.json()["success"] is True
    assert released.json()["reminder"]["status"] == "pending"
