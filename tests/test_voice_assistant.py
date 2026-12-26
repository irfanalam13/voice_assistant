from app import assistant
from app.memory import DEFAULT_CONVERSATION_ID
from types import SimpleNamespace

import pytest


def _stub_voice_pipeline(
    monkeypatch,
    transcriptions=None,
    recording_errors=None,
    speech_errors=None,
):
    saved = []
    routed = []
    transcriptions = list(transcriptions or [])
    recording_errors = list(recording_errors or [])
    speech_errors = list(speech_errors or [])

    monkeypatch.setattr(assistant, "initialize_memory", lambda: None)
    monkeypatch.setattr(
        assistant,
        "AUDIO_SETTINGS",
        SimpleNamespace(vad_enabled=False),
    )

    def record_audio(*args, **kwargs):
        if recording_errors:
            error = recording_errors.pop(0)
            if error is not None:
                raise error
        return "audio.wav"

    def transcribe_audio(_):
        result = transcriptions.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    def save_message(role, content):
        saved.append((role, content))
        return len(saved)

    def speak(_):
        if speech_errors:
            error = speech_errors.pop(0)
            if error is not None:
                raise error

    def route_request(
        question,
        *,
        history,
        current_message_id,
        conversation_id,
    ):
        routed.append(conversation_id)
        return {
            "status": "NOT_PERSONAL",
            "response": f"Reply to {question}",
        }

    monkeypatch.setattr(assistant, "record_audio", record_audio)
    monkeypatch.setattr(assistant, "transcribe_audio", transcribe_audio)
    monkeypatch.setattr(assistant, "get_recent_messages", lambda limit: [])
    monkeypatch.setattr(assistant, "save_message", save_message)
    monkeypatch.setattr(assistant, "extract_facts", lambda _: [])
    monkeypatch.setattr(assistant, "get_total_messages", lambda: len(saved))
    monkeypatch.setattr(assistant, "speak", speak)
    monkeypatch.setattr(assistant, "route_request", route_request)
    return saved, routed


def test_voice_assistant_keeps_default_conversation_call_pattern(monkeypatch):
    saved = []
    routed = {}

    monkeypatch.setattr(assistant, "initialize_memory", lambda: None)
    monkeypatch.setattr(
        assistant,
        "AUDIO_SETTINGS",
        SimpleNamespace(vad_enabled=False),
    )
    monkeypatch.setattr(assistant, "record_audio", lambda *args, **kwargs: "audio.wav")
    monkeypatch.setattr(assistant, "transcribe_audio", lambda _: "Hello Jarvis")
    monkeypatch.setattr(assistant, "get_recent_messages", lambda limit: [])

    def save_message(role, content):
        saved.append((role, content))
        return len(saved)

    monkeypatch.setattr(assistant, "save_message", save_message)
    monkeypatch.setattr(assistant, "extract_facts", lambda _: [])
    monkeypatch.setattr(assistant, "get_total_messages", lambda: len(saved))
    monkeypatch.setattr(assistant, "speak", lambda _: None)

    def route_request(
        question,
        *,
        history,
        current_message_id,
        conversation_id,
    ):
        routed["conversation_id"] = conversation_id
        return {
            "status": "NOT_PERSONAL",
            "response": "Hello!",
        }

    monkeypatch.setattr(assistant, "route_request", route_request)

    assert assistant.run_voice_assistant() == "Hello!"
    assert saved == [
        ("user", "Hello Jarvis"),
        ("assistant", "Hello!"),
    ]
    assert routed["conversation_id"] == DEFAULT_CONVERSATION_ID


def test_vad_enabled_uses_smart_capture(monkeypatch):
    calls = []
    monkeypatch.setattr(
        assistant,
        "AUDIO_SETTINGS",
        SimpleNamespace(vad_enabled=True),
    )
    monkeypatch.setattr(
        assistant,
        "record_until_silence",
        lambda path: calls.append(("smart", path)) or "smart.wav",
    )
    monkeypatch.setattr(
        assistant,
        "record_audio",
        lambda *args, **kwargs: calls.append(("fixed", args, kwargs)),
    )
    monkeypatch.setattr(
        assistant,
        "_process_recorded_audio",
        lambda path: "processed",
    )
    monkeypatch.setattr(assistant, "_speak_response", lambda response: None)

    assert assistant._process_voice_turn(duration=5) == "processed"
    assert calls == [("smart", "/tmp/jarvis-live-input.wav")]


def test_vad_disabled_uses_fixed_duration_capture(monkeypatch):
    calls = []
    monkeypatch.setattr(
        assistant,
        "AUDIO_SETTINGS",
        SimpleNamespace(vad_enabled=False),
    )
    monkeypatch.setattr(
        assistant,
        "record_audio",
        lambda path, duration: calls.append((path, duration)) or "fixed.wav",
    )
    monkeypatch.setattr(
        assistant,
        "_process_recorded_audio",
        lambda path: "processed",
    )

    assert assistant._process_voice_turn(duration=7) == "processed"
    assert calls == [("/tmp/jarvis-live-input.wav", 7)]


