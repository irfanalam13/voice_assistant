
import pytest

from app.memory_retriever import retrieve_fact


# Fake database facts: no real SQLite database is modified.
FAKE_FACTS = [
    {
        "id": 1,
        "category": "skills",
        "fact_key": "learning_technologies",
        "fact_value": "FastAPI",
        "source_message_id": 18,
    },
    {
        "id": 2,
        "category": "projects",
        "fact_key": "current_project",
        "fact_value": "personal AI assistant",
        "source_message_id": 18,
    },
]


@pytest.fixture
def mock_facts(monkeypatch):
    """Replace database retrieval with predictable test data."""

    monkeypatch.setattr(
        "app.memory_retriever.get_facts",
        lambda category=None: FAKE_FACTS,
    )


def test_retrieve_learning_technology(mock_facts):
    result = retrieve_fact("What technology am I learning?")

    assert result["status"] == "FOUND"
    assert result["fact"]["fact_value"] == "FastAPI"


def test_retrieve_current_project(mock_facts):
    result = retrieve_fact("What project am I currently building?")

    assert result["status"] == "FOUND"
    assert result["fact"]["fact_value"] == "personal AI assistant"


def test_unknown_personal_information(mock_facts):
    result = retrieve_fact("What is my favorite programming language?")

    assert result["status"] == "UNKNOWN"
    assert result["fact"] is None


def test_unknown_relationship(mock_facts):
    result = retrieve_fact(
        "Is my current project the same as my favorite project?"
    )

    assert result["status"] == "UNKNOWN"
    assert result["fact"] is None


def test_unknown_project_goal(mock_facts):
    result = retrieve_fact("What are we building toward?")

    assert result["status"] == "UNKNOWN"
    assert result["fact"] is None


def test_general_fastapi_question(mock_facts):
    result = retrieve_fact("Explain how FastAPI works.")

    assert result["status"] == "NOT_PERSONAL"
    assert result["fact"] is None


def test_general_django_question(mock_facts):
    result = retrieve_fact("How does Django ORM work?")

    assert result["status"] == "NOT_PERSONAL"
    assert result["fact"] is None


def test_empty_question():
    with pytest.raises(ValueError):
        retrieve_fact("")


def test_whitespace_question():
    with pytest.raises(ValueError):
        retrieve_fact("   ")
