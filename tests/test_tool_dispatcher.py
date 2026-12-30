from app.tools.dispatcher import handle_tool_request


def test_dispatch_calculator():
    result = handle_tool_request("Calculate 25 * 4")

    assert result["status"] == "SUCCESS"
    assert result["tool_name"] == "calculator"
    assert result["result"] == 100


def test_dispatch_datetime():
    result = handle_tool_request("What time is it?")

    assert result["status"] == "SUCCESS"
    assert result["tool_name"] == "current_datetime"

    datetime_result = result["result"]

    assert "date" in datetime_result
    assert "time" in datetime_result
    assert "timezone" in datetime_result


def test_dispatch_unknown_intent():
    result = handle_tool_request("Explain how Django works.")

    assert result is None


def test_dispatch_calculator_error():
    result = handle_tool_request("Calculate 10 / 0")

    assert result["status"] == "ERROR"
    assert result["tool_name"] == "calculator"
    assert result["error"] == "Cannot divide by zero."

def test_dispatch_open_application(monkeypatch):
    from app.tools import registry

    monkeypatch.setitem(
        registry.TOOLS["open_application"],
        "function",
        lambda application: {
            "application": application,
            "status": "launched",
        },
    )

    result = handle_tool_request("Open Chrome")

    assert result["status"] == "SUCCESS"
    assert result["tool_name"] == "open_application"
    assert result["result"]["application"] == "chrome"

def test_dispatch_open_website(monkeypatch):
    from app.tools import registry

    monkeypatch.setitem(
        registry.TOOLS["open_website"],
        "function",
        lambda website: {"url": "https://github.com", "status": "opened"},
    )

    result = handle_tool_request("Open GitHub")

    assert result["status"] == "SUCCESS"
    assert result["tool_name"] == "open_website"
    assert result["result"]["url"] == "https://github.com"


def test_dispatch_search_web(monkeypatch):
    from app.tools import registry

    monkeypatch.setitem(
        registry.TOOLS["search_web"],
        "function",
        lambda query: {
            "url": "https://www.google.com/search?q=python",
            "status": "opened",
        },
    )

    result = handle_tool_request("Search for Python")

    assert result["status"] == "SUCCESS"
    assert result["tool_name"] == "search_web"


def test_dispatch_confirmation_runtime_error():
    result = handle_tool_request("Click the Settings icon.")
    assert result["status"] == "ERROR"
    assert result["tool_name"] == "locate_and_click_desktop_text"
    assert "confirmation" in result["error"].lower()


def test_dispatch_desktop_capabilities_through_registered_tool(monkeypatch):
    from app.tools import registry

    expected = {
        "platform": "linux",
        "input_backend_ready": True,
        "input_injection_verified": False,
        "input_verification_status": "not_verified",
        "screenshot_permission_status": "unknown",
    }
    monkeypatch.setitem(
        registry.TOOLS["get_desktop_capabilities"],
        "function",
        lambda: expected,
    )

    result = handle_tool_request("Get desktop capabilities.")

    assert result["status"] == "SUCCESS"
    assert result["tool_name"] == "get_desktop_capabilities"
    assert result["result"] == expected


def test_dispatch_keyboard_error_has_structured_execution(monkeypatch):
    from app.tools import registry

    monkeypatch.setitem(
        registry.TOOLS["press_key"],
        "function",
        lambda key: (_ for _ in ()).throw(
            RuntimeError("ydotool daemon unavailable")
        ),
    )
    result = handle_tool_request("Press Enter.")
    assert result["status"] == "ERROR"
    assert result["execution"]["tool_name"] == "press_key"
    assert result["execution"]["success"] is False
    assert result["execution"]["input_visually_verified"] is False
    assert result["execution"]["backend_command_result"]["status"] == "failed"


def test_dispatch_coordinate_click_reaches_registered_tool(monkeypatch):
    from app.tools import registry

    calls = []
    monkeypatch.setitem(
        registry.TOOLS["click_pointer"],
        "function",
        lambda **arguments: calls.append(arguments) or {
            "success": True,
            "input_sent": True,
        },
    )
    result = handle_tool_request(
        "Click at the top-left corner confirmed."
    )
    assert result["status"] == "SUCCESS"
    assert calls == [{
        "position": "top-left",
        "confirmed": True,
    }]
