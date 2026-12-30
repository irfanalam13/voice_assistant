
from app.llm import generate_response
from app.memory_retriever import retrieve_fact
from app.tools.dispatcher import handle_tool_request
from app.tools.intent_router import (
    detect_incomplete_calculation,
    detect_tool_intent,
)
from app.memory import DEFAULT_CONVERSATION_ID, search_conversation_pairs

FACT_RESPONSE_TEMPLATES = {
    "learning_technologies": "You told me you're learning {value}.",
    "current_project": "You told me you're currently building {value}.",
    "favorite_project": "You told me your favorite project is {value}.",
    "university_program": "You told me you're studying {value}.",
}


def build_fact_response(fact: dict) -> str:
    """Build an answer directly from a verified database fact."""

    fact_key = fact["fact_key"]
    fact_value = fact["fact_value"]

    template = FACT_RESPONSE_TEMPLATES.get(
        fact_key,
        "According to my stored memory, {value}.",
    )

    return template.format(value=fact_value)


def build_tool_response(tool_result: dict) -> str:
    """Convert a tool result into a natural-language response."""

    tool_name = tool_result["tool_name"]
    if tool_result.get("status") == "ERROR":
        error = tool_result.get("error", "Unknown error")
        if tool_name == "get_desktop_capabilities":
            return f"Desktop capability check failed: {error}"
        return f"Tool failed: {error}"
    result = tool_result.get("result")

    if tool_name == "get_desktop_capabilities":
        return _build_desktop_capabilities_response(result)

    if tool_name == "calculator":
        return f"The result is {result}."

    if tool_name == "current_datetime":
        return (
            f"It's {result['time']} on {result['day']}, "
            f"{result['date']} "
            f"(timezone: {result['timezone']})."
        )

    if tool_name == "task_create":
        task = tool_result["result"]
        return f"Created task #{task['id']}: {task['title']}."

    if tool_name == "task_list":
        task_list = tool_result["result"]
        if not task_list:
            return "There are no matching tasks."
        lines = [
            f"{task['id']}. {task['title']} "
            f"[{task['status']}, {task['priority']}]"
            for task in task_list
        ]
        return "Tasks:\n" + "\n".join(lines)

    if tool_name == "task_get":
        task = tool_result["result"]
        if task is None:
            return "Task not found."
        return (
            f"Task #{task['id']}: {task['title']} "
            f"[{task['status']}, {task['priority']}]"
        )

    if tool_name in {"task_update", "task_complete"}:
        task = tool_result["result"]
        if task is None:
            return "Task not found."
        return f"Updated task #{task['id']}: {task['title']}."

    if tool_name == "task_delete":
        return "Task deleted."

    if tool_name == "open_application":
        return f"Opened {result['application']}."
    if tool_name == "open_website":
        return f"Opened {result['url']} in your browser."

    if tool_name == "open_url":
        return f"Opened {result['url']} in your browser."

    if tool_name == "search_web":
        return f"Opened Google search results for: {result['url']}"


    if tool_name == "reminder_create":
        reminder = tool_result["result"]
        return f"Created reminder #{reminder['id']}: {reminder['title']}."

    if tool_name == "reminder_list":
        reminder_list = tool_result["result"]
        if not reminder_list:
            return "There are no matching reminders."
        return "Reminders:\n" + "\n".join(
            f"{item['id']}. {item['title']} [{item['status']}]"
            for item in reminder_list
        )

    if tool_name in {"reminder_update", "reminder_cancel", "reminder_deliver"}:
        reminder = tool_result["result"]
        if reminder is None:
            return "Reminder not found."
        return f"Updated reminder #{reminder['id']}: {reminder['title']}."

    if tool_name == "daily_briefing":
        counts = result["counts"]
        priorities = result["recommended_priorities"]
        lines = [
            f"Daily briefing for {result['local_date']} ({result['timezone']}):",
            (
                f"{counts['overdue_tasks']} overdue, "
                f"{counts['today_tasks']} due today, "
                f"{counts['completed_today']} completed today."
            ),
        ]
        if priorities:
            lines.append("Top priorities:")
            lines.extend(
                f"- {item['task']['title']} ({item['reason']})"
                for item in priorities
            )
        else:
            lines.append("No active dated tasks are currently recommended.")
        return "\n".join(lines)

    if tool_name in {
        "get_desktop_capabilities", "capture_screen", "locate_desktop_text",
        "locate_and_click_desktop_text", "locate_and_move_desktop_text",
        "describe_desktop_screen", "start_desktop_control", "move_pointer",
        "click_pointer", "scroll_pointer", "drag_pointer", "type_text",
        "press_key", "select_and_copy", "release_all_inputs", "stop_desktop_control",
    }:
        if isinstance(result, dict) and result.get("success") is False:
            return f"Desktop action failed: {result.get('message', 'Unknown failure')}."
        if tool_name == "capture_screen":
            if isinstance(result, dict) and not result.get("supported"):
                return result.get("message", "Screen capture is unsupported.")
        if isinstance(result, dict):
            verification = result.get("data", {})
            if isinstance(verification, dict):
                status = verification.get("input_verification_status")
                reason = verification.get("verification_reason")
                if status == "verified":
                    return "Desktop input sent and visually verified."
                if status == "not_verified":
                    return (
                        "Desktop input sent. Visual verification was not "
                        f"confirmed: {reason or 'insufficient evidence'}."
                    )
                if status == "verification_unavailable":
                    return (
                        "Desktop input sent. Visual verification unavailable: "
                        f"{reason or 'capture or OCR unavailable'}."
                    )
                if status == "failed":
                    return (
                        "Desktop action failed: "
                        f"{reason or 'input was not confirmed'}."
                    )
            if tool_name == "describe_desktop_screen" and result.get("text"):
                return str(result["text"])
            if result.get("message"):
                return str(result["message"])
            if result.get("input_sent"):
                return "Desktop input sent. The result was not visually verified."
        return "Desktop control result received."

    return "The tool completed successfully."


