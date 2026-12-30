import os
from datetime import datetime, timedelta


MAX_TEXT_LENGTH = 2000
MAX_COORDINATE = 10000
MAX_SCROLL_STEPS = 50
MAX_MOVEMENT_DURATION_SECONDS = 10
MAX_DRAG_DURATION_SECONDS = 10
MAX_CLICK_COUNT = 3
MAX_ACTION_TIMEOUT_SECONDS = 15

ALLOWED_MOUSE_BUTTONS = {"left", "right", "middle"}
ALLOWED_KEYS = {
    "enter", "escape", "tab", "arrowleft", "arrowright",
    "arrowup", "arrowdown", "backspace", "delete",
    "ctrl+a", "ctrl+c", "ctrl+v", "ctrl+s",
}


def validate_coordinate(value, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer.")
    if value < 0 or value > MAX_COORDINATE:
        raise ValueError(f"{name} must be between 0 and {MAX_COORDINATE}.")
    return value


def validate_relative(value: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer.")
    if abs(value) > MAX_COORDINATE:
        raise ValueError(f"{name} exceeds the allowed movement bound.")
    return value


def validate_button(button: str) -> str:
    if button not in ALLOWED_MOUSE_BUTTONS:
        raise ValueError(
            "Mouse button must be one of: " + ", ".join(sorted(ALLOWED_MOUSE_BUTTONS))
        )
    return button


def validate_click_count(count: int) -> int:
    if isinstance(count, bool) or not isinstance(count, int):
        raise ValueError("Click count must be an integer.")
    if count < 1 or count > MAX_CLICK_COUNT:
        raise ValueError(f"Click count must be between 1 and {MAX_CLICK_COUNT}.")
    return count


def validate_scroll_steps(steps: int) -> int:
    if isinstance(steps, bool) or not isinstance(steps, int):
        raise ValueError("Scroll steps must be an integer.")
    if abs(steps) > MAX_SCROLL_STEPS:
        raise ValueError(f"Scroll steps must not exceed {MAX_SCROLL_STEPS}.")
    return steps


def validate_text(text: str) -> str:
    if not isinstance(text, str):
        raise ValueError("Text must be a string.")
    if len(text) > MAX_TEXT_LENGTH:
        raise ValueError(f"Text exceeds {MAX_TEXT_LENGTH} characters.")
    if any(ord(char) < 32 and char not in "\n\t" for char in text):
        raise ValueError("Text contains disallowed control characters.")
    if "\x00" in text:
        raise ValueError("Text contains disallowed control characters.")
    return text


def validate_key(key: str) -> str:
    normalized = key.lower().replace(" ", "")
    if normalized not in ALLOWED_KEYS:
        raise ValueError(
            "Key is not allowlisted. Allowed keys: " + ", ".join(sorted(ALLOWED_KEYS))
        )
    return normalized
