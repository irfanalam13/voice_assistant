import json
from unittest.mock import MagicMock

import pytest

from app import llm


def mock_ollama(monkeypatch):
    """Mock Ollama's HTTP response and capture the outgoing payload."""

    captured = {}

    response = MagicMock()
    response.read.return_value = json.dumps({
        "message": {
            "content": "This is a test response."
        }
    }).encode("utf-8")

    response.__enter__.return_value = response
    response.__exit__.return_value = None

    def fake_urlopen(request, timeout):
        captured["payload"] = json.loads(
            request.data.decode("utf-8")
        )
        captured["timeout"] = timeout
        return response

    monkeypatch.setattr(llm, "urlopen", fake_urlopen)

    return captured


def test_generate_response_includes_memory_rules_without_facts(monkeypatch):
    captured = mock_ollama(monkeypatch)

    result = llm.generate_response(
        "Explain Django.",
        facts=[],
    )

    system_content = captured["payload"]["messages"][0]["content"]

    assert result == "This is a test response."
    assert "MEMORY USAGE RULES" in system_content
    assert "VERIFIED PERSONAL FACTS" not in system_content


def test_generate_response_includes_verified_facts(monkeypatch):
    captured = mock_ollama(monkeypatch)

    llm.generate_response(
        "What am I learning?",
        facts=[
            {
                "fact_key": "learning_technologies",
                "fact_value": "Django and React",
            }
        ],
    )

    system_content = captured["payload"]["messages"][0]["content"]

    assert "VERIFIED PERSONAL FACTS" in system_content
    assert "learning_technologies: Django and React" in system_content


def test_generate_response_includes_historical_conversations(monkeypatch):
    captured = mock_ollama(monkeypatch)

    llm.generate_response(
        "Continue our Django discussion.",
        conversation_memories=[
            {
                "user_message": "How do Django models work?",
                "assistant_message": "Models define database structure.",
                "similarity": 0.92,
            }
        ],
    )

    system_content = captured["payload"]["messages"][0]["content"]

    assert "RELEVANT HISTORICAL CONVERSATIONS" in system_content
    assert "How do Django models work?" in system_content
    assert "Models define database structure." in system_content
    assert "not verified personal facts" in system_content


def test_generate_response_keeps_recent_history_and_current_prompt(monkeypatch):
    captured = mock_ollama(monkeypatch)

    llm.generate_response(
        "Explain Django REST Framework.",
        history=[
            {"role": "user", "content": "What is Django?"},
            {"role": "assistant", "content": "A Python web framework."},
        ],
    )

    messages = captured["payload"]["messages"]

    assert messages[1] == {
        "role": "user",
        "content": "What is Django?",
    }

    assert messages[2] == {
        "role": "assistant",
        "content": "A Python web framework.",
    }

    assert messages[3] == {
        "role": "user",
        "content": "Explain Django REST Framework.",
    }


def test_generate_response_rejects_empty_prompt():
    with pytest.raises(ValueError, match="Prompt cannot be empty"):
        llm.generate_response("   ")


def test_generate_response_rejects_empty_ollama_response(monkeypatch):
    response = MagicMock()
    response.read.return_value = json.dumps({
        "message": {"content": ""}
    }).encode("utf-8")

    response.__enter__.return_value = response
    response.__exit__.return_value = None

    monkeypatch.setattr(
        llm,
        "urlopen",
        lambda request, timeout: response,
    )

    with pytest.raises(RuntimeError, match="empty response"):
        llm.generate_response("Hello")
