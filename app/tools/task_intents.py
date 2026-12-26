import re
from datetime import datetime, timedelta, timezone

from app import tasks
from app.tools.date_parser import DateParseError, parse_natural_datetime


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
    tasks_found = tasks.list_tasks(limit=100)
    exact = [task for task in tasks_found if task["title"].lower() == reference]
    if len(exact) == 1:
        return {"task": exact[0]}

    matches = []
    for task in tasks_found:
        title = task["title"].lower()
        if reference in title:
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
    """Parse a deadline or raise a clarification for user-facing errors."""
    iso_candidate = re.fullmatch(
        r"\d{4}-\d{2}-\d{2}[Tt ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?"
        r"(?:Z|z|[+-]\d{2}(?::?\d{2})?)",
        message.strip(),
    )
    looks_like_iso = bool(re.match(r"^\d{4}-\d{2}-\d{2}[Tt ]", message.strip()))
    if iso_candidate or looks_like_iso:
        raw = message.strip()
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        elif raw.endswith("z"):
            raw = raw[:-1] + "+00:00"
        try:
            parsed = datetime.fromisoformat(raw)
            offset = parsed.utcoffset() if parsed.tzinfo is not None else None
        except (TypeError, ValueError, OverflowError) as error:
            raise DateParseError(
                "invalid",
                f"The ISO datetime '{message.strip()}' is invalid.",
            ) from error
        if parsed.tzinfo is None or offset is None:
            raise DateParseError(
                "missing",
                "The ISO deadline must include a valid timezone offset.",
            )
        return parsed.astimezone(timezone.utc).isoformat()

    parsed = parse_natural_datetime(message)
    return parsed.astimezone(timezone.utc).isoformat()


def detect_task_intent(message: str) -> dict | None:
    if not isinstance(message, str) or not message.strip():
        return None
    text = message.strip()
    lower = text.lower()

    if re.search(r"\b(show|list)\b.*\b(completed|done)\b.*\btasks?\b", lower):
        return {"tool_name": "task_list", "arguments": {"status": "completed"}}
    if re.search(r"\b(show|list)\b.*\b(pending|to do|todo)\b.*\btasks?\b", lower):
        return {"tool_name": "task_list", "arguments": {"status": "pending"}}
    priority_filter = re.search(
        r"\b(show|list)\b.*\b(urgent|high|medium|low)\b.*\btasks?\b",
        lower,
    )
    if priority_filter:
        return {
            "tool_name": "task_list",
            "arguments": {"priority": PRIORITY_ALIASES[priority_filter.group(2)]},
        }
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
            try:
                due_at = _parse_due_at(due_text)
            except DateParseError as error:
                return _clarification(str(error))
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
        r"^(?:change|update|set)\b.*\bpriority\b(?:\s+of)?\s+(.+?)"
        r"\s+to\s+(urgent|high|medium|normal|low)\b",
        text,
        re.I,
    )
    if priority_match:
        reference = re.sub(r"^(?:my\s+)", "", priority_match.group(1), flags=re.I).strip()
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

    deadline_match = re.search(
        r"^(?:move|change|update|set)\s+(?:my\s+)?(.+?)\s+"
        r"(?:deadline|due(?: date)?)\s+to\s+(.+)$",
        text,
        re.I,
    )
    if deadline_match:
        reference = re.sub(r"^(?:my\s+)", "", deadline_match.group(1), flags=re.I).strip()
        reference = re.sub(r"\s+(?:deadline|due(?: date)?)$", "", reference, flags=re.I).strip()
        resolved = _resolve_task(reference)
        if "task" not in resolved:
            return _clarification(resolved.get("message", "Which task do you mean?"))
        deadline_text = deadline_match.group(2).strip()
        if re.fullmatch(
            r"(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)",
            deadline_text,
            re.I,
        ):
            deadline_text = "next " + deadline_text
        try:
            due_at = _parse_due_at(deadline_text)
        except DateParseError as error:
            return _clarification(str(error))
        return {
            "tool_name": "task_update",
            "arguments": {"task_id": resolved["task"]["id"], "due_at": due_at},
        }

    rename_match = re.search(
        r"^rename\s+(?:my\s+)?(.+?)\s+to\s+(.+)$",
        text,
        re.I,
    )
    if rename_match:
        reference = rename_match.group(1).strip()
        reference = re.sub(r"\s+task$", "", reference, flags=re.I).strip()
        resolved = _resolve_task(reference)
        if "task" not in resolved:
            return _clarification(resolved.get("message", "Which task do you mean?"))
        new_title = rename_match.group(2).strip(" .")
        if not new_title:
            return _clarification("What new task title should I use?")
        return {
            "tool_name": "task_update",
            "arguments": {"task_id": resolved["task"]["id"], "title": new_title},
        }

    rename_missing = re.match(r"^rename\s+(?:my\s+)?(.+?)\s*$", text, re.I)
    if rename_missing:
        return _clarification("What should I rename the task to?")

    return None
