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


TOOLS = {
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