def _status_text(value, true_text="Available", false_text="Unavailable"):
    if value is True:
        return true_text
    if value is False:
        return false_text
    return "Unknown"


def _build_desktop_capabilities_response(result) -> str:
    if not isinstance(result, dict):
        return "Desktop capability report unavailable: the tool returned no dictionary."

    def value(key, fallback="Unknown"):
        item = result.get(key)
        return fallback if item is None or item == "" else str(item)

    input_status = str(result.get("input_verification_status", "unknown")).lower()
    input_verification = {
        "verified": "Verified",
        "not_verified": "Not yet verified",
        "failed": "Verification failed",
        "unknown": "Unknown",
    }.get(input_status, value("input_verification_status"))

    portal_available = result.get("screenshot_portal_available")
    if portal_available is None:
        portal_available = result.get("screen_capture")
    portal_text = _status_text(portal_available)
    permission = str(result.get("screenshot_permission_status", "unknown")).lower()
    permission_text = {
        "unknown": "permission unknown/not tested",
        "not_tested": "permission unknown/not tested",
        "granted": "permission granted",
        "denied": "permission denied",
        "cancelled": "permission cancelled",
    }.get(permission, f"permission {value('screenshot_permission_status')}")
    if portal_available is True:
        portal_text = f"{portal_text}, {permission_text}"

    daemon = result.get("daemon_reachable")
    if daemon is True:
        daemon_text = "Reachable"
    elif daemon is False:
        daemon_text = "Unavailable"
    else:
        daemon_text = "Unknown"
    if result.get("daemon_socket_exists") is False:
        daemon_text = "Socket missing"

    input_ready = result.get("input_backend_ready")
    if input_ready is None:
        input_ready = result.get("mouse_keyboard")
    input_ready_text = _status_text(
        input_ready,
        true_text="Ready",
        false_text="Not ready",
    )

    lines = [
        "Desktop capability report:",
        f"Platform: {value('platform')}",
        f"Session: {value('session_type')}",
        f"Input backend: {value('backend')}",
        f"ydotool: {_status_text(result.get('ydotool_installed'), 'Installed', 'Unavailable')}",
        f"Daemon: {daemon_text}",
        f"Daemon socket: {value('daemon_socket')}",
        f"uinput device: {_status_text(result.get('uinput_exists', result.get('uinput')), 'Available', 'Unavailable')}",
        f"Mouse and keyboard prerequisites: {input_ready_text}",
        f"Actual input injection: {input_verification}",
        f"Screenshot portal: {portal_text}",
        f"OCR: {_status_text(result.get('tesseract_installed', result.get('visual_grounding')), 'Tesseract installed', 'Unavailable')}",
    ]
    return "\n".join(lines)


