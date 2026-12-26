import pytest

from app.tools.intent_router import detect_tool_intent, detect_incomplete_calculation
from app.tools import intent_router



@pytest.mark.parametrize(
    "message",
    [
        "What time is it?",
        "What is the time?",
        "Tell me the current time.",
        "What's today's date?",
        "What is the date?",
        "What day is it?",
        "Give me the current date and time.",
    ],
)
def test_detect_datetime_intent(message):
    result = detect_tool_intent(message)

    assert result == {
        "tool_name": "current_datetime",
        "arguments": {},
    }

@pytest.mark.parametrize(
    "message",
    [
        "Explain how Python works.",
        "What is FastAPI?",
        "Tell me about artificial intelligence.",
    ],
)

def test_unrelated_message_returns_none(message):
    assert detect_tool_intent(message) is None


@pytest.mark.parametrize("message", ["", " ", None, 123])
def test_invalid_message_returns_none(message):
    assert detect_tool_intent(message) is None

@pytest.mark.parametrize(
    "message, expected",
    [
        ("Calculate 25 * 4", "25 * 4"),
        ("Compute 10 + 20", "10 + 20"),
        ("What is 100 divided by 5?", "100 / 5"),
        ("Calculate 12 multiplied by 8", "12 * 8"),
        ("What is 100 minus 25?", "100 - 25"),
        ("Calculate 10 plus 20", "10 + 20"),
        ("Calculate 10 % 3", "10 % 3"),
    ],
)
def test_detect_calculator_intent(message, expected):
    result = detect_tool_intent(message)

    assert result == {
        "tool_name": "calculator",
        "arguments": {
            "expression": expected,
        },
    }

def test_detect_calculator_intent_with_by():
    result = detect_tool_intent("Calculate 125 by 8")

    assert result == {
        "tool_name": "calculator",
        "arguments": {"expression": "125 * 8"},
    }

def test_detect_calculator_intent_with_speech_comma():
    result = detect_tool_intent("Calculate 125, multiplied by 8.")

    assert result == {
        "tool_name": "calculator",
        "arguments": {"expression": "125 * 8"},
    }

@pytest.mark.parametrize(
    "message",
    [
        "Calculate the answer",
        "What is FastAPI?",
        "Explain multiplication.",
        "Tell me about Python.",
    ],
)
def test_invalid_calculation_returns_none(message):
    assert detect_tool_intent(message) is None

def test_detect_calculator_intent_with_x_multiplication():
    result = detect_tool_intent("Calculate 125.2x8.0.")

    assert result == {
        "tool_name": "calculator",
        "arguments": {"expression": "125.2 * 8.0"},
    }

def test_detect_calculator_intent_with_whisper_misheard_prefix():
    result = detect_tool_intent("Conclude to 125 Multiplied by 8.")

    assert result == {
        "tool_name": "calculator",
        "arguments": {"expression": "125 * 8"},
    }

def test_detect_calculator_intent_with_multiply_by():
    result = detect_tool_intent("Calculate 125, Multiply by 8.")

    assert result == {
        "tool_name": "calculator",
        "arguments": {"expression": "125 * 8"},
    }



@pytest.mark.parametrize(
    "message, expected",
    [
        (
            "Calculate 125 multiplied by",
            "Your calculation is incomplete. What number should I multiply 125 by?",
        ),
        (
            "Calculate 125 plus",
            "Your calculation is incomplete. What number should I add to 125?",
        ),
        (
            "Calculate 125 divided by",
            "Your calculation is incomplete. What number should I divide 125 by?",
        ),
        (
            "Compute 100 minus",
            "Your calculation is incomplete. What number should I subtract from 100?",
        ),
    ],
)
def test_detect_incomplete_calculation(message, expected):
    detector = getattr(
        intent_router,
        "detect_incomplete_calculation",
        None,
    )

    assert callable(detector)
    assert detector(message) == expected


@pytest.mark.parametrize(
    "message",
    [
        "Explain multiplication.",
        "What is FastAPI?",
        "Tell me about Python.",
        "Calculate the answer",
    ],
)
def test_normal_messages_are_not_incomplete_calculations(message):
    detector = getattr(
        intent_router,
        "detect_incomplete_calculation",
        None,
    )

    assert callable(detector)
    assert detector(message) is None


