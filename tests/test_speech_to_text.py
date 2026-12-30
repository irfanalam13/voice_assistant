from types import SimpleNamespace

import pytest

from app.audio import speech_to_text


def test_default_settings_preserve_current_medium_cpu_profile():
    settings = speech_to_text.WhisperSettings.from_environment({})

    assert settings.model_size == "medium"
    assert settings.device == "cpu"
    assert settings.compute_type == "int8"
    assert settings.cpu_threads == 4
    assert settings.beam_size == 5
    assert settings.vad_filter is False
    assert settings.language == "en"


@pytest.mark.parametrize(
    "environment",
    [
        {"WHISPER_MODEL_SIZE": " "},
        {"WHISPER_DEVICE": "tpu"},
        {"WHISPER_COMPUTE_TYPE": "unknown"},
        {"WHISPER_CPU_THREADS": "0"},
        {"WHISPER_BEAM_SIZE": "not-a-number"},
        {"WHISPER_VAD_FILTER": "sometimes"},
        {"WHISPER_LANGUAGE": ""},
    ],
)
def test_invalid_whisper_settings_are_rejected(environment):
    with pytest.raises(ValueError):
        speech_to_text.WhisperSettings.from_environment(environment)


def test_model_is_loaded_once_and_reused(monkeypatch):
    calls = []

    class FakeWhisperModel:
        def __init__(self, *args, **kwargs):
            calls.append((args, kwargs))

    monkeypatch.setattr(speech_to_text, "_model", None)
    monkeypatch.setattr(speech_to_text, "WhisperModel", FakeWhisperModel)

    first = speech_to_text.get_model()
    second = speech_to_text.get_model()

    assert first is second
    assert len(calls) == 1
    assert calls[0][1] == {
        "device": "cpu",
        "compute_type": "int8",
        "cpu_threads": 4,
    }


def test_transcription_uses_configured_quality_settings(tmp_path, monkeypatch):
    captured = {}
    audio_path = tmp_path / "input.wav"
    audio_path.touch()

    class FakeModel:
        def transcribe(self, path, **kwargs):
            captured["path"] = path
            captured.update(kwargs)
            return [SimpleNamespace(text=" Hello Jarvis ")], SimpleNamespace(
                language="en"
            )

    monkeypatch.setattr(speech_to_text, "_model", FakeModel())
    monkeypatch.setattr(speech_to_text, "BEAM_SIZE", 1)
    monkeypatch.setattr(speech_to_text, "VAD_FILTER", True)

    assert speech_to_text.transcribe_audio(audio_path) == "Hello Jarvis"
    assert captured["beam_size"] == 1
    assert captured["vad_filter"] is True
    assert captured["condition_on_previous_text"] is False
    assert captured["initial_prompt"] == (
        speech_to_text.DOMAIN_INITIAL_PROMPT
    )
    assert captured["hotwords"] == speech_to_text.DOMAIN_HOTWORDS
    assert captured["language"] == "en"


def test_model_service_unavailability_is_reported(tmp_path, monkeypatch):
    audio_path = tmp_path / "input.wav"
    audio_path.touch()

    monkeypatch.setattr(speech_to_text, "_model", None)
    monkeypatch.setattr(
        speech_to_text,
        "WhisperModel",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            RuntimeError("Whisper is unavailable")
        ),
    )

    with pytest.raises(RuntimeError, match="Whisper is unavailable"):
        speech_to_text.transcribe_audio(audio_path)