def _build_tool_route_result(tool_result: dict) -> dict:
    if tool_result["status"] == "NEEDS_CLARIFICATION":
        return {
            "status": "NEEDS_CLARIFICATION",
            "response": tool_result["response"],
        }
    if tool_result["status"] == "SUCCESS":
        response = build_tool_response(tool_result)
        return {
            "status": "TOOL_EXECUTED",
            "response": response,
            "tool_name": tool_result["tool_name"],
            "tool_result": tool_result["result"],
        }
    result = {
        "status": "TOOL_ERROR",
        "response": (
            "I couldn't complete that request: "
            f"{tool_result['error']}"
        ),
        "tool_name": tool_result["tool_name"],
    }
    if tool_result.get("execution") is not None:
        result["execution"] = tool_result["execution"]
    return result



def route_request(
    question: str,
    history: list | None = None,
    current_message_id: int | None = None,
    conversation_id: int = DEFAULT_CONVERSATION_ID,
) -> dict:
    """
    Route requests using memory, tools, or the LLM.

    Priority:
        1. Explicit recognized tool commands
        2. Verified personal memory
        3. Unknown personal information
        4. Incomplete calculation clarification
        5. General-purpose LLM
    """

    incomplete_calculation = detect_incomplete_calculation(question)
    if incomplete_calculation is None:
        intent = detect_tool_intent(question)
        if intent is not None:
            safe_arguments = {
                key: (
                    f"length={len(value)}"
                    if key == "text" and isinstance(value, str)
                    else value
                )
                for key, value in intent["arguments"].items()
            }
            print(
                f"TOOL_INTENT_DETECTED tool={intent['tool_name']} "
                f"arguments={safe_arguments}"
            )
            tool_result = handle_tool_request(question, intent)
            if tool_result is not None:
                return _build_tool_route_result(tool_result)

    memory_result = retrieve_fact(question)
    status = memory_result["status"]

    if status == "FOUND":
        response = build_fact_response(memory_result["fact"])

        return {
            "status": "FOUND",
            "response": response,
        }

    if status == "UNKNOWN":
        response = (
            "I don't have that information in my verified memory yet, "
            "so I don't want to guess."
        )

        return {
            "status": "UNKNOWN",
            "response": response,
        }

    if status == "NOT_PERSONAL":

        # Never send an explicitly incomplete calculation to a tool or LLM.
        if incomplete_calculation is not None:
            return {
                "status": "NEEDS_CLARIFICATION",
                "response": incomplete_calculation,
            }

        # Retrieve semantically relevant historical conversations.
        try:
            conversation_memories = search_conversation_pairs(
                question,
                limit=3,
                exclude_message_id=current_message_id,
                conversation_id=conversation_id,
            )

            # Recent history already contains these exchanges.
            recent_user_messages = {
                item.get("content", "").strip()
                for item in (history or [])
                if item.get("role") == "user"
            }

            conversation_memories = [
                item
                for item in conversation_memories
                if item["user_message"] not in recent_user_messages
            ]

        except Exception as error:
            print(f"Warning: Conversation retrieval failed: {error}")
            conversation_memories = []

        response = generate_response(
            question,
            history=history,
            facts=[],
            conversation_memories=conversation_memories,
        )

        return {
            "status": "NOT_PERSONAL",
            "response": response,
        }

    return {
        "status": status,
        "response": "I'm sorry, I couldn't process your request.",
    }
