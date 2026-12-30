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


@pytest.mark.parametrize(
    ("message", "position"),
    [
        ("Click the center of the screen.", "center"),
        ("Click on the center of the screen.", "center"),
        ("Click in the middle of the screen.", "center"),
        ("Click at the top-left corner.", "top-left"),
        ("Click at the bottom-right corner.", "bottom-right"),
        ("Click at the top-right corner.", "top-right"),
        ("Click at the bottom-left corner.", "bottom-left"),
    ],
)
def test_coordinate_click_intents(message, position):
    intent = detect_desktop_intent(message)
    assert intent == {
        "tool_name": "click_pointer",
        "arguments": {"position": position, "confirmed": False},
    }


def test_coordinate_click_confirmed():
    intent = detect_desktop_intent(
        "Click at the top-left corner confirmed."
    )
    assert intent["arguments"]["confirmed"] is True


@pytest.mark.parametrize(
    ("message", "position"),
    [
        ("click center confirmed", "center"),
        ("confirm center click", "center"),
        ("yes, confirm the center click", "center"),
        ("confirm top-left click", "top-left"),
        ("yes confirm the bottom-right click", "bottom-right"),
        ("click on the center of the screen to confirm.", "center"),
    ],
)
def test_natural_position_confirmation_intents(message, position):
    intent = detect_desktop_intent(message)
    assert intent == {
        "tool_name": "click_pointer",
        "arguments": {"position": position, "confirmed": True},
    }


def test_click_enter_to_confirm_requests_clarification():
    intent = detect_desktop_intent("click enter to confirm")
    assert intent["tool_name"] == "desktop_needs_clarification"
    assert "ambiguous" in intent["arguments"]["message"]


def test_arbitrary_yes_does_not_confirm():
    assert detect_desktop_intent("yes") is None


def test_exact_whisper_hallucination_tail_does_not_break_position():
    intent = detect_desktop_intent(
        "click on the center of the screen. "
        "IRRU desktop control mouse keyboard type text press Enter "
        "click scroll drag"
    )
    assert intent == {
        "tool_name": "click_pointer",
        "arguments": {"position": "center", "confirmed": False},
    }


@pytest.mark.parametrize(
    "message",
    [
        "Click on the center and press Enter.",
        "Click at the top-left corner then type hello.",
        "Click the bottom-right corner and tap the Login button.",
    ],
)
def test_mixed_position_action_requests_clarification(message):
    intent = detect_desktop_intent(message)
    assert intent["tool_name"] == "desktop_needs_clarification"
    assert "multiple or conflicting" in intent["arguments"]["message"]


@pytest.mark.parametrize(
    "message",
    [
        "Click the Login button.",
        "Click the Submit text.",
    ],
)
def test_ocr_click_targets_remain_grounded(message):
    intent = detect_desktop_intent(message)
    assert intent["tool_name"] == "locate_and_click_desktop_text"
    assert intent["arguments"]["target"] in {
        "Login button",
        "Submit text",
    }


@pytest.mark.parametrize(
    "message",
    [
        "Click the center of the screen.",
        "Click in the middle of the screen.",
        "Click at the top-left corner.",
        "Click at the bottom-right corner.",
    ],
)
def test_positional_clicks_are_not_ocr_targets(message):
    intent = detect_desktop_intent(message)
    assert intent["tool_name"] == "click_pointer"
    assert intent["arguments"]["position"]


@pytest.mark.parametrize(
    ("message", "payload"),
    [
        ("Type IRRU voice test 123.", "IRRU voice test 123"),
        ("Please type IRRU voice test 123.", "IRRU voice test 123"),
        (
            "Could you please type IRRU voice test 123?",
            "IRRU voice test 123",
        ),
        ("Can you type hello world?", "hello world"),
    ],
)
def test_natural_polite_type_commands(message, payload):
    intent = detect_desktop_intent(message)
    assert intent["tool_name"] == "type_text"
    assert intent["arguments"]["text"] == payload
    assert intent["arguments"]["confirmed"] is False


@pytest.mark.parametrize(
    "message",
    [
        "Please press Enter.",
        "Could you please press Enter?",
        "Can you press Enter?",
    ],
)
def test_natural_polite_press_commands(message):
    intent = detect_desktop_intent(message)
    assert intent == {
        "tool_name": "press_key",
        "arguments": {"key": "enter"},
    }


@pytest.mark.parametrize(
    "message",
    [
        "How do I type in Python?",
        "What does the keyboard do?",
        "Can you explain typing?",
    ],
)
def test_ordinary_type_questions_are_not_desktop_commands(message):
    assert detect_desktop_intent(message) is None


@pytest.mark.parametrize(
    "message",
    [
        "Could you please type ERO VICE test 1 to 3?",
        "TAP IRROW WISE TEST 1-2-3 Thanks for watching!",
    ],
)
def test_ambiguous_irru_asr_substitution_requests_clarification(message):
    intent = detect_desktop_intent(message)
    assert intent["tool_name"] == "desktop_needs_clarification"
    assert "couldn't confidently recognize" in intent["arguments"]["message"]


@pytest.mark.parametrize(
    "message",
    [
        "please tap hello one two three",
        "Tap hello one two three.",
        "Could you please tap hello one two three?",
    ],
)
def test_ambiguous_type_tap_asr_requests_clarification(message):
    intent = detect_desktop_intent(message)
    assert intent == {
        "tool_name": "desktop_needs_clarification",
        "arguments": {
            "message": (
                'Did you mean type "hello one two three" or '
                "tap a screen element?"
            ),
        },
    }


def test_explicit_tap_screen_retains_click_behavior():
    intent = detect_desktop_intent("Tap the screen.")
    assert intent == {
        "tool_name": "click_pointer",
        "arguments": {"button": "left", "count": 1},
    }


def test_explicit_tap_clear_target_uses_grounded_click():
    intent = detect_desktop_intent("Tap the button.")
    assert intent == {
        "tool_name": "locate_and_click_desktop_text",
        "arguments": {"target": "button", "confirmed": False},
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
