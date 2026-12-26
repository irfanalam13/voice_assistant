import json
from io import BytesIO

import pytest

from app import embeddings, ollama_settings


def mock_ollama_response(monkeypatch, payload):
    response = BytesIO(json.dumps(payload).encode("utf-8"))

    monkeypatch.setattr(
        embeddings,
        "urlopen",
        lambda request, timeout: response,
    )


def test_generate_embedding_accepts_variable_dimensions(monkeypatch):
    mock_ollama_response(
        monkeypatch,
        {"embeddings": [[0.1, 0.2, 0.3]]},
    )

    result = embeddings.generate_embedding("Hello Jarvis")

    assert result == [0.1, 0.2, 0.3]


def test_generate_embedding_converts_integers_to_floats(monkeypatch):
    mock_ollama_response(
        monkeypatch,
        {"embeddings": [[1, 2, 3]]},
    )

    result = embeddings.generate_embedding("Hello Jarvis")

    assert result == [1.0, 2.0, 3.0]


def test_embedding_request_uses_shared_ollama_timeout_and_keep_alive(
    monkeypatch,
):
    captured = {}
    response = BytesIO(json.dumps({"embeddings": [[0.1]]}).encode())

    def fake_urlopen(request, timeout):
        captured["payload"] = json.loads(request.data.decode())
        captured["timeout"] = timeout
        return response

    monkeypatch.setattr(embeddings, "urlopen", fake_urlopen)
    monkeypatch.setattr(embeddings, "REQUEST_TIMEOUT", 37)
    monkeypatch.setattr(embeddings, "KEEP_ALIVE", "12m")

    embeddings.generate_embedding("Hello Jarvis")

    assert captured["timeout"] == 37
    assert captured["payload"]["keep_alive"] == "12m"
    assert (
        ollama_settings.SETTINGS.request_timeout
        == embeddings.SETTINGS.request_timeout
    )


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"embeddings": []},
        {"embeddings": [[]]},
        {"embeddings": [None]},
        {"embeddings": ["invalid"]},
    ],
)
def test_generate_embedding_rejects_invalid_vectors(monkeypatch, payload):
    mock_ollama_response(monkeypatch, payload)

    with pytest.raises(RuntimeError):
        embeddings.generate_embedding("Hello Jarvis")


@pytest.mark.parametrize(
    "vector",
    [
        [0.1, float("nan")],
        [0.1, float("inf")],
        [0.1, "invalid"],
        [0.1, True],
    ],
)
def test_generate_embedding_rejects_invalid_values(monkeypatch, vector):
    mock_ollama_response(
        monkeypatch,
        {"embeddings": [vector]},
    )

    with pytest.raises(RuntimeError):
        embeddings.generate_embedding("Hello Jarvis")


@pytest.mark.parametrize("text", ["", " ", "\n\t"])
def test_generate_embedding_rejects_empty_text(text):
    with pytest.raises(ValueError, match="Text cannot be empty"):
        embeddings.generate_embedding(text)
