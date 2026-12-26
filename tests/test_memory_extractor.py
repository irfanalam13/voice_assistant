import json
from io import BytesIO

from app import memory_extractor


def test_fact_extraction_uses_shared_ollama_keep_alive(monkeypatch):
    captured = {}
    response = BytesIO(
        json.dumps({
            "message": {
                "content": json.dumps({"facts": []}),
            }
        }).encode()
    )

    def fake_urlopen(request, timeout):
        captured["payload"] = json.loads(request.data.decode())
        captured["timeout"] = timeout
        return response

    monkeypatch.setattr(memory_extractor, "urlopen", fake_urlopen)
    monkeypatch.setattr(memory_extractor, "KEEP_ALIVE", "9m")
    monkeypatch.setattr(memory_extractor, "REQUEST_TIMEOUT", 41)

    assert memory_extractor.extract_facts("I enjoy writing software.") == []
    assert captured["timeout"] == 41
    assert captured["payload"]["keep_alive"] == "9m"
