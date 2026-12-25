
from app.audio.recorder import record_audio
from app.audio.speech_to_text import transcribe_audio
from app.audio.text_to_speech import speak

from app.memory import (
    DEFAULT_CONVERSATION_ID,
    initialize_memory,
    get_recent_messages,
    save_message,
    save_fact,
    get_total_messages,
)

from app.memory_extractor import extract_facts
from app.response_router import route_request


NO_SPEECH_RESPONSE = "I couldn't hear you clearly. Please try again."


def _speak_response(response: str) -> None:
    """Speak a response without allowing an audio-output failure to end a turn."""
    try:
        speak(response)
    except Exception as error:
        print(f"Warning: Text-to-speech failed: {error}")


def _process_voice_turn(duration: int) -> str:
    """Process one voice turn through memory, routing, and speech output."""
    audio_path = record_audio(
        "/tmp/jarvis-live-input.wav",
        duration=duration,
    )

    print("\n[1/7] Recognizing your speech...")
    try:
        recognized_text = transcribe_audio(audio_path)
    except ValueError as error:
        print(f"Warning: No speech was transcribed: {error}")
        recognized_text = ""

    print("\nYOU:")
    print(recognized_text)

    if not recognized_text or not recognized_text.strip():
        print("\nJARVIS:")
        print(NO_SPEECH_RESPONSE)
        _speak_response(NO_SPEECH_RESPONSE)
        return NO_SPEECH_RESPONSE

    print("\n[2/7] Retrieving conversation history...")

    history = get_recent_messages(limit=10)

    print(f"Loaded {len(history)} previous messages.")

    print("\n[3/7] Saving your message...")

    message_id = save_message("user", recognized_text)

    print(f"User message saved: #{message_id}")

    print("\n[4/7] Extracting personal facts...")

    try:
        extracted_facts = extract_facts(recognized_text)

        if extracted_facts:
            for fact in extracted_facts:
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

    routing_result = route_request(
        recognized_text,
        history=history,
        current_message_id=message_id,
        conversation_id=DEFAULT_CONVERSATION_ID,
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

    elif status == "NOT_PERSONAL":
        print("General question detected. Using Ollama...")

    else:
        print(f"Unexpected routing status: {status}")

    print("\nJARVIS:")
    print(response)

    save_message("assistant", response)

    print(f"\nTotal messages stored: {get_total_messages()}")

    print("\n[6/7] Jarvis is speaking...")

    _speak_response(response)

    print("\n[7/7] Interaction completed.")

    return response


def run_voice_assistant(duration: int = 5) -> str:
    """Run one voice interaction, preserving the existing single-turn API."""
    print("\n========== JARVIS VOICE ASSISTANT ==========")
    initialize_memory()
    return _process_voice_turn(duration)


def run_voice_assistant_loop(duration: int = 5) -> None:
    """Run voice turns until the user enters ``q`` or ``quit``."""
    print("\n========== JARVIS VOICE ASSISTANT ==========")
    initialize_memory()

    while True:
        command = input("\nPress Enter to record, or type q to quit: ")
        if command.strip().lower() in {"q", "quit"}:
            print("\nJarvis stopped.")
            return
        if command.strip():
            print("Press Enter to record, or type q to quit.")
            continue

        try:
            _process_voice_turn(duration)
        except Exception as error:
            print(f"\nWarning: This voice turn failed and can be retried: {error}")
