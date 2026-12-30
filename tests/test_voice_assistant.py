from app import assistant
from app.memory import DEFAULT_CONVERSATION_ID
from app.response_router import route_request
from app.tools import registry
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

    def save_message(role, content, conversation_id=DEFAULT_CONVERSATION_ID):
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
    monkeypatch.setattr(
        assistant,
        "get_recent_messages",
        lambda limit, conversation_id=DEFAULT_CONVERSATION_ID: [],
    )
    monkeypatch.setattr(assistant, "save_message", save_message)
    monkeypatch.setattr(assistant, "extract_facts", lambda _: [])
    monkeypatch.setattr(
        assistant,
        "get_total_messages",
        lambda conversation_id=DEFAULT_CONVERSATION_ID: len(saved),
    )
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
    monkeypatch.setattr(
        assistant,
        "get_recent_messages",
        lambda limit, conversation_id=DEFAULT_CONVERSATION_ID: [],
    )

    def save_message(role, content, conversation_id=DEFAULT_CONVERSATION_ID):
        saved.append((role, content))
        return len(saved)

    monkeypatch.setattr(assistant, "save_message", save_message)
    monkeypatch.setattr(assistant, "extract_facts", lambda _: [])
    monkeypatch.setattr(
        assistant,
        "get_total_messages",
        lambda conversation_id=DEFAULT_CONVERSATION_ID: len(saved),
    )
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
        lambda path, conversation_id=DEFAULT_CONVERSATION_ID: "processed",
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
        lambda path, conversation_id=DEFAULT_CONVERSATION_ID: "processed",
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


def test_terminal_list_and_create_commands(monkeypatch):
    conversations = [
        {
            "id": DEFAULT_CONVERSATION_ID,
            "title": "Imported History",
            "updated_at": "2026-01-01",
        }
    ]
    monkeypatch.setattr(
        assistant,
        "list_conversations",
        lambda limit=50: conversations,
    )

    handled, active = assistant._process_terminal_command(
        ":list",
        DEFAULT_CONVERSATION_ID,
    )
    assert handled is True
    assert active == DEFAULT_CONVERSATION_ID

    monkeypatch.setattr(
        assistant,
        "create_conversation",
        lambda title=None: {
            "id": 7,
            "title": title or "New Conversation",
        },
    )
    handled, active = assistant._process_terminal_command(
        ":new Project Chat",
        DEFAULT_CONVERSATION_ID,
    )
    assert handled is True
    assert active == 7


def test_terminal_use_rename_and_invalid_commands(monkeypatch):
    monkeypatch.setattr(
        assistant,
        "get_conversation",
        lambda conversation_id: (
            {"id": conversation_id, "title": "Project"}
            if conversation_id == 4
            else None
        ),
    )
    monkeypatch.setattr(
        assistant,
        "rename_conversation",
        lambda conversation_id, title: {
            "id": conversation_id,
            "title": title,
        },
    )

    handled, active = assistant._process_terminal_command(":use 4", 1)
    assert handled is True
    assert active == 4

    handled, active = assistant._process_terminal_command(
        ":rename 4 Renamed Project",
        4,
    )
    assert handled is True
    assert active == 4

    handled, active = assistant._process_terminal_command(":use nope", 4)
    assert handled is True
    assert active == 4


def test_terminal_delete_confirmation_declined(monkeypatch):
    monkeypatch.setattr(
        assistant,
        "get_conversation",
        lambda conversation_id: {
            "id": conversation_id,
            "title": "Project",
        },
    )
    monkeypatch.setattr(
        assistant,
        "delete_conversation",
        lambda conversation_id: pytest.fail(
            "Declined deletion must not call delete."
        ),
    )
    monkeypatch.setattr("builtins.input", lambda prompt: "n")

    handled, active = assistant._process_terminal_command(":delete 4", 4)

    assert handled is True
    assert active == 4


