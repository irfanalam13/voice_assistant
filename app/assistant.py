
from pathlib import Path
import re
from time import perf_counter

from app.audio.recorder import (
    AUDIO_SETTINGS,
    NoSpeechError,
    record_audio,
    record_until_silence,
)
from app.audio.wake_word import (
    WakeWordDetector,
    WakeWordError,
    WakeWordSettings,
)
from app.audio.speech_to_text import transcribe_audio
from app.audio.text_to_speech import speak

from app.memory import (
    DEFAULT_CONVERSATION_ID,
    create_conversation,
    delete_conversation,
    get_conversation,
    initialize_memory,
    get_recent_messages,
    list_conversations,
    rename_conversation,
    save_message,
    save_fact,
    get_total_messages,
)

from app.memory_extractor import extract_facts
from app.performance import measure_stage, performance_session
from app.response_router import route_request


NO_SPEECH_RESPONSE = "I couldn't hear you clearly. Please try again."
WAKE_WORD_SETTINGS = WakeWordSettings.from_environment()


def _parse_positive_id(value: str) -> int:
    try:
        conversation_id = int(value)
    except (TypeError, ValueError) as error:
        raise ValueError("Conversation ID must be a positive integer.") from error
    if conversation_id <= 0:
        raise ValueError("Conversation ID must be a positive integer.")
    return conversation_id


def _print_help() -> None:
    print(
        "\nVoice conversation commands:\n"
        "  :help\n"
        "  :list\n"
        "  :new [title]\n"
        "  :use <id>\n"
        "  :rename <id> <title>\n"
        "  :delete <id>"
    )


def _process_terminal_command(
    command: str,
    active_conversation_id: int,
) -> tuple[bool, int]:
    """Process a local terminal command and return (handled, active ID)."""
    stripped = command.strip()
    if not stripped.startswith(":"):
        return False, active_conversation_id

    try:
        if stripped == ":help":
            _print_help()
            return True, active_conversation_id

        if stripped == ":list":
            conversations = list_conversations(limit=50)
            if not conversations:
                print("No conversations.")
                return True, active_conversation_id
            for conversation in conversations:
                active_marker = (
                    "*" if conversation["id"] == active_conversation_id else " "
                )
                print(
                    f"{active_marker} [{conversation['id']}] "
                    f"{conversation['title']} "
                    f"(updated {conversation['updated_at']})"
                )
            return True, active_conversation_id

        if stripped == ":new" or stripped.startswith(":new "):
            title = stripped[len(":new"):].strip() or None
            conversation = create_conversation(title)
            print(
                f"Created and switched to conversation "
                f"[{conversation['id']}] {conversation['title']}"
            )
            return True, conversation["id"]

        if stripped.startswith(":use"):
            parts = stripped.split(maxsplit=1)
            if len(parts) != 2:
                print("Usage: :use <id>")
                return True, active_conversation_id
            conversation_id = _parse_positive_id(parts[1].strip())
            conversation = get_conversation(conversation_id)
            if conversation is None:
                print(f"Conversation {conversation_id} does not exist.")
                return True, active_conversation_id
            print(
                f"Switched to conversation [{conversation_id}] "
                f"{conversation['title']}"
            )
            return True, conversation_id

        if stripped.startswith(":rename"):
            parts = stripped.split(maxsplit=2)
            if len(parts) < 3:
                print("Usage: :rename <id> <title>")
                return True, active_conversation_id
            conversation_id = _parse_positive_id(parts[1])
            title = parts[2].strip()
            conversation = rename_conversation(conversation_id, title)
            if conversation is None:
                print(f"Conversation {conversation_id} does not exist.")
            else:
                print(f"Renamed conversation [{conversation_id}] to {title}")
            return True, active_conversation_id

        if stripped.startswith(":delete"):
            parts = stripped.split(maxsplit=1)
            if len(parts) != 2:
                print("Usage: :delete <id>")
                return True, active_conversation_id
            conversation_id = _parse_positive_id(parts[1].strip())
            if conversation_id == DEFAULT_CONVERSATION_ID:
                print("The default conversation cannot be deleted.")
                return True, active_conversation_id
            conversation = get_conversation(conversation_id)
            if conversation is None:
                print(f"Conversation {conversation_id} does not exist.")
                return True, active_conversation_id
            confirmation = input(
                f'Delete "[{conversation_id}] {conversation["title"]}" '
                "and its messages? [y/N]: "
            )
            if confirmation.strip().lower() not in {"y", "yes"}:
                print("Deletion cancelled.")
                return True, active_conversation_id
            if not delete_conversation(conversation_id):
                print(f"Conversation {conversation_id} does not exist.")
                return True, active_conversation_id
            print(f"Deleted conversation [{conversation_id}]")
            if active_conversation_id == conversation_id:
                print(
                    "Active conversation deleted; switched to "
                    f"conversation [{DEFAULT_CONVERSATION_ID}]"
                )
                return True, DEFAULT_CONVERSATION_ID
            return True, active_conversation_id

        print(f"Unknown command: {stripped}. Type :help for available commands.")
        return True, active_conversation_id
    except Exception as error:
        print(f"Command failed: {error}")
        return True, active_conversation_id


