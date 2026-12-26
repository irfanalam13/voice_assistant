import pytest

from app.tools.registry import (
    get_available_tools,
    execute_tool,
)


def test_get_available_tools():
    tools = get_available_tools()

    names = [tool["name"] for tool in tools]

    assert "calculator" in names
    assert "current_datetime" in names


def test_execute_calculator():
    result = execute_tool(
        "calculator",
        {"expression": "25 * 4"},
    )

    assert result == 100


def test_execute_datetime():
    result = execute_tool("current_datetime")

    assert "date" in result
    assert "time" in result
    assert "timezone" in result


def test_unknown_tool():
    with pytest.raises(ValueError, match="Unknown tool"):
        execute_tool("delete_files")


def test_missing_arguments():
    with pytest.raises(ValueError, match="Missing required arguments"):
        execute_tool("calculator")


def test_unexpected_arguments():
    with pytest.raises(ValueError, match="Unexpected arguments"):
        execute_tool(
            "calculator",
            {"expression": "10 + 5", "command": "whoami"},
        )


def test_arguments_must_be_dictionary():
    with pytest.raises(ValueError, match="dictionary"):
        execute_tool("calculator", "10 + 5")

def test_open_application_is_registered():
    tools = get_available_tools()
    names = [tool["name"] for tool in tools]

    assert "open_application" in names


def test_open_application_requires_application_argument():
    with pytest.raises(ValueError, match="Missing required arguments"):
        execute_tool("open_application")