@pytest.mark.parametrize(
    "message, expected",
    [
        (
            "Calculate 125 *",
            "Your calculation is incomplete. What number should I multiply 125 by?",
        ),
        (
            "Calculate 125 +",
            "Your calculation is incomplete. What number should I add to 125?",
        ),
        (
            "Calculate 125 -",
            "Your calculation is incomplete. What number should I subtract from 125?",
        ),
        (
            "Calculate 125 /",
            "Your calculation is incomplete. What number should I divide 125 by?",
        ),
        (
            "Calculate 125 %",
            "Your calculation is incomplete. What number should I calculate the remainder with for 125?",
        ),
        (
            "Calculate 125 times",
            "Your calculation is incomplete. What number should I multiply 125 by?",
        ),
        (
            "Calculate 125 multiplied by",
            "Your calculation is incomplete. What number should I multiply 125 by?",
        ),
    ],
)
def test_detect_incomplete_symbol_and_word_operators(message, expected):
    assert intent_router.detect_incomplete_calculation(message) == expected


@pytest.mark.parametrize(
    "message, expected",
    [
        (
            "Calculate 125 + 5 *",
            "Your calculation is incomplete. What number should come after the '*' operator?",
        ),
        (
            "Calculate 125 * 8 +",
            "Your calculation is incomplete. What number should come after the '+' operator?",
        ),
        (
            "Calculate 125 **",
            "Your calculation is incomplete. What number should come after the '**' operator?",
        ),
        (
            "Calculate 125 //",
            "Your calculation is incomplete. What number should come after the '//' operator?",
        ),
    ],
)
def test_detect_incomplete_compound_calculation(message, expected):
    assert detect_incomplete_calculation(message) == expected

@pytest.mark.parametrize(
    "message, expected",
    [
        ("Open Chrome", "chrome"),
        ("Launch Brave", "brave"),
        ("Start VS Code", "vs code"),
        ("Open Visual Studio Code", "visual studio code"),
        ("Run Blender", "blender"),
        ("Open Kiro", "kiro"),
        ("Launch VLC", "vlc"),
        ("Open pgAdmin", "pgadmin"),
        ("Start VirtualBox", "virtualbox"),
        ("Open Remmina", "remmina"),
    ],
)
def test_detect_application_intent(message, expected):
    result = detect_tool_intent(message)

    assert result == {
        "tool_name": "open_application",
        "arguments": {"application": expected},
    }


@pytest.mark.parametrize(
    "message",
    [
        "Explain how Chrome works",
        "I like using Blender",
        "What is VS Code?",
    ],
)
def test_unapproved_or_unrelated_application_intent(message):
    assert detect_tool_intent(message) is None

def test_detect_unapproved_terminal_application():
    result = detect_tool_intent("Open Terminal")

    assert result == {
        "tool_name": "open_application",
        "arguments": {"application": "terminal"},
    }

@pytest.mark.parametrize(
    "message, expected_tool, expected_argument",
    [
        ("Open GitHub", "open_website", "website"),
        ("Open https://github.com", "open_website", "website"),
        ("Visit Python docs", "open_website", "website"),
        ("Go to unknown-example.com", "open_website", "website"),
        ("Search for Django REST Framework", "search_web", "query"),
        ("Search the web for Python tutorials", "search_web", "query"),
        ("Google FastAPI documentation", "search_web", "query"),
    ],
)
def test_detect_browser_intent(message, expected_tool, expected_argument):
    result = detect_tool_intent(message)

    assert result["tool_name"] == expected_tool
    assert expected_argument in result["arguments"]


def test_known_desktop_app_still_uses_application_tool():
    result = detect_tool_intent("Open Chrome")

    assert result["tool_name"] == "open_application"
    assert result["arguments"]["application"] == "chrome"


def test_unknown_desktop_app_still_reaches_application_allowlist():
    result = detect_tool_intent("Open Terminal")

    assert result["tool_name"] == "open_application"
    assert result["arguments"]["application"] == "terminal"