def _speak_response(response: str) -> None:
    """Speak a response without allowing an audio-output failure to end a turn."""
    try:
        started = perf_counter()
        with measure_stage("tts_total_inclusive"):
            speak(response)
        print(
            "VOICE_RESPONSE_SPOKEN "
            f"elapsed_ms={(perf_counter() - started) * 1000:.1f}"
        )
    except Exception as error:
        print(f"Warning: Text-to-speech failed: {error}")


def _process_voice_turn(
    duration: int = 5,
    conversation_id: int = DEFAULT_CONVERSATION_ID,
) -> str:
    """Process one voice turn and report its content-free stage timings."""
    with performance_session() as metrics:
        try:
            with measure_stage("interaction_total"):
                with measure_stage("recording_inclusive"):
                    if AUDIO_SETTINGS.vad_enabled:
                        try:
                            audio_path = record_until_silence(
                                "/tmp/jarvis-live-input.wav"
                            )
                        except NoSpeechError as error:
                            print(f"Warning: {error}")
                            print("\nIRRU:")
                            print(NO_SPEECH_RESPONSE)
                            _speak_response(NO_SPEECH_RESPONSE)
                            return NO_SPEECH_RESPONSE
                    else:
                        audio_path = record_audio(
                            "/tmp/jarvis-live-input.wav",
                            duration=duration,
                        )

                with measure_stage("processing_after_recording_inclusive"):
                    response = _process_recorded_audio(
                        audio_path,
                        conversation_id=conversation_id,
                    )
        finally:
            metrics.report()

    return response


def _process_recorded_audio(
    audio_path: str | Path,
    conversation_id: int = DEFAULT_CONVERSATION_ID,
) -> str:
    """Run transcription and the assistant pipeline on a completed recording."""
    print("\n[1/7] Recognizing your speech...")
    try:
        recognized_text = transcribe_audio(audio_path)
    except ValueError as error:
        print(f"Warning: No speech was transcribed: {error}")
        recognized_text = ""

    print(
        "VOICE_TRANSCRIBED "
        f"characters={len(recognized_text.strip())}"
    )

    print("\nYOU:")
    if re.match(r"^type\s+", recognized_text.strip(), re.I):
        print("[desktop typing command redacted]")
    else:
        print(recognized_text)

    if not recognized_text or not recognized_text.strip():
        print("\nIRRU:")
        print(NO_SPEECH_RESPONSE)
        _speak_response(NO_SPEECH_RESPONSE)
        return NO_SPEECH_RESPONSE

    print("\n[2/7] Retrieving conversation history...")

    with measure_stage("conversation_history_retrieval"):
        history = get_recent_messages(
            limit=10,
            conversation_id=conversation_id,
        )

    print(f"Loaded {len(history)} previous messages.")

    print("\n[3/7] Saving your message...")

    with measure_stage("user_message_save_inclusive"):
        message_id = save_message(
            "user",
            recognized_text,
            conversation_id=conversation_id,
        )

    print(f"User message saved: #{message_id}")

    print("\n[4/7] Extracting personal facts...")

    try:
        with measure_stage("fact_extraction"):
            extracted_facts = extract_facts(recognized_text)

        if extracted_facts:
            for fact in extracted_facts:
                with measure_stage("fact_persistence"):
                    save_fact(
                        category=fact["category"],
                        fact_key=fact["fact_key"],
                        fact_value=fact["fact_value"],
                        source_message_id=message_id,
                    )

            print(f"Saved {len(extracted_facts)} personal fact(s).")
        else:
            print("No new personal facts detected.")

    except Exception as error:
        print(f"Warning: Fact extraction failed: {error}")

    print("\n[5/7] Routing your request...")

    with measure_stage("response_routing_inclusive"):
        routing_result = route_request(
            recognized_text,
            history=history,
            current_message_id=message_id,
            conversation_id=conversation_id,
        )

    status = routing_result["status"]
    response = routing_result["response"]

    if status == "FOUND":
        print("Verified personal memory found.")

    elif status == "UNKNOWN":
        print("Personal information not found in verified memory.")

    elif status == "TOOL_EXECUTED":
        print(f"Tool executed: {routing_result['tool_name']}")

    elif status == "TOOL_ERROR":
        print(f"Tool execution failed: {routing_result['tool_name']}")

    elif status == "NEEDS_CLARIFICATION":
        print("Clarification needed.")

    elif status == "NOT_PERSONAL":
        print("General question detected. Using Ollama...")

    else:
        print(f"Unexpected routing status: {status}")

    print("\nIRRU:")
    print(response)

    with measure_stage("assistant_message_save_inclusive"):
        save_message(
            "assistant",
            response,
            conversation_id=conversation_id,
        )

    with measure_stage("message_count"):
        total_messages = get_total_messages(
            conversation_id=conversation_id
        )
    print(f"\nTotal messages stored: {total_messages}")

    print("\n[6/7] IRRU is speaking...")

    _speak_response(response)

    print("\n[7/7] Interaction completed.")

    return response


