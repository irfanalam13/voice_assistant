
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
) -> str:
    """Generate a response using Ollama, facts, and conversation history."""

    if not prompt or not prompt.strip():
        raise ValueError("Prompt cannot be empty.")

    system_content = SYSTEM_INSTRUCTION

    # Add verified personal facts to the system context.
    if facts:
        facts_context = "\n\nVERIFIED PERSONAL FACTS:\n"

        for fact in facts:
            facts_context += (
                f"- {fact['fact_key']}: {fact['fact_value']}\n"
            )

        
            facts_context += """
        MEMORY USAGE RULES:

        1. Treat every stored fact as an independent piece of information.
        2. Use facts only for the information explicitly represented by their keys.
        3. Never assume that two separate facts refer to the same project,
        person, organization, event, or technology.
        4. Never combine separate facts to invent relationships.
        5. Never add details that are not explicitly supported by the facts.
        6. If a question asks for information that is not stored,
        clearly say that you do not know.
        7. You may explain general technical concepts,
        but distinguish general knowledge from personal facts.
        8. Prior conversation messages are context, not proof
        that an unstored personal fact is true.
        9. When answering questions about the user's personal information,
        prioritize verified personal facts over assumptions.
        """

        system_content += facts_context

    messages = [
        {
            "role": "system",
            "content": system_content,
        }
    ]

    # Add previous conversation messages.
    if history:
        for item in history:
            role = item.get("role")
            content = item.get("content", "")

            if role in ("user", "assistant") and content.strip():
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