def test_terminal_delete_confirmed_switches_to_default(monkeypatch):
    monkeypatch.setattr(
        assistant,
        "get_conversation",
        lambda conversation_id: {
            "id": conversation_id,
            "title": "Project",
        },
    )
    monkeypatch.setattr(
        assistant,
        "delete_conversation",
        lambda conversation_id: True,
    )
    monkeypatch.setattr("builtins.input", lambda prompt: "yes")

    handled, active = assistant._process_terminal_command(":delete 4", 4)

    assert handled is True
    assert active == DEFAULT_CONVERSATION_ID


def test_terminal_default_deletion_is_protected(monkeypatch):
    deleted = []
    monkeypatch.setattr(
        assistant,
        "delete_conversation",
        lambda conversation_id: deleted.append(conversation_id),
    )

    handled, active = assistant._process_terminal_command(
        ":delete 1",
        DEFAULT_CONVERSATION_ID,
    )

    assert handled is True
    assert active == DEFAULT_CONVERSATION_ID
    assert deleted == []


def test_wake_enabled_loop_returns_to_listener(monkeypatch):
    detections = iter([True, True, False])

    class FakeDetector:
        def __init__(self, settings):
            pass

        def load(self):
            pass

        def listen(self):
            return next(detections)

    monkeypatch.setattr(
        assistant,
        "WAKE_WORD_SETTINGS",
        SimpleNamespace(enabled=True),
    )
    monkeypatch.setattr(assistant, "WakeWordDetector", FakeDetector)
    monkeypatch.setattr(assistant, "_initialize_voice_memory", lambda: None)
    monkeypatch.setattr(
        assistant,
        "get_conversation",
        lambda conversation_id: {
            "id": conversation_id,
            "title": "Default",
        },
    )
    processed = []
    monkeypatch.setattr(
        assistant,
        "_process_voice_turn",
        lambda duration, conversation_id: processed.append(conversation_id),
    )

    assistant.run_voice_assistant_loop()

    assert processed == [DEFAULT_CONVERSATION_ID, DEFAULT_CONVERSATION_ID]


def test_recorded_audio_pipeline_uses_active_conversation(monkeypatch):
    history_calls = []
    save_calls = []
    route_calls = []
    monkeypatch.setattr(
        assistant,
        "transcribe_audio",
        lambda path: "Hello in session",
    )
    monkeypatch.setattr(
        assistant,
        "get_recent_messages",
        lambda limit, conversation_id: (
            history_calls.append((limit, conversation_id)) or []
        ),
    )
    monkeypatch.setattr(
        assistant,
        "save_message",
        lambda role, content, conversation_id: (
            save_calls.append((role, content, conversation_id))
            or (100 if role == "user" else 101)
        ),
    )
    monkeypatch.setattr(assistant, "extract_facts", lambda text: [])
    monkeypatch.setattr(
        assistant,
        "route_request",
        lambda question, *, history, current_message_id, conversation_id: (
            route_calls.append((question, conversation_id))
            or {"status": "NOT_PERSONAL", "response": "Session reply"}
        ),
    )
    monkeypatch.setattr(
        assistant,
        "get_total_messages",
        lambda conversation_id: 2,
    )
    monkeypatch.setattr(assistant, "_speak_response", lambda response: None)

    assert (
        assistant._process_recorded_audio("audio.wav", conversation_id=7)
        == "Session reply"
    )
    assert history_calls == [(10, 7)]
    assert save_calls == [
        ("user", "Hello in session", 7),
        ("assistant", "Session reply", 7),
    ]
    assert route_calls == [("Hello in session", 7)]


def _stub_recorded_voice_routing(monkeypatch, recognized_text):
    monkeypatch.setattr(
        assistant,
        "transcribe_audio",
        lambda path: recognized_text,
    )
    monkeypatch.setattr(
        assistant,
        "get_recent_messages",
        lambda limit, conversation_id: [],
    )
    monkeypatch.setattr(
        assistant,
        "save_message",
        lambda role, content, conversation_id: (
            100 if role == "user" else 101
        ),
    )
    monkeypatch.setattr(assistant, "extract_facts", lambda text: [])
    monkeypatch.setattr(
        assistant,
        "get_total_messages",
        lambda conversation_id: 2,
    )
    spoken = []
    monkeypatch.setattr(
        assistant,
        "_speak_response",
        lambda response: spoken.append(response),
    )
    monkeypatch.setattr(assistant, "route_request", route_request)
    return spoken


