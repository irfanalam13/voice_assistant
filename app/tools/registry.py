from app.tools.calculator import calculate
from app.tools.datetime_tool import get_current_datetime
from app.tools.task_tools import (
    task_create,
    task_list,
    task_get,
    task_update,
    task_complete,
    task_delete,
)
from app.tools.reminder_tools import (
    reminder_create,
    reminder_list,
    reminder_get,
    reminder_update,
    reminder_cancel,
    reminder_due,
    reminder_deliver,
)
from app.planning.service import build_daily_briefing
from app.tools.application_launcher import launch_application
from app.tools.browser_control import open_url, open_website, search_web

def daily_briefing(date=None) -> dict:
    return build_daily_briefing(date)


TOOLS = {
    "open_website": {
        "description": "Open an approved website.",
        "function": open_website,
        "required_arguments": {"website"},
    },
    "open_url": {
        "description": "Open a validated URL on an approved domain.",
        "function": open_url,
        "required_arguments": {"url"},
    },
    "search_web": {
        "description": "Search the web using Google.",
        "function": search_web,
        "required_arguments": {"query"},
    },
    "open_application": {
        "description": "Open an approved installed desktop application.",
        "function": launch_application,
        "required_arguments": {"application"},
    },
    "calculator": {
        "description": "Perform mathematical calculations.",
        "function": calculate,
        "required_arguments": {"expression"},
    },
    "current_datetime": {
        "description": "Get the current local date and time.",
        "function": get_current_datetime,
        "required_arguments": set(),
    },
    "task_create": {
        "description": "Create a task.",
        "function": task_create,
        "required_arguments": {"title"},
        "optional_arguments": {"description", "priority", "due_at"},
    },
    "task_list": {
        "description": "List tasks.",
        "function": task_list,
        "required_arguments": set(),
        "optional_arguments": {"status", "priority"},
    },
    "task_get": {
        "description": "Retrieve task details.",
        "function": task_get,
        "required_arguments": {"task_id"},
        "optional_arguments": set(),
    },
    "task_update": {
        "description": "Update a task.",
        "function": task_update,
        "required_arguments": {"task_id"},
        "optional_arguments": {
            "title", "description", "priority", "due_at", "status"
        },
    },
    "task_complete": {
        "description": "Complete a task.",
        "function": task_complete,
        "required_arguments": {"task_id"},
        "optional_arguments": set(),
    },
    "task_delete": {
        "description": "Delete a confirmed task.",
        "function": task_delete,
        "required_arguments": {"task_id"},
        "optional_arguments": {"confirmed"},
    },
    "reminder_create": {
        "description": "Create a reminder.",
        "function": reminder_create,
        "required_arguments": {"title", "due_at"},
        "optional_arguments": {"description"},
    },
    "reminder_list": {
        "description": "List reminders.",
        "function": reminder_list,
        "required_arguments": set(),
        "optional_arguments": {"status"},
    },
    "reminder_get": {
        "description": "Retrieve a reminder.",
        "function": reminder_get,
        "required_arguments": {"reminder_id"},
    },
    "reminder_update": {
        "description": "Update a reminder.",
        "function": reminder_update,
        "required_arguments": {"reminder_id"},
        "optional_arguments": {"title", "description", "due_at", "status"},
    },
    "reminder_cancel": {
        "description": "Cancel a reminder.",
        "function": reminder_cancel,
        "required_arguments": {"reminder_id"},
    },
    "reminder_due": {
        "description": "List due reminders.",
        "function": reminder_due,
        "required_arguments": set(),
    },
    "reminder_deliver": {
        "description": "Mark a reminder delivered.",
        "function": reminder_deliver,
        "required_arguments": {"reminder_id"},
    },
    "daily_briefing": {
        "description": "Build a deterministic daily task and reminder briefing.",
        "function": daily_briefing,
        "required_arguments": set(),
        "optional_arguments": {"date"},
    },
}


def get_available_tools() -> list[dict]:
    """Return descriptions of all registered tools."""

    return [
        {
            "name": name,
            "description": tool["description"],
            "required_arguments": sorted(tool["required_arguments"]),
            "optional_arguments": sorted(
                tool.get("optional_arguments", set())
            ),
        }
        for name, tool in TOOLS.items()
    ]


def execute_tool(tool_name: str, arguments: dict | None = None):
    """Execute an explicitly registered tool."""

    if not isinstance(tool_name, str) or tool_name not in TOOLS:
        raise ValueError(f"Unknown tool: {tool_name}")

    if arguments is None:
        arguments = {}

    if not isinstance(arguments, dict):
        raise ValueError("Tool arguments must be a dictionary.")

    tool = TOOLS[tool_name]
    required = tool["required_arguments"]

    missing = required - arguments.keys()
    allowed = required | tool.get("optional_arguments", set())
    unexpected = arguments.keys() - allowed

    if unexpected:
        raise ValueError(
            f"Unexpected arguments: {', '.join(sorted(unexpected))}"
        )

    if missing:
        raise ValueError(
            f"Missing required arguments: {', '.join(sorted(missing))}"
        )
    return tool["function"](**arguments)
