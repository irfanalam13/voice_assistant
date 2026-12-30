
from app.llm import generate_response
from app.memory_retriever import retrieve_fact
from app.tools.dispatcher import handle_tool_request
from app.tools.intent_router import detect_incomplete_calculation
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
    result = tool_result["result"]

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
            if tool_name == "describe_desktop_screen" and result.get("text"):
                return str(result["text"])
            if result.get("message"):
                return str(result["message"])
            if result.get("input_sent"):
                return "Desktop input sent. The result was not visually verified."
        return "Desktop control result received."

    return "The tool completed successfully."



def route_request(
    question: str,
    history: list | None = None,
    current_message_id: int | None = None,
    conversation_id: int = DEFAULT_CONVERSATION_ID,
) -> dict:
    """
    Route requests using memory, tools, or the LLM.

    Priority:
        1. Verified personal memory
        2. Unknown personal information
        3. Incomplete calculation clarification
        4. Available tools
        5. General-purpose LLM
    """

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
        clarification = detect_incomplete_calculation(question)

        if clarification is not None:
            return {
                "status": "NEEDS_CLARIFICATION",
                "response": clarification,
            }

        tool_result = handle_tool_request(question)

        if tool_result is not None:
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

            return {
                "status": "TOOL_ERROR",
                "response": (
                    "I couldn't complete that request: "
                    f"{tool_result['error']}"
                ),
                "tool_name": tool_result["tool_name"],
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
