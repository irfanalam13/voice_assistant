import re


DATETIME_PATTERNS = [
    r"\bwhat time is it\b",
    r"\bwhat is the time\b",
    r"\bcurrent time\b",
    r"\bwhat(?:'s| is) today's date\b",
    r"\bwhat is the date\b",
    r"\bcurrent date\b",
    r"\bwhat day is it\b",
    r"\btoday's date\b",
    r"\bcurrent date and time\b",
    r"\bdate and time now\b",
]

CALCULATION_PREFIXES = [
    r"calculate\s+",
    r"compute\s+",
    r"what is\s+",
    r"what's\s+",
    r"conclude\s+to\s+",
]

OPERATOR_WORDS = {
    r"\bmultiplied by\b": "*",
    r"\bmultiply by\b": "*",
    r"\btimes\b": "*",
    r"\bdivided by\b": "/",
    r"\bplus\b": "+",
    r"\bminus\b": "-",
    r"\bmodulo\b": "%",
}


def _extract_calculation(message: str) -> str | None:
    """Extract a simple arithmetic expression from natural language."""

    normalized = message.lower().strip().rstrip("?.!")

    # 1. Remove the natural-language calculation prefix.
    for prefix in CALCULATION_PREFIXES:
        normalized = re.sub(
            rf"^{prefix}",
            "",
            normalized,
            count=1,
        )

    # 2. Convert mathematical words into operators.
    for word_pattern, operator in OPERATOR_WORDS.items():
        normalized = re.sub(word_pattern, operator, normalized)
        
    # Handle multiplication written as x between numbers.
    normalized = re.sub(
        r"(?<=\d)\s*x\s*(?=\d)",
        " * ",
        normalized,
    )

    # 3. Handle Whisper transcribing "multiplied by" as simply "by".
    normalized = re.sub(
        r"(?<=\d)\s+by\s+(?=\d)",
        " * ",
        normalized,
    )

    # 4. Remove commas Whisper may insert before mathematical operators.
    normalized = re.sub(
        r"(?<=\d),\s*(?=[+\-*/%])",
        " ",
        normalized,
    )

    # 5. Accept only numeric expressions and mathematical operators.
    if not re.fullmatch(r"[0-9\s().+\-*/%]+", normalized):
        return None

    # 6. Require at least one mathematical operator.
    if not re.search(r"[+\-*/%]", normalized):
        return None

    return normalized.strip()

def detect_incomplete_calculation(message: str) -> str | None:
    """Detect explicit calculation requests with a missing second operand."""

    if not isinstance(message, str) or not message.strip():
        return None

    normalized = message.lower().strip().rstrip("?.!")

    # Only inspect explicit calculation requests.
    calculation_prefix = re.match(
        r"^(?:calculate|compute|conclude\s+to)\s+(.+)$",
        normalized,
    )

    if not calculation_prefix:
        return None

    expression = calculation_prefix.group(1).strip()

    # Extract the first numeric operand.
    number_match = re.match(
        r"^(\d+(?:\.\d+)?)\s*,?\s*(.*)$",
        expression,
    )

    if not number_match:
        return None

    first_number = number_match.group(1)
    remainder = number_match.group(2).strip()

    clarification_patterns = [
        (
            r"^(?:multiplied by|multiply by)\s*$",
            f"Your calculation is incomplete. What number should I multiply {first_number} by?",
        ),
        (
            r"^divided by\s*$",
            f"Your calculation is incomplete. What number should I divide {first_number} by?",
        ),
        (
            r"^plus\s*$",
            f"Your calculation is incomplete. What number should I add to {first_number}?",
        ),
        (
            r"^minus\s*$",
            f"Your calculation is incomplete. What number should I subtract from {first_number}?",
        ),
    ]

    for pattern, response in clarification_patterns:
        if re.fullmatch(pattern, remainder):
            return response

    return None


def detect_tool_intent(message: str) -> dict | None:
    """Detect whether a message requests an available tool."""

    if not isinstance(message, str) or not message.strip():
        return None

    normalized = message.lower().strip()

    # Date/time detection
    for pattern in DATETIME_PATTERNS:
        if re.search(pattern, normalized):
            return {
                "tool_name": "current_datetime",
                "arguments": {},
            }

    # Calculator detection
    expression = _extract_calculation(normalized)

    if expression is not None:
        return {
            "tool_name": "calculator",
            "arguments": {
                "expression": expression,
            },
        }

    return None