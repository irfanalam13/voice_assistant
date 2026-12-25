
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


def run_voice_assistant(duration: int = 5) -> str:
    """Record, understand, retrieve memories, execute tools, and speak."""

    print("\n========== JARVIS VOICE ASSISTANT ==========")

    # Initialize persistent memory.
    initialize_memory()

    # 1. Record audio.
    audio_path = record_audio(
        "/tmp/jarvis-live-input.wav",
        duration=duration,
    )

    # 2. Convert speech to text.
    print("\n[1/7] Recognizing your speech...")
    recognized_text = transcribe_audio(audio_path)

    print("\nYOU:")
    print(recognized_text)

    if not recognized_text or not recognized_text.strip():
        response = "I couldn't hear you clearly. Please try again."

        print("\nJARVIS:")
        print(response)

        speak(response)
        return response

    # 3. Retrieve previous conversation history.
    print("\n[2/7] Retrieving conversation history...")

    history = get_recent_messages(limit=10)

    print(f"Loaded {len(history)} previous messages.")

    # 4. Save the user's message.
    print("\n[3/7] Saving your message...")

    message_id = save_message("user", recognized_text)

    print(f"User message saved: #{message_id}")

    # 5. Extract and save explicitly stated personal facts.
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

    # 6. Route the request.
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

    # Display the response.
    print("\nJARVIS:")
    print(response)

    # Save the assistant's response.
    save_message("assistant", response)

    print(f"\nTotal messages stored: {get_total_messages()}")

    # 7. Convert response to speech.
    print("\n[6/7] Jarvis is speaking...")

    speak(response)

    print("\n[7/7] Interaction completed.")

    return response
