from app.tools.calculator import calculate
from app.tools.datetime_tool import get_current_datetime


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
}


def get_available_tools() -> list[dict]:
    """Return descriptions of all registered tools."""

    return [
        {
            "name": name,
            "description": tool["description"],
            "required_arguments": sorted(tool["required_arguments"]),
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
    unexpected = arguments.keys() - required

    if unexpected:
        raise ValueError(
            f"Unexpected arguments: {', '.join(sorted(unexpected))}"
        )

    if missing:
        raise ValueError(
            f"Missing required arguments: {', '.join(sorted(missing))}"
        )
    return tool["function"](**arguments)
