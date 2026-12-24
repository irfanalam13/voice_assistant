
import re

from app.memory import get_facts


FACT_PATTERNS = {
    "learning_technologies": [
        r"\bwhat (?:technology|technologies|tech|language|framework)\s+(?:am i|i am)\s+learning\b",
        r"\bwhich (?:technology|technologies|framework)\s+am i learning\b",
        r"\bwhat skills am i learning\b",
    ],
    "current_project": [
        r"\bwhat project am i currently building\b",
        r"\bwhich project am i building\b",
        r"\bwhat am i currently building\b",
        r"\bwhat is my current project\b",
    ],
    "favorite_project": [
        r"\bwhat is my favorite project\b",
        r"\bwhich is my favorite project\b",
    ],
    "university_program": [
        r"\bwhat am i studying\b",
        r"\bwhat is my university program\b",
        r"\bwhat degree am i studying\b",
    ],
}


# Conservative indicators of a question about the user's personal information.

PERSONAL_PATTERNS = [
    r"\bmy\b",
    r"\bwhat do you remember about me\b",
    r"\bwhat have i told you\b",
    r"\bwhat do you know about me\b",
    r"\bwhat (?:am|was) i\b",
    r"\bwhich .{0,40}\b(?:am|was) i\b",
    r"\bwho am i\b",
    r"\bwhat have i\b",
    r"\bwhat did i\b",
    r"\bwhat are we building\b",
    r"\bwhat are we building toward\b",
    r"\bwhat are we trying to build\b",
    r"\bwhat is this project\b",
    r"\bwhat is the goal of (?:this|our|my) project\b",
    r"\bwhat are we trying to achieve\b",
]


def is_personal_question(question: str) -> bool:
    """Detect questions asking about the user's personal information."""
    return any(
        re.search(pattern, question, re.IGNORECASE)
        for pattern in PERSONAL_PATTERNS
    )


def retrieve_fact(question: str) -> dict:
    """Classify a question and retrieve a verified personal fact."""

    if not question or not question.strip():
        raise ValueError("Question cannot be empty.")

    normalized_question = question.strip().lower()

    # 1. Look for a specifically supported fact.
    for fact_key, patterns in FACT_PATTERNS.items():
        for pattern in patterns:
            if re.search(pattern, normalized_question):
                facts = get_facts()

                for fact in facts:
                    if fact["fact_key"] == fact_key:
                        return {
                            "status": "FOUND",
                            "fact": fact,
                        }

                return {
                    "status": "UNKNOWN",
                    "fact": None,
                }

    # 2. An unsupported personal question must not be guessed.
    if is_personal_question(normalized_question):
        return {
            "status": "UNKNOWN",
            "fact": None,
        }

    # 3. General questions should go to the LLM.
    return {
        "status": "NOT_PERSONAL",
        "fact": None,
    }
