from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_frontend_metadata_uses_irru():
    layout = (ROOT / "frontend/src/app/layout.tsx").read_text()
    workspace = (
        ROOT / "frontend/src/components/assistant-workspace.tsx"
    ).read_text()

    assert "IRRU — Personal AI Assistant" in layout
    assert 'brand-name">IRRU<' in workspace
    assert "Jarvis" not in workspace


def test_active_assistant_identity_uses_irru():
    prompts = (ROOT / "app/prompts.py").read_text()
    assistant = (ROOT / "app/assistant.py").read_text()

    assert "You are IRRU" in prompts
    assert "IRRU VOICE ASSISTANT" in assistant
    assert "JARVIS VOICE ASSISTANT" not in assistant


def test_wake_phrase_documentation_does_not_claim_implementation():
    readme = (ROOT / "README.md").read_text()

    assert "`irru`" in readme
    assert "Wake-word detection is not implemented" in readme
