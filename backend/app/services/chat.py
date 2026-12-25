from app.memory import (
    DEFAULT_CONVERSATION_ID,
    get_conversation,
    initialize_memory,
    get_recent_messages,
    save_message,
    save_fact,
)
from app.memory_extractor import extract_facts
from app.response_router import route_request


def process_chat_message(
    message: str,
    conversation_id: int = DEFAULT_CONVERSATION_ID,
) -> dict:
    """Process a text message using the existing assistant engine."""

    if (
        not isinstance(conversation_id, int)
        or isinstance(conversation_id, bool)
        or conversation_id <= 0
    ):
        raise ValueError("Conversation ID must be a positive integer.")

    if not isinstance(message, str):
        raise ValueError("Message cannot be empty.")
    message = message.strip()

    if not message:
        raise ValueError("Message cannot be empty.")

    # Ensure the database tables exist.
    initialize_memory()
    if get_conversation(conversation_id) is None:
        raise ValueError("Conversation does not exist.")

    # Retrieve history before saving the current message.
    history = get_recent_messages(
        limit=10,
        conversation_id=conversation_id,
    )

    # Persist the user's message.
    user_message_id = save_message(
        "user",
        message,
        conversation_id=conversation_id,
    )

    # Extract explicitly stated personal facts.
    # Extraction failures must not prevent the assistant from responding.
    try:
        extracted_facts = extract_facts(message)

        for fact in extracted_facts:
            save_fact(
                category=fact["category"],
                fact_key=fact["fact_key"],
                fact_value=fact["fact_value"],
                source_message_id=user_message_id,
            )

    except Exception as error:
        print(f"Warning: Fact extraction failed: {error}")

    # Reuse the existing memory, tool, and LLM routing pipeline.
    routing_result = route_request(
        message,
        history=history,
        current_message_id=user_message_id,
        conversation_id=conversation_id,
    )

    response = routing_result["response"]

    # Persist the assistant's response.
    assistant_message_id = save_message(
        "assistant",
        response,
        conversation_id=conversation_id,
    )

    return {
        "status": routing_result["status"],
        "response": response,
        "conversation_id": conversation_id,
        "user_message_id": user_message_id,
        "assistant_message_id": assistant_message_id,
    }