@pytest.mark.parametrize(
    ("recognized_text", "tool_name", "expected_arguments"),
    [
        (
            "Type IRRU voice test 123.",
            "type_text",
            {"text": "IRRU voice test 123", "confirmed": False},
        ),
        (
            "Press Enter.",
            "press_key",
            {"key": "enter"},
        ),
    ],
)
def test_recognized_voice_desktop_command_reaches_tool_once(
    monkeypatch,
    recognized_text,
    tool_name,
    expected_arguments,
):
    from app import response_router

    monkeypatch.setattr(
        response_router,
        "retrieve_fact",
        lambda question: {"status": "UNKNOWN", "fact": None},
    )
    calls = []

    def fake_tool(**arguments):
        calls.append(arguments)
        return {
            "success": True,
            "input_sent": True,
            "message": "Desktop input sent.",
        }

    monkeypatch.setitem(registry.TOOLS[tool_name], "function", fake_tool)
    spoken = _stub_recorded_voice_routing(monkeypatch, recognized_text)

    response = assistant._process_recorded_audio("audio.wav")

    assert calls == [expected_arguments]
    assert response == "Desktop input sent."
    assert spoken == ["Desktop input sent."]


@pytest.mark.parametrize(
    "recognized_text",
    [
        "Could you please type ERO VICE test 1 to 3?",
        "TAP IRROW WISE TEST 1-2-3 Thanks for watching!",
    ],
)
def test_ambiguous_voice_irru_substitution_requests_clarification(
    monkeypatch,
    recognized_text,
):
    from app import response_router

    monkeypatch.setattr(
        response_router,
        "retrieve_fact",
        lambda question: {"status": "UNKNOWN", "fact": None},
    )
    calls = []
    monkeypatch.setitem(
        registry.TOOLS["type_text"],
        "function",
        lambda **arguments: calls.append(arguments),
    )
    spoken = _stub_recorded_voice_routing(monkeypatch, recognized_text)
    response = assistant._process_recorded_audio("audio.wav")
    assert calls == []
    assert "couldn't confidently recognize" in response
    assert spoken == [response]


def test_ambiguous_type_tap_voice_requests_clarification(monkeypatch):
    from app import response_router

    monkeypatch.setattr(
        response_router,
        "retrieve_fact",
        lambda question: pytest.fail("Ambiguous command must not reach memory"),
    )
    calls = []
    monkeypatch.setitem(
        registry.TOOLS["type_text"],
        "function",
        lambda **arguments: calls.append(arguments),
    )
    monkeypatch.setitem(
        registry.TOOLS["click_pointer"],
        "function",
        lambda **arguments: calls.append(arguments),
    )
    spoken = _stub_recorded_voice_routing(
        monkeypatch,
        "please tap hello one two three",
    )
    response = assistant._process_recorded_audio("audio.wav")
    assert calls == []
    assert response == (
        'Did you mean type "hello one two three" or '
        "tap a screen element?"
    )
    assert spoken == [response]


def test_exact_whisper_hallucinated_position_voice_routes_coordinate_click(
    monkeypatch,
):
    from app import response_router

    monkeypatch.setattr(
        response_router,
        "retrieve_fact",
        lambda question: pytest.fail("Explicit command must not reach memory"),
    )
    calls = []
    monkeypatch.setitem(
        registry.TOOLS["click_pointer"],
        "function",
        lambda **arguments: calls.append(arguments) or {
            "success": True,
            "input_sent": True,
            "message": "Desktop input sent.",
        },
    )
    spoken = _stub_recorded_voice_routing(
        monkeypatch,
        "click on the center of the screen. "
        "IRRU desktop control mouse keyboard type text press Enter "
        "click scroll drag",
    )
    response = assistant._process_recorded_audio("audio.wav")
    assert calls == [{"position": "center", "confirmed": False}]
    assert response == "Desktop input sent."
    assert spoken == ["Desktop input sent."]


