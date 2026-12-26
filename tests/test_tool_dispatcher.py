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