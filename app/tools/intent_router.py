import re

from app.tools.task_intents import detect_task_intent
from app.tools.reminder_intents import detect_reminder_intent
from app.tools.application_launcher import APPLICATIONS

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

KNOWN_WHISPER_HALLUCINATION_TAILS = (
    "IRRU desktop control mouse keyboard type text press Enter "
    "click scroll drag",
    "Thanks for watching",
)


def _strip_known_whisper_hallucination_tails(text: str) -> str:
    cleaned = text.strip()
    changed = True
    while changed:
        changed = False
        for tail in KNOWN_WHISPER_HALLUCINATION_TAILS:
            pattern = rf"\s*[.!?]*\s*{re.escape(tail)}\s*[.!?]*$"
            stripped = re.sub(pattern, "", cleaned, flags=re.I)
            if stripped != cleaned:
                cleaned = stripped.strip()
                changed = True
    return cleaned


def _coordinate_click_intent(text: str) -> dict | None:
    cleaned = _strip_known_whisper_hallucination_tails(text)
    lower = cleaned.lower()
    position_pattern = (
        r"(center|middle|top[- ]left|top[- ]right|"
        r"bottom[- ]left|bottom[- ]right)"
    )
    full_match = re.fullmatch(
        r"click\s+(?:on\s+|at\s+|in\s+)?(?:the\s+)?"
        + position_pattern
        + r"(?:\s+of\s+(?:the\s+)?screen|\s+corner)?"
        r"(?:\s+confirmed)?[!.?]*",
        cleaned,
        re.I,
    )
    if full_match:
        location = full_match.group(1).lower().replace(" ", "-")
        position = {
            "center": "center",
            "middle": "center",
            "top-left": "top-left",
            "top-right": "top-right",
            "bottom-left": "bottom-left",
            "bottom-right": "bottom-right",
        }[location]
        return {
            "tool_name": "click_pointer",
            "arguments": {
                "position": position,
                "confirmed": bool(re.search(r"\bconfirmed\b", lower)),
            },
        }

    remainder_match = re.match(
        r"^click\s+(?:on\s+|at\s+|in\s+)?(?:the\s+)?"
        + position_pattern
        + r"(?:\s+of\s+(?:the\s+)?screen|\s+corner)?(.*)$",
        cleaned,
        re.I,
    )
    if remainder_match:
        remainder = remainder_match.group(2).strip().lower()
        allowed_remainder = re.fullmatch(
            r"(?:[,.!?]\s*)?(?:(?:please|now|confirmed|to confirm)\s*)*"
            r"(?:[,.!?]\s*)?",
            remainder,
        )
        if allowed_remainder:
            location = remainder_match.group(1).lower().replace(" ", "-")
            position = {
                "center": "center",
                "middle": "center",
                "top-left": "top-left",
                "top-right": "top-right",
                "bottom-left": "bottom-left",
                "bottom-right": "bottom-right",
            }[location]
            return {
                "tool_name": "click_pointer",
                "arguments": {
                    "position": position,
                    "confirmed": bool(
                        re.search(r"\b(?:confirmed|confirm)\b", remainder)
                    ),
                },
            }
        return {
            "tool_name": "desktop_needs_clarification",
            "arguments": {
                "message": (
                    "That transcript contains multiple or conflicting "
                    "desktop actions. Please repeat one command at a time."
                ),
            },
        }
    return None


