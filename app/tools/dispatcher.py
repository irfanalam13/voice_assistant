from app.tools.intent_router import detect_tool_intent
from app.tools.registry import execute_tool


def handle_tool_request(
    message: str,
    intent: dict | None = None,
) -> dict | None:
    """
    Detect and execute a tool request.

    Returns None when no tool intent is detected.
    """

    if intent is None:
        intent = detect_tool_intent(message)

    if intent is None:
        return None

    tool_name = intent["tool_name"]
    arguments = intent["arguments"]

    if tool_name in {
        "task_needs_clarification",
        "reminder_needs_clarification",
    }:
        return {
            "status": "NEEDS_CLARIFICATION",
            "tool_name": tool_name,
            "response": arguments["message"],
        }

    try:
        result = execute_tool(tool_name, arguments)

        return {
            "status": "SUCCESS",
            "tool_name": tool_name,
            "result": result,
        }

    except (ValueError, RuntimeError) as error:
        return {
            "status": "ERROR",
            "tool_name": tool_name,
            "error": str(error),
        }
