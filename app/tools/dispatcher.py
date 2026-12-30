from app.tools.intent_router import detect_tool_intent
from app.tools.registry import execute_tool
from time import perf_counter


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
        "desktop_needs_clarification",
    }:
        return {
            "status": "NEEDS_CLARIFICATION",
            "tool_name": tool_name,
            "response": arguments["message"],
        }

    try:
        started = perf_counter()
        print(
            f"TOOL_EXECUTION_STARTED tool={tool_name} "
            f"action={tool_name}"
        )
        result = execute_tool(tool_name, arguments)
        elapsed = perf_counter() - started
        print(
            f"TOOL_EXECUTION_COMPLETED tool={tool_name} "
            f"elapsed_ms={elapsed * 1000:.1f}"
        )

        return {
            "status": "SUCCESS",
            "tool_name": tool_name,
            "result": result,
        }

    except (ValueError, RuntimeError) as error:
        print(
            f"TOOL_EXECUTION_FAILED tool={tool_name} "
            f"error_type={type(error).__name__}"
        )
        return {
            "status": "ERROR",
            "tool_name": tool_name,
            "error": str(error),
            "execution": {
                "tool_name": tool_name,
                "action_attempted": tool_name,
                "backend_command_result": {
                    "status": "failed",
                    "error": str(error),
                },
                "success": False,
                "error": str(error),
                "input_sent": False,
                "input_visually_verified": False,
                "input_verification_status": "not_verified",
                "verification_reason": str(error),
            },
        }