def _position_confirmation_intent(text: str) -> dict | None:
    position_pattern = (
        r"(center|middle|top[- ]left|top[- ]right|"
        r"bottom[- ]left|bottom[- ]right)"
    )
    match = re.fullmatch(
        r"(?:yes[,!]?\s*)?"
        r"confirm\s+(?:the\s+)?"
        + position_pattern
        + r"\s+click[.!?]*",
        text.strip(),
        re.I,
    )
    if match is None:
        return None
    location = match.group(1).lower().replace(" ", "-")
    position = {
        "center": "center",
        "middle": "center",
        "top-left": "top-left",
        "top-right": "top-right",
        "bottom-left": "bottom-left",
        "bottom-right": "bottom-right",
    }[location]
    return {
        "tool_name": "click_pointer",
        "arguments": {"position": position, "confirmed": True},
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
    """Detect explicit calculation requests missing their final operand."""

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

    # Preserve helpful responses for simple natural-language operators.
    first_number_match = re.match(
        r"^(\d+(?:\.\d+)?)\s*,?\s*(.*)$",
        expression,
    )

    if not first_number_match:
        return None

    first_number = first_number_match.group(1)
    remainder = first_number_match.group(2).strip()

    incomplete_word_operators = {
        r"(?:multiplied by|multiply by|times)":
            f"What number should I multiply {first_number} by?",
        r"divided by":
            f"What number should I divide {first_number} by?",
        r"plus":
            f"What number should I add to {first_number}?",
        r"minus":
            f"What number should I subtract from {first_number}?",
        r"modulo":
            f"What number should I calculate the remainder with for {first_number}?",
    }

    for pattern, question in incomplete_word_operators.items():
        if re.fullmatch(rf"(?:{pattern})\s*", remainder):
            return f"Your calculation is incomplete. {question}"

    # Detect trailing symbolic operators in simple and compound expressions.
    # Longer operators must be checked before their shorter counterparts.
    operator_match = re.search(
        r"(\*\*|//|[+\-*/%])\s*$",
        expression,
    )

    if not operator_match:
        return None

    operator = operator_match.group(1)
    preceding_expression = expression[:operator_match.start()].strip()

    # Ensure the expression before the operator contains a numeric operand
    # and only characters supported by our calculator.
    if not re.fullmatch(r"[0-9\s().+\-*/%]+", preceding_expression):
        return None


    if not re.search(r"\d", preceding_expression):
        return None

    # Preserve the original friendly responses for simple expressions.
    if re.fullmatch(r"\d+(?:\.\d+)?", preceding_expression):
        simple_operator_questions = {
            "*": f"What number should I multiply {first_number} by?",
            "+": f"What number should I add to {first_number}?",
            "-": f"What number should I subtract from {first_number}?",
            "/": f"What number should I divide {first_number} by?",
            "%": (
                "What number should I calculate the remainder with "
                f"for {first_number}?"
            ),
        }

        question = simple_operator_questions.get(operator)

        if question:
            return f"Your calculation is incomplete. {question}"

    # Compound expressions use a generic clarification.
    return (
        "Your calculation is incomplete. "
        f"What number should come after the '{operator}' operator?"
    )
def detect_application_intent(message: str) -> dict | None:
    """Detect explicit requests to launch desktop applications."""

    if not isinstance(message, str) or not message.strip():
        return None

    normalized = message.lower().strip()
    aliases = sorted(APPLICATIONS, key=len, reverse=True)
    application_pattern = "|".join(re.escape(alias) for alias in aliases)

    pattern = (
        r"\b(?:open|launch|start|run)\s+(?:the\s+)?"
        rf"(?P<application>{application_pattern})\b"
    )

    match = re.search(pattern, normalized)

    if match:
        application = match.group("application")
    else:
        unknown_pattern = (
            r"\b(?:open|launch|start|run)\s+(?:the\s+)?"
            r"(?P<application>[a-z0-9][a-z0-9 .+#_-]{0,40}?)"
            r"(?=\s+(?:please|for me|now)\b|[?.!,]|$)"
        )
        unknown_match = re.search(unknown_pattern, normalized)

        if not unknown_match:
            return None

        application = unknown_match.group("application").strip()

    return {
        "tool_name": "open_application",
        "arguments": {"application": application},
    }



def detect_browser_intent(message: str) -> dict | None:
    """Detect explicit website navigation and web-search requests."""

    if not isinstance(message, str) or not message.strip():
        return None

    normalized = message.strip()
    search_match = re.match(
        r"^(?:search(?:\s+the\s+web)?(?:\s+for)?|google)\s+(.+?)\s*[?.!]*$",
        normalized,
        re.IGNORECASE,
    )
    if search_match:
        query = search_match.group(1).strip()
        if query:
            return {"tool_name": "search_web", "arguments": {"query": query}}

    website_match = re.match(
        r"^(?:open|visit|go\s+to|navigate\s+to)\s+(?:the\s+)?(.+?)\s*[?.!]*$",
        normalized,
        re.IGNORECASE,
    )
    if not website_match:
        return None

    destination = website_match.group(1).strip()
    if destination.lower() in APPLICATIONS:
        return None
    if (
        "://" in destination
        or "." in destination
        or destination.lower() in {
            "google", "youtube", "github", "facebook", "wikipedia",
            "stackoverflow", "reddit", "duckduckgo", "python docs",
            "mdn", "mozilla", "openai", "chatgpt",
        }
        or " website" in destination.lower()
    ):
        return {"tool_name": "open_website", "arguments": {"website": destination}}
    return None


def detect_desktop_intent(message: str) -> dict | None:
    if not isinstance(message, str) or not message.strip():
        return None
    text = message.strip()
    lower = text.lower()

    capability_patterns = [
        r"\b(?:get|check|show|report)\s+(?:irru\s+)?(?:desktop(?:[- ]control)?\s+)?capabilities\b",
        r"\b(?:check|verify)\s+(?:desktop(?:[- ]control)?\s+)?(?:control\s+)?availability\b",
        r"\b(?:is|are)\s+(?:desktop(?:[- ]control)?|irru desktop(?:[- ]control)?)\s+(?:ready|available|working)\b",
        r"\b(?:can|could)\s+(?:you|irru)\s+(?:control|operate|use)\s+(?:my\s+)?(?:mouse(?:\s+and\s+keyboard)?|keyboard(?:\s+and\s+mouse)?)(?:\s+and\s+keyboard)?\b",
        r"\b(?:check|verify)\s+(?:whether\s+)?(?:mouse|keyboard|mouse\s+and\s+keyboard|keyboard\s+and\s+mouse)(?:\s+control)?\s+(?:is\s+)?(?:available|working|ready)\b",
        r"\b(?:is|are)\s+(?:screen capture|screenshot|portal screenshot)\s+(?:available|ready|working)\b",
        r"\bwhat\s+(?:desktop(?:[- ]control)?\s+)?backend\s+(?:are\s+you|is\s+irru)\s+(?:using|on)\b",
    ]
    if any(re.search(pattern, lower) for pattern in capability_patterns):
        return {"tool_name": "get_desktop_capabilities", "arguments": {}}

    if re.search(r"\b(stop controlling (?:the )?(?:computer|desktop)|irru stop|stop desktop)\b", lower):
        return {"tool_name": "stop_desktop_control", "arguments": {}}
    if re.search(r"\b(start controlling (?:the )?(?:computer|desktop)|irru start|start desktop)\b", lower):
        return {"tool_name": "start_desktop_control", "arguments": {}}

    absolute = re.search(
        r"\bmove(?:\s+the)?(?:\s+mouse|\s+pointer)?\s+to\s+x\s+(\d+)\s+y\s+(\d+)",
        lower,
    )
    if absolute:
        return {"tool_name": "move_pointer", "arguments": {
            "x": int(absolute.group(1)), "y": int(absolute.group(2)),
        }}

    directional_relative = re.match(
        r"^move(?:\s+the)?\s+(?:mouse|pointer)\s+"
        r"(\d+)\s+pixels?\s+to\s+the\s+(left|right|up|down)\s*[!.]*$",
        text,
        re.I,
    )
    if directional_relative:
        distance = int(directional_relative.group(1))
        direction = directional_relative.group(2).lower()
        dx = {"left": -distance, "right": distance}.get(direction, 0)
        dy = {"up": -distance, "down": distance}.get(direction, 0)
        return {"tool_name": "move_pointer", "arguments": {"dx": dx, "dy": dy}}

    relative = re.search(
        r"\bmove(?:\s+the)?(?:\s+mouse|\s+pointer)?\s+(?:by\s+)?([+-]?\d+)\s*,?\s*([+-]?\d+)",
        lower,
    )
    if relative:
        return {"tool_name": "move_pointer", "arguments": {
            "dx": int(relative.group(1)), "dy": int(relative.group(2)),
        }}

    position_confirmation = _position_confirmation_intent(text)
    if position_confirmation is not None:
        return position_confirmation

    grounded_double = re.match(r"^double[- ]click\s+(?:the\s+)?(.+?)(?:\s+confirmed)?[!.]*$", text, re.I)
    if grounded_double:
        target = re.sub(r"\s+confirmed\s*$", "", grounded_double.group(1), flags=re.I).strip()
        return {
            "tool_name": "locate_and_click_desktop_text",
            "arguments": {"target": target, "count": 2, "confirmed": bool(re.search(r"\bconfirmed\b", lower))},
        }
    if re.search(r"\bdouble[- ]click\b", lower):
        return {"tool_name": "click_pointer", "arguments": {"button": "left", "count": 2}}
    if re.search(r"\bright[- ]click\b", lower):
        return {
            "tool_name": "click_pointer",
            "arguments": {
                "button": "right",
                "count": 1,
                "confirmed": bool(re.search(r"\bconfirmed\b", lower)),
            },
        }
    if re.fullmatch(r"(?:click|left[- ]click)\s*[!.]*", lower):
        return {"tool_name": "click_pointer", "arguments": {"button": "left", "count": 1}}

    coordinate_click = _coordinate_click_intent(text)
    if coordinate_click is not None:
        return coordinate_click

    scroll = re.search(r"\bscroll\s+(up|down)(?:\s+(?:by\s+)?(\d+)\s*(?:steps?)?)?", lower)
    if scroll:
        steps = int(scroll.group(2) or 3)
        if scroll.group(1) == "up":
            steps = -steps
        return {"tool_name": "scroll_pointer", "arguments": {"steps": steps}}

    drag = re.search(
        r"\bdrag\s+from\s+x\s+(\d+)\s+y\s+(\d+)\s+to\s+x\s+(\d+)\s+y\s+(\d+)",
        lower,
    )
    if drag:
        return {"tool_name": "drag_pointer", "arguments": {
            "x1": int(drag.group(1)), "y1": int(drag.group(2)),
            "x2": int(drag.group(3)), "y2": int(drag.group(4)),
            "confirmed": bool(re.search(r"\bconfirmed\b", lower)),
        }}

    tap_match = re.match(
        r"^(?:(?:please|could you(?: please)?|can you)\s+)?"
        r"tap\s+(.+)$",
        text,
        re.I,
    )
    if tap_match:
        tapped = tap_match.group(1).strip()
        tapped = re.sub(r"[.!?]\s*$", "", tapped)
        likely_irru_substitution = re.match(
            r"^(?:ero(?:\s+vice)?|irrow(?:\s+wise|\s+wize)?"
            r"|irru\s+vice)(?:\s+|$)",
            tapped,
            re.I,
        )
        if likely_irru_substitution:
            return {
                "tool_name": "desktop_needs_clarification",
                "arguments": {
                    "message": (
                        "I couldn't confidently recognize the IRRU name "
                        "in that typing command. Please repeat the command "
                        "with the intended text."
                    ),
                },
            }
        if tapped.lower() in {"the screen", "screen"}:
            return {
                "tool_name": "click_pointer",
                "arguments": {"button": "left", "count": 1},
            }
        if tapped.lower().startswith("the "):
            target = tapped[4:].strip()
            if target:
                return {
                    "tool_name": "locate_and_click_desktop_text",
                    "arguments": {
                        "target": target,
                        "confirmed": False,
                    },
                }
        if len(tapped.split()) >= 3:
            return {
                "tool_name": "desktop_needs_clarification",
                "arguments": {
                    "message": (
                        f'Did you mean type "{tapped}" or '
                        "tap a screen element?"
                    ),
                },
            }
        if tapped:
            return {
                "tool_name": "locate_and_click_desktop_text",
                "arguments": {
                    "target": tapped,
                    "confirmed": False,
                },
            }

    type_match = re.match(
        r"^(?:(?:please|could you(?: please)?|can you)\s+)?"
        r"type\s+(.+)$",
        text,
        re.I,
    )
    if type_match:
        typed = type_match.group(1).strip()
        typed = re.sub(r"[.!?]\s*$", "", typed)
        confirmed = bool(re.search(r"\bconfirmed\s*$", typed, re.I))
        typed = re.sub(r"\s+confirmed\s*$", "", typed, flags=re.I).strip()
        likely_irru_substitution = re.match(
            r"^(?:ero(?:\s+vice)?|irrow(?:\s+wise|\s+wize)?"
            r"|irru\s+vice)(?:\s+|$)",
            typed,
            re.I,
        )
        if likely_irru_substitution:
            return {
                "tool_name": "desktop_needs_clarification",
                "arguments": {
                    "message": (
                        "I couldn't confidently recognize the IRRU name "
                        "in that typing command. Please repeat the command "
                        "with the intended text."
                    ),
                },
            }
        return {
            "tool_name": "type_text",
            "arguments": {"text": typed, "confirmed": confirmed},
        }

    if re.search(r"\bselect\s+all\s+(?:and\s+)?copy\b", lower):
        return {"tool_name": "select_and_copy", "arguments": {}}

    press_match = re.match(
        r"^(?:(?:please|could you(?: please)?|can you)\s+)?"
        r"press\s+(enter|escape|tab|backspace|delete|"
        r"arrow\s+(?:left|right|up|down))\s*[!.?]*$",
        text,
        re.I,
    )
    if press_match:
        key = press_match.group(1).lower().replace("arrow ", "arrow")
        return {"tool_name": "press_key", "arguments": {"key": key}}

    if re.search(r"\btake\s+(?:a\s+)?screenshot\b.*\b(?:tell|describe|what).*screen\b", lower):
        return {"tool_name": "describe_desktop_screen", "arguments": {}}
    if re.search(r"\btake\s+(?:a\s+)?screenshot\b", lower):
        return {"tool_name": "capture_screen", "arguments": {}}

    move_target = re.match(r"^move(?:\s+the)?\s+(?:mouse|pointer)\s+to\s+(?:the\s+)?(.+?)\s*[!.]*$", text, re.I)
    if move_target:
        target = move_target.group(1).strip()
        if target.lower() not in {"top-right corner", "top left corner", "bottom-right corner", "bottom-left corner"}:
            return {"tool_name": "locate_and_move_desktop_text", "arguments": {"target": target}}

    grounded_click = re.match(
        r"^click\s+(?:the\s+)?(.+?)(?:\s+icon)?\s*(?:confirmed)?[!.]*$",
        text,
        re.I,
    )
    if grounded_click:
        target = re.sub(r"\s+(?:icon|confirmed)\s*$", "", grounded_click.group(1), flags=re.I).strip()
        target = re.sub(r"^the\s+", "", target, flags=re.I).strip()
        if target and target.lower() not in {"link"}:
            if re.fullmatch(
                r"(?:the\s+)?enter\s+to\s+confirm",
                target,
                re.I,
            ):
                return {
                    "tool_name": "desktop_needs_clarification",
                    "arguments": {
                        "message": (
                            "That transcript is ambiguous. Did you mean "
                            "click the Enter text to confirm, or press Enter?"
                        ),
                    },
                }
            if target.lower() in {
                "center", "middle", "center of the screen",
                "middle of the screen", "top-left corner",
                "bottom-right corner",
            }:
                return None
            return {
                "tool_name": "locate_and_click_desktop_text",
                "arguments": {
                    "target": target,
                    "confirmed": bool(re.search(r"\bconfirmed\b", lower)),
                },
            }

    return None


def detect_tool_intent(message: str) -> dict | None:
    """Detect whether a message requests an available tool."""

    if not isinstance(message, str) or not message.strip():
        return None

    desktop_intent = detect_desktop_intent(message)
    if desktop_intent is not None:
        return desktop_intent

    lower = message.lower()
    if re.search(
        r"\b(what should i focus on today|daily briefing|priorities today|"
        r"overdue tasks|scheduled for tomorrow|summarize my progress today)\b",
        lower,
    ):
        arguments = {}
        if "scheduled for tomorrow" in lower:
            arguments["date"] = "tomorrow"
        elif "today" in lower or "daily briefing" in lower:
            arguments["date"] = "today"
        return {"tool_name": "daily_briefing", "arguments": arguments}
    # Preserve known desktop application aliases first.
    normalized_message = message.lower().strip()
    known_application = any(
        re.search(
            rf"\b(?:open|launch|start|run)\s+(?:the\s+)?{re.escape(alias)}\b",
            normalized_message,
        )
        for alias in sorted(APPLICATIONS, key=len, reverse=True)
    )

    if known_application:
        return detect_application_intent(message)

    browser_intent = detect_browser_intent(message)
    if browser_intent is not None:
        return browser_intent

    application_intent = detect_application_intent(message)
    if application_intent is not None:
        return application_intent

    reminder_intent = detect_reminder_intent(message)
    if reminder_intent is not None:
        return reminder_intent

    task_intent = detect_task_intent(message)
    if task_intent is not None:
        return task_intent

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
