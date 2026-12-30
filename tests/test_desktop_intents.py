import pytest

from app.tools.intent_router import detect_desktop_intent, detect_tool_intent


@pytest.mark.parametrize(
    ("message", "tool"),
    [
        ("Move the mouse to x 400 y 300.", "move_pointer"),
        ("Click.", "click_pointer"),
        ("Double-click.", "click_pointer"),
        ("Right-click.", "click_pointer"),
        ("Scroll down 3 steps.", "scroll_pointer"),
        ("Drag from x 100 y 200 to x 500 y 200.", "drag_pointer"),
        ("Type hello world.", "type_text"),
        ("Press Enter.", "press_key"),
        ("Take a screenshot.", "capture_screen"),
        ("IRRU stop.", "stop_desktop_control"),
    ],
)
def test_desktop_intents(message, tool):
    assert detect_desktop_intent(message)["tool_name"] == tool


def test_desktop_intent_does_not_override_app_and_browser():
    assert detect_tool_intent("Open Chrome")["tool_name"] == "open_application"
    assert detect_tool_intent("Open GitHub")["tool_name"] == "open_website"


@pytest.mark.parametrize(
    "message",
    [
        "Get desktop capabilities.",
        "Check desktop control availability.",
        "Is desktop control ready?",
        "Can you control my mouse and keyboard?",
        "Check whether mouse control is available.",
        "Check whether keyboard control is working.",
        "What desktop-control backend are you using?",
        "Is screen capture available?",
        "Check IRRU desktop capabilities.",
    ],
)
def test_desktop_capability_intents(message):
    intent = detect_desktop_intent(message)
    assert intent == {"tool_name": "get_desktop_capabilities", "arguments": {}}


@pytest.mark.parametrize(
    "message",
    [
        "Explain desktop control architecture.",
        "How does a mouse work?",
        "What is a desktop backend?",
        "Open desktop capabilities",
    ],
)
def test_general_desktop_questions_do_not_match_capabilities(message):
    assert detect_desktop_intent(message) is None


def test_grounded_click_intent_is_explicit():
    intent = detect_desktop_intent("Click the Settings icon confirmed")
    assert intent["tool_name"] == "locate_and_click_desktop_text"
    assert intent["arguments"]["target"] == "Settings"
    assert intent["arguments"]["confirmed"] is True


def test_grounded_double_click_and_move_target():
    double = detect_desktop_intent("Double-click the folder.")
    assert double["tool_name"] == "locate_and_click_desktop_text"
    assert double["arguments"]["count"] == 2
    move = detect_desktop_intent("Move the pointer to search box.")
    assert move["tool_name"] == "locate_and_move_desktop_text"
    assert move["arguments"]["target"] == "search box"


def test_natural_directional_mouse_move_intent():
    intent = detect_desktop_intent("Move the mouse 200 pixels to the right.")
    assert intent == {
        "tool_name": "move_pointer",
        "arguments": {"dx": 200, "dy": 0},
    }


def test_select_copy_and_describe_intents():
    assert detect_desktop_intent("Select all and copy.")["tool_name"] == "select_and_copy"
    assert detect_desktop_intent(
        "Take a screenshot and tell me what is on the screen."
    )["tool_name"] == "describe_desktop_screen"


@pytest.mark.parametrize(
    "message",
    ["How are you?", "Open the settings menu", "Click the link"],
)
def test_ordinary_or_ambiguous_messages_not_desktop(message):
    intent = detect_desktop_intent(message)
    assert intent is None