def test_no_speech_error_returns_prompt_without_processing(monkeypatch):
    monkeypatch.setattr(
        assistant,
        "AUDIO_SETTINGS",
        SimpleNamespace(vad_enabled=True),
    )
    monkeypatch.setattr(
        assistant,
        "record_until_silence",
        lambda path: (_ for _ in ()).throw(
            assistant.NoSpeechError("wait timeout")
        ),
    )
    monkeypatch.setattr(
        assistant,
        "_process_recorded_audio",
        lambda path: pytest.fail("No-speech audio must not be processed."),
    )
    spoken = []
    monkeypatch.setattr(
        assistant,
        "_speak_response",
        lambda response: spoken.append(response),
    )

    assert assistant._process_voice_turn(duration=5) == assistant.NO_SPEECH_RESPONSE
    assert spoken == [assistant.NO_SPEECH_RESPONSE]


def test_no_speech_capture_does_not_persist_messages(monkeypatch):
    monkeypatch.setattr(
        assistant,
        "AUDIO_SETTINGS",
        SimpleNamespace(vad_enabled=True),
    )
    monkeypatch.setattr(
        assistant,
        "record_until_silence",
        lambda path: (_ for _ in ()).throw(
            assistant.NoSpeechError("no speech")
        ),
    )
    monkeypatch.setattr(
        assistant,
        "save_message",
        lambda *args, **kwargs: pytest.fail(
            "No-speech capture must not persist messages."
        ),
    )
    monkeypatch.setattr(assistant, "_speak_response", lambda response: None)

    assert assistant._process_voice_turn(duration=5) == assistant.NO_SPEECH_RESPONSE


def test_empty_transcription_does_not_save_empty_messages(monkeypatch):
    saved, routed = _stub_voice_pipeline(monkeypatch, transcriptions=["  "])

    assert assistant.run_voice_assistant() == assistant.NO_SPEECH_RESPONSE
    assert saved == []
    assert routed == []


def test_no_speech_value_error_is_handled_without_saving(monkeypatch):
    saved, routed = _stub_voice_pipeline(
        monkeypatch,
        transcriptions=[ValueError("No speech detected in the audio.")],
    )

    assert assistant.run_voice_assistant() == assistant.NO_SPEECH_RESPONSE
    assert saved == []
    assert routed == []


def test_loop_processes_multiple_turns_in_the_default_conversation(monkeypatch):
    saved, routed = _stub_voice_pipeline(
        monkeypatch,
        transcriptions=["First question", "Second question"],
    )
    commands = iter(["", "", "q"])
    monkeypatch.setattr("builtins.input", lambda _: next(commands))

    assistant.run_voice_assistant_loop()

    assert saved == [
        ("user", "First question"),
        ("assistant", "Reply to First question"),
        ("user", "Second question"),
        ("assistant", "Reply to Second question"),
    ]
    assert routed == [DEFAULT_CONVERSATION_ID, DEFAULT_CONVERSATION_ID]


def test_loop_continues_after_empty_transcription(monkeypatch):
    saved, routed = _stub_voice_pipeline(
        monkeypatch,
        transcriptions=["", "After silence"],
    )
    commands = iter(["", "", "q"])
    monkeypatch.setattr("builtins.input", lambda _: next(commands))

    assistant.run_voice_assistant_loop()

    assert saved == [
        ("user", "After silence"),
        ("assistant", "Reply to After silence"),
    ]
    assert routed == [DEFAULT_CONVERSATION_ID]


def test_loop_exits_gracefully_on_quit(monkeypatch):
    saved, routed = _stub_voice_pipeline(monkeypatch)
    monkeypatch.setattr("builtins.input", lambda _: "quit")

    assert assistant.run_voice_assistant_loop() is None
    assert saved == []
    assert routed == []


def test_loop_continues_after_a_recoverable_microphone_error(monkeypatch):
    saved, routed = _stub_voice_pipeline(
        monkeypatch,
        transcriptions=["Still here"],
        recording_errors=[RuntimeError("microphone unavailable"), None],
    )
    commands = iter(["", "", "q"])
    monkeypatch.setattr("builtins.input", lambda _: next(commands))

    assistant.run_voice_assistant_loop()

    assert saved == [
        ("user", "Still here"),
        ("assistant", "Reply to Still here"),
    ]
    assert routed == [DEFAULT_CONVERSATION_ID]


def test_loop_continues_after_transcription_and_tts_errors(monkeypatch):
    saved, routed = _stub_voice_pipeline(
        monkeypatch,
        transcriptions=[
            RuntimeError("transcription unavailable"),
            "First later question",
            "Second later question",
        ],
        speech_errors=[RuntimeError("speaker unavailable"), None],
    )
    commands = iter(["", "", "", "q"])
    monkeypatch.setattr("builtins.input", lambda _: next(commands))

    assistant.run_voice_assistant_loop()

    assert saved == [
        ("user", "First later question"),
        ("assistant", "Reply to First later question"),
        ("user", "Second later question"),
        ("assistant", "Reply to Second later question"),
    ]
    assert routed == [DEFAULT_CONVERSATION_ID, DEFAULT_CONVERSATION_ID]
