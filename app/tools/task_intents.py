import re
from datetime import datetime, timedelta, timezone

from app import tasks


PRIORITY_ALIASES = {
    "urgent": "urgent",
    "high": "high",
    "medium": "medium",
    "normal": "medium",
    "low": "low",
}


def _clarification(message: str) -> dict:
    return {
        "tool_name": "task_needs_clarification",
        "arguments": {"message": message},
    }


def _resolve_task(reference: str) -> dict | None:
    reference = reference.strip().lower()
    if not reference:
        return None
    matches = []
    for task in tasks.list_tasks(limit=100):
        title = task["title"].lower()
        if title == reference or reference in title:
            matches.append(task)
    if len(matches) == 1:
        return {"task": matches[0]}
    if len(matches) > 1:
        names = ", ".join(task["title"] for task in matches)
        return {
            "message": (
                f"Which task do you mean? Matches: {names}. "
                "Please include the task title or ID."
            )
        }
    return {
        "message": f"I could not find a task matching '{reference}'."
    }


def _extract_priority(message: str) -> str | None:
    match = re.search(
        r"\b(urgent|high|medium|normal|low)[- ]priority\b",
        message,
        re.I,
    )
    if match:
        return PRIORITY_ALIASES[match.group(1).lower()]
    for priority in ("urgent", "high", "medium", "low"):
        if re.search(rf"\b{priority}\b", message, re.I):
            return priority
    return None


def _parse_due_at(message: str) -> str | None:
    iso_match = re.search(
        r"\b(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2})?"
        r"(?:Z|[+-]\d{2}:\d{2}))\b",
        message,
    )
    if iso_match:
        raw = iso_match.group(1)
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        parsed = datetime.fromisoformat(raw)
        if parsed.tzinfo is None:
            raise ValueError
        return parsed.astimezone(timezone.utc).isoformat()

    normalized = message.lower()
    if re.search(r"\b(today|tomorrow)\b.*\b\d{1,2}(?::\d{2})?"
                    r"\s*(?:am|pm)\b", normalized):
        return None
    if re.search(r"\b(today|tomorrow)\b", normalized):
        return None
    return None


def detect_task_intent(message: str) -> dict | None:
    if not isinstance(message, str) or not message.strip():
        return None
    text = message.strip()
    lower = text.lower()

    if re.search(r"\b(show|list)\b.*\b(completed|done)\b.*\btasks?\b", lower):
        return {"tool_name": "task_list", "arguments": {"status": "completed"}}
    if re.search(r"\b(show|list)\b.*\b(pending|to do|todo)\b.*\btasks?\b", lower):
        return {"tool_name": "task_list", "arguments": {"status": "pending"}}
    if (
        re.search(r"\b(show|list)\b.*\btasks?\b", lower)
        or re.search(r"\bwhat should i work on\b", lower)
    ):
        return {"tool_name": "task_list", "arguments": {}}

    create_match = re.search(
        r"^(?:create|add)(?:\s+a)?(?:\s+(?:urgent|high|medium|normal|low)"
        r"(?:-| )priority)?\s+task(?:\s+to)?\s*(.+)$",
        lower,
    )
    if not create_match:
        create_match = re.search(
            r"^(?:create|add)(?:\s+a)?\s+task(?:\s+to)?\s*(.+)$",
            lower,
        )
    if create_match:
        title = text
        title = re.sub(
            r"^(?:create|add)(?:\s+a)?(?:\s+(?:urgent|high|medium|normal|low)"
            r"(?:-| )priority)?\s+task(?:\s+to)?\s*",
            "",
            title,
            flags=re.I,
        ).strip(" .")
        priority = _extract_priority(text)
        title = re.sub(
            r"\b(?:urgent|high|medium|normal|low)[- ]priority\b",
            "",
            title,
            flags=re.I,
        ).strip(" ,.")

        due_match = re.search(r"\b(?:due|deadline)\s+(.+)$", title, re.I)
        if due_match:
            due_text = due_match.group(1).strip()
            title = title[:due_match.start()].strip(" ,.")
            due_at = _parse_due_at(due_text)
            if due_at is None:
                return _clarification(
                    "What timezone should I use for that deadline?"
                )
        else:
            due_at = None
        if not title:
            return _clarification("What task title should I create?")
        arguments = {"title": title, "priority": priority or "medium"}
        if due_at:
            arguments["due_at"] = due_at
        return {"tool_name": "task_create", "arguments": arguments}

    if re.search(r"\b(?:mark|complete|finish)\b", lower):
        reference = re.sub(
            r"^(?:mark|complete|finish)\b\s*(?:my\s+|task\s*)?",
            "",
            text,
            flags=re.I,
        ).strip(" .")
        reference = re.sub(
            r"\s+(?:as\s+)?(?:completed|done)$",
            "",
            reference,
            flags=re.I,
        ).strip()
    else:
        reference = None
    if reference:
        resolved = _resolve_task(reference)
        if "task" in resolved:
            return {
                "tool_name": "task_complete",
                "arguments": {"task_id": resolved["task"]["id"]},
            }
        return _clarification(resolved.get("message", "Which task do you mean?"))

    delete_match = re.search(
        r"\bdelete\s+(?:task\s+)?(.+)$",
        text,
        re.I,
    )
    if delete_match:
        reference = delete_match.group(1).replace(" confirmed", "").strip()
        resolved = _resolve_task(reference)
        if "task" not in resolved:
            return _clarification(resolved.get("message", "Which task do you mean?"))
        confirmed = bool(re.search(r"\bconfirmed?\b", text, re.I))
        if not confirmed:
            return _clarification(
                "Please confirm deletion explicitly (include 'confirmed')."
            )
        return {
            "tool_name": "task_delete",
            "arguments": {
                "task_id": resolved["task"]["id"],
                "confirmed": True,
            },
        }

    priority_match = re.search(
        r"(?:change|update|set)\b(.+?)\bpriority\b.*",
        lower,
    )
    if priority_match:
        reference = re.sub(
            r"^(?:change|update|set)\s+(?:the\s+)?",
            "",
            text,
            flags=re.I,
        )
        reference = re.sub(
            r"\s+priority\s+to\s+.*$", "", reference, flags=re.I
        ).strip()
        priority = _extract_priority(text)
        resolved = _resolve_task(reference)
        if "task" not in resolved:
            return _clarification(resolved.get("message", "Which task do you mean?"))
        if priority is None:
            return _clarification("What priority should I set?")
        return {
            "tool_name": "task_update",
            "arguments": {
                "task_id": resolved["task"]["id"],
                "priority": priority,
            },
        }

    return None
