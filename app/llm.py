
import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from app.prompts import SYSTEM_INSTRUCTION


OLLAMA_URL = os.getenv(
    "OLLAMA_URL",
    "http://127.0.0.1:11434/api/chat",
)

MODEL_NAME = os.getenv(
    "OLLAMA_MODEL",
    "qwen2.5:1.5b",
)

REQUEST_TIMEOUT = 120


def generate_response(
    prompt: str,
    history: list[dict] | None = None,
    facts: list[dict] | None = None,
    conversation_memories: list[dict] | None = None,
) -> str:
    """Generate a response using Ollama, facts, and conversation context."""

    if not prompt or not prompt.strip():
        raise ValueError("Prompt cannot be empty.")

    system_content = SYSTEM_INSTRUCTION

    # Rules apply even when there are no verified facts.
    system_content += """

MEMORY USAGE RULES:

1. Treat stored personal facts as independent pieces of information.
2. Use verified facts only for the information explicitly represented by their keys.
3. Never assume separate facts refer to the same project, person,
   organization, event, or technology.
4. Never combine separate facts to invent relationships.
5. Never add personal details that are not supported by verified facts.
6. If a personal fact is unavailable, clearly say that you do not know.
7. You may explain general concepts, but distinguish general knowledge
   from information about the user.
8. Previous conversation messages are context, not proof that an unstored
   personal fact is true.
9. Prioritize verified personal facts over assumptions when answering
   questions about the user's personal information.
"""

    # Add verified personal facts.
    if facts:
        facts_context = "\n\nVERIFIED PERSONAL FACTS:\n"

        for fact in facts:
            facts_context += (
                f"- {fact['fact_key']}: {fact['fact_value']}\n"
            )

        system_content += facts_context

    # Add semantically retrieved historical conversations.
    if conversation_memories:
        conversation_context = """

RELEVANT HISTORICAL CONVERSATIONS:

These are retrieved excerpts from previous conversations.
They provide context, not verified personal facts.
They may be incomplete or unrelated to the current situation.
Do not treat them as confirmed facts unless supported by verified memory.
"""

        for index, memory in enumerate(conversation_memories, start=1):
            user_message = memory.get("user_message", "")
            assistant_message = memory.get("assistant_message")

            conversation_context += f"\nConversation {index}:\n"
            conversation_context += f"User: {user_message}\n"

            if assistant_message:
                conversation_context += (
                    f"Assistant: {assistant_message}\n"
                )
            else:
                conversation_context += (
                    "Assistant: No stored reply is available.\n"
                )

        system_content += conversation_context

    messages = [
        {
            "role": "system",
            "content": system_content,
        }
    ]

    # Add recent conversation history.
    if history:
        for item in history:
            role = item.get("role")
            content = item.get("content", "")

            if (
                role in ("user", "assistant")
                and isinstance(content, str)
                and content.strip()
            ):
                messages.append({
                    "role": role,
                    "content": content,
                })

    # Add the current user message.
    messages.append({
        "role": "user",
        "content": prompt.strip(),
    })

    payload = {
        "model": MODEL_NAME,
        "messages": messages,
        "stream": False,
        "options": {
            "temperature": 0.3,
            "num_ctx": 3072,
            "num_predict": 512,
        },
    }

    request = Request(
        OLLAMA_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        print(f"Using local model: {MODEL_NAME}")

        with urlopen(request, timeout=REQUEST_TIMEOUT) as response:
            result = json.loads(response.read().decode("utf-8"))

        answer = result.get("message", {}).get("content", "").strip()

        if not answer:
            raise RuntimeError("Ollama returned an empty response.")

        return answer

    except HTTPError as error:
        details = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(
            f"Ollama HTTP error {error.code}: {details}"
        ) from error

    except URLError as error:
        raise RuntimeError(
            "Cannot connect to Ollama. Check that its service is running."
        ) from error

    except TimeoutError as error:
        raise RuntimeError(
            f"Ollama did not respond within {REQUEST_TIMEOUT} seconds."
        ) from error
