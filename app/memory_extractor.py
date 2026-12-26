
import json
import os
import re

from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from app.ollama_settings import SETTINGS
from app.performance import measure_stage


OLLAMA_URL = os.getenv(
    "OLLAMA_URL",
    "http://127.0.0.1:11434/api/chat",
)

MODEL_NAME = os.getenv(
    "OLLAMA_MODEL",
    "qwen2.5:1.5b",
)

REQUEST_TIMEOUT = SETTINGS.request_timeout
KEEP_ALIVE = SETTINGS.keep_alive

ALLOWED_CATEGORIES = {
    "personal",
    "education",
    "projects",
    "skills",
    "preferences",
    "goals",
    "work",
    "interests",
}


EXTRACTION_INSTRUCTION = """
You are a personal memory extraction engine.

Your task is to extract explicitly stated, useful personal facts
from a user's message.

STRICT RULES:

1. Extract only facts explicitly stated by the user.
2. Never invent, assume, or infer personal information.
3. Ignore questions, hypothetical examples, and fictional statements.
4. Ignore temporary conversational information.
5. Do not extract information from an assistant's perspective.
6. Extract stable information useful for future conversations.
7. Do not extract passwords, API keys, credentials, or secrets.
8. Do not automatically store sensitive personal information,
   including health, religion, political beliefs, sexual life,
   or precise location.
9. Use short, descriptive fact keys in snake_case.
10. If the message contains no useful facts, return an empty list.
11. Return only valid JSON.

Allowed categories:
- personal
- education
- projects
- skills
- preferences
- goals
- work
- interests

Use consistent fact keys.

Examples:

Input:
"My name is Irfan."

Output:
{
  "facts": [
    {
      "category": "personal",
      "fact_key": "name",
      "fact_value": "Irfan"
    }
  ]
}

Input:
"I am studying Computer Science with Artificial Intelligence."

Output:
{
  "facts": [
    {
      "category": "education",
      "fact_key": "university_program",
      "fact_value": "Computer Science with Artificial Intelligence"
    }
  ]
}

Input:
"My favorite project is Jarvis, Jr."

Output:
{
  "facts": [
    {
      "category": "projects",
      "fact_key": "favorite_project",
      "fact_value": "Jarvis, Jr."
    }
  ]
}

Input:
"What is my favorite project?"

Output:
{
  "facts": []
}

Always follow the JSON structure:
{
  "facts": []
}
"""


def extract_facts(text: str) -> list[dict]:
    """Extract explicitly stated personal facts using local Ollama."""

    if not text or not text.strip():
        raise ValueError("Input text cannot be empty.")
      
        # Reject direct questions before calling the LLM.
    if text.strip().endswith("?"):
        return []

    # Detect combined learning and project statements.
    combined_match = re.search(
        r"\b(?:i am|i'm)\s+learning\s+(.+?)\s+and\s+building\s+(.+?)[.!?]*$",
        text.strip(),
        re.IGNORECASE,
    )

    if combined_match:
        technologies = combined_match.group(1).strip()
        project = combined_match.group(2).strip()

        return [
            {
                "category": "skills",
                "fact_key": "learning_technologies",
                "fact_value": technologies,
            },
            {
                "category": "projects",
                "fact_key": "current_project",
                "fact_value": project,
            },
        ]


    # Detect individual learning statements.
    learning_match = re.search(
        r"\b(?:learning|practicing)\s+(.+?)[.!?]*$",
        text.strip(),
        re.IGNORECASE,
    )

    if learning_match:
        technologies = learning_match.group(1).strip()

        return [{
            "category": "skills",
            "fact_key": "learning_technologies",
            "fact_value": technologies,
        }]

    if learning_match:
        technologies = learning_match.group(1).strip()

        return [{
            "category": "skills",
            "fact_key": "learning_technologies",
            "fact_value": technologies,
        }]

    payload = {
        "model": MODEL_NAME,
        "messages": [
            {
                "role": "system",
                "content": EXTRACTION_INSTRUCTION,
            },
            {
                "role": "user",
                "content": text.strip(),
            },
        ],
        "format": "json",
        "stream": False,
        "keep_alive": KEEP_ALIVE,
        "options": {
            "temperature": 0.1,
            "num_ctx": 2048,
            "num_predict": 256,
        },
    }

    request = Request(
        OLLAMA_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        print(f"Extracting facts using: {MODEL_NAME}")

        with measure_stage("ollama_fact_extraction"):
            with urlopen(request, timeout=REQUEST_TIMEOUT) as response:
                result = json.loads(response.read().decode("utf-8"))

        content = result.get("message", {}).get("content", "")
        data = json.loads(content)

        extracted = data.get("facts", [])

        if not isinstance(extracted, list):
            raise ValueError("Invalid facts structure returned by Ollama.")

        validated_facts = []

        for fact in extracted:
            if not isinstance(fact, dict):
                continue

            category = fact.get("category")
            fact_key = fact.get("fact_key")
            fact_value = fact.get("fact_value")

            if not all(
                isinstance(value, str)
                for value in (category, fact_key, fact_value)
            ):
                continue

            category = category.strip().lower()
            fact_key = fact_key.strip().lower()
            fact_value = fact_value.strip()

            if category not in ALLOWED_CATEGORIES:
                continue

            if not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", fact_key):
                continue

            if not fact_value or len(fact_value) > 300:
                continue

            # The extracted value must be present in the original message.
            if fact_value.casefold() not in text.casefold():
                continue

            # Correct common learning-technologies misclassification.
            if (
                category == "projects"
                and fact_key == "favorite_project"
                and re.search(r"\b(learning|studying|practicing)\b", text, re.I)
            ):
                category = "skills"
                fact_key = "learning_technologies"

            validated_facts.append({
                "category": category,
                "fact_key": fact_key,
                "fact_value": fact_value,
            })

        return validated_facts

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
            f"Fact extraction timed out after {REQUEST_TIMEOUT} seconds."
        ) from error

    except json.JSONDecodeError as error:
        raise RuntimeError(
            "Ollama returned invalid JSON during fact extraction."
        ) from error