def _initialize_voice_memory() -> None:
    """Time database initialization separately from individual voice turns."""
    with performance_session() as metrics:
        try:
            with measure_stage("voice_startup_inclusive"):
                initialize_memory()
        finally:
            metrics.report("voice startup")


def run_voice_assistant(
    duration: int = 5,
    conversation_id: int = DEFAULT_CONVERSATION_ID,
) -> str:
    """Run one voice interaction, preserving the existing single-turn API."""
    print("\n========== IRRU VOICE ASSISTANT ==========")
    _initialize_voice_memory()
    return _process_voice_turn(duration, conversation_id=conversation_id)


def run_voice_assistant_loop(
    duration: int = 5,
    conversation_id: int = DEFAULT_CONVERSATION_ID,
) -> None:
    """Run voice turns until the user enters ``q`` or ``quit``."""
    print("\n========== IRRU VOICE ASSISTANT ==========")
    _initialize_voice_memory()
    active_conversation_id = conversation_id
    conversation = get_conversation(active_conversation_id)
    if conversation is None:
        print(
            f"Conversation {active_conversation_id} does not exist; "
            f"using default [{DEFAULT_CONVERSATION_ID}]"
        )
        active_conversation_id = DEFAULT_CONVERSATION_ID

    if WAKE_WORD_SETTINGS.enabled:
        detector = WakeWordDetector(WAKE_WORD_SETTINGS)
        try:
            detector.load()
            print("IRRU is listening for 'irru'...")
            while True:
                try:
                    detected = detector.listen()
                except (OSError, RuntimeError) as error:
                    print(
                        "Wake-word microphone error; "
                        f"returning to manual voice mode: {error}"
                    )
                    break
                if not detected:
                    return
                print("IRRU wake phrase detected. Listening for your command...")
                try:
                    _process_voice_turn(
                        duration,
                        conversation_id=active_conversation_id,
                    )
                except Exception as error:
                    print(
                        "Command turn failed and IRRU is returning to "
                        f"wake-word listening: {error}"
                    )
                print("IRRU is listening for 'irru'...")
        except (WakeWordError, ValueError) as error:
            print(
                f"Wake-word unavailable: {error}. "
                "Use the manual keyboard voice workflow."
            )

    while True:
        command = input("\nPress Enter to record, or type q to quit: ")
        if command.strip().lower() in {"q", "quit"}:
            print("\nIRRU stopped.")
            return
        if command.strip().startswith(":"):
            _, active_conversation_id = _process_terminal_command(
                command,
                active_conversation_id,
            )
            continue
        if command.strip():
            print("Press Enter to record, or type q to quit.")
            continue

        try:
            _process_voice_turn(
                duration,
                conversation_id=active_conversation_id,
            )
        except Exception as error:
            print(f"\nWarning: This voice turn failed and can be retried: {error}")
