from fastapi.testclient import TestClient

from backend.app.main import app


client = TestClient(app)


def test_health_endpoint_returns_success():
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "personal-ai-assistance-api",
    }


def test_api_identity_is_irru():
    assert app.title == "IRRU API"
    assert "IRRU" in app.description