@pytest.mark.parametrize(
    "recognized_text",
    [
        "click center confirmed",
        "confirm center click",
        "yes, confirm the center click",
    ],
)
def test_voice_position_confirmation_routes_confirmed_click_once(
    monkeypatch,
    recognized_text,
):
    from app import response_router

    monkeypatch.setattr(
        response_router,
        "retrieve_fact",
        lambda question: pytest.fail("Explicit command must not reach memory"),
    )
    calls = []
    monkeypatch.setitem(
        registry.TOOLS["click_pointer"],
        "function",
        lambda **arguments: calls.append(arguments) or {
            "success": True,
            "input_sent": True,
            "message": "Desktop input sent.",
        },
    )
    spoken = _stub_recorded_voice_routing(monkeypatch, recognized_text)
    response = assistant._process_recorded_audio("audio.wav")
    assert calls == [{"position": "center", "confirmed": True}]
    assert response == "Desktop input sent."
    assert spoken == ["Desktop input sent."]


def test_recognized_voice_tool_error_is_reported(monkeypatch, capsys):
    from app import response_router

    monkeypatch.setattr(
        response_router,
        "retrieve_fact",
        lambda question: {"status": "UNKNOWN", "fact": None},
    )
    calls = []

    def failing_tool(**arguments):
        calls.append(arguments)
        raise RuntimeError("ydotool daemon unavailable")

    monkeypatch.setitem(registry.TOOLS["press_key"], "function", failing_tool)
    spoken = _stub_recorded_voice_routing(monkeypatch, "Press Enter.")

    response = assistant._process_recorded_audio("audio.wav")

    assert calls == [{"key": "enter"}]
    assert response == (
        "I couldn't complete that request: ydotool daemon unavailable"
    )
    assert spoken == [response]
    assert "Tool execution failed: press_key" in capsys.readouterr().out


def test_ordinary_recognized_speech_uses_conversation_pipeline(monkeypatch):
    from app import response_router

    monkeypatch.setattr(
        response_router,
        "retrieve_fact",
        lambda question: {"status": "NOT_PERSONAL", "fact": None},
    )
    monkeypatch.setattr(
        response_router,
        "generate_response",
        lambda *args, **kwargs: "Conversational reply",
    )
    spoken = _stub_recorded_voice_routing(
        monkeypatch,
        "Tell me about FastAPI.",
    )

    response = assistant._process_recorded_audio("audio.wav")

    assert response == "Conversational reply"
    assert spoken == ["Conversational reply"]


def test_voice_clarification_status_is_not_unexpected(monkeypatch, capsys):
    from app import response_router

    monkeypatch.setattr(
        response_router,
        "retrieve_fact",
        lambda question: {"status": "NOT_PERSONAL", "fact": None},
    )
    spoken = _stub_recorded_voice_routing(
        monkeypatch,
        "Calculate 125 multiplied by",
    )

    response = assistant._process_recorded_audio("audio.wav")

    assert response == (
        "Your calculation is incomplete. "
        "What number should I multiply 125 by?"
    )
    assert spoken == [response]
    assert "Clarification needed." in capsys.readouterr().out


def test_voice_logs_never_include_sensitive_typed_text(monkeypatch, capsys):
    from app import response_router

    monkeypatch.setattr(
        response_router,
        "retrieve_fact",
        lambda question: {"status": "UNKNOWN", "fact": None},
    )
    monkeypatch.setitem(
        registry.TOOLS["type_text"],
        "function",
        lambda text, confirmed=False: {
            "success": True,
            "input_sent": True,
            "message": "Typing input sent.",
        },
    )
    _stub_recorded_voice_routing(
        monkeypatch,
        "Type super-secret-password.",
    )

    assistant._process_recorded_audio("audio.wav")
    output = capsys.readouterr().out
    assert "VOICE_TRANSCRIBED" in output
    assert "TOOL_INTENT_DETECTED" in output
    assert "TOOL_EXECUTION_STARTED" in output
    assert "TOOL_EXECUTION_COMPLETED" in output
    assert "super-secret-password" not in output


def test_speak_response_logs_voice_response_spoken(monkeypatch, capsys):
    monkeypatch.setattr(assistant, "speak", lambda response: None)
    assistant._speak_response("Done.")
    assert "VOICE_RESPONSE_SPOKEN" in capsys.readouterr().out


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
