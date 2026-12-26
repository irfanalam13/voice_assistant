import re
from datetime import datetime, timezone

from app import reminders
from app.tools.date_parser import DateParseError, parse_natural_datetime


def _clarification(message: str) -> dict:
    return {"tool_name": "reminder_needs_clarification", "arguments": {"message": message}}


def _parse_due(text: str) -> str:
    text = text.strip()
    looks_iso = bool(re.match(r"^\d{4}-\d{2}-\d{2}[Tt ]", text))
    if looks_iso:
        raw = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
        try:
            parsed = datetime.fromisoformat(raw)
        except (TypeError, ValueError, OverflowError) as error:
            raise DateParseError("invalid", f"The ISO datetime '{text}' is invalid.") from error
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise DateParseError("missing", "The ISO reminder must include a timezone offset.")
        return parsed.astimezone(timezone.utc).isoformat()
    parsed = parse_natural_datetime(text)
    return parsed.astimezone(timezone.utc).isoformat()


def _resolve_reminder(reference: str) -> dict:
    reference = reference.strip().lower()
    found = reminders.list_reminders()
    exact = [item for item in found if item["title"].lower() == reference]
    if len(exact) == 1:
        return {"reminder": exact[0]}
    matches = [item for item in found if reference in item["title"].lower()]
    if len(matches) == 1:
        return {"reminder": matches[0]}
    if len(matches) > 1:
        return {"message": "Which reminder do you mean? Matches: " + ", ".join(item["title"] for item in matches)}
    return {"message": f"I could not find a reminder matching '{reference}'."}


def detect_reminder_intent(message: str) -> dict | None:
    if not isinstance(message, str) or not message.strip():
        return None
    text = message.strip()
    lower = text.lower()

    if re.search(r"\b(show|list)\b.*\breminders?\b", lower):
        return {"tool_name": "reminder_list", "arguments": {}}

    cancel_match = re.search(r"^cancel\s+(?:my\s+)?(.+?)(?:\s+reminder)?$", text, re.I)
    if cancel_match and "reminder" in lower:
        reference = cancel_match.group(1).strip()
        resolved = _resolve_reminder(reference)
        if "reminder" not in resolved:
            return _clarification(resolved.get("message", "Which reminder do you mean?"))
        return {"tool_name": "reminder_cancel", "arguments": {"reminder_id": resolved["reminder"]["id"]}}

    change_match = re.match(
        r"^(?:change|update|move)\s+(?:my\s+)?(.+?)\s+reminder\s+to\s+(.+)$",
        text,
        re.I,
    )
    if change_match:
        resolved = _resolve_reminder(change_match.group(1).strip())
        if "reminder" not in resolved:
            return _clarification(resolved.get("message", "Which reminder do you mean?"))
        due_text = change_match.group(2).strip()
        try:
            due_at = _parse_due(due_text)
        except DateParseError as error:
            return _clarification(str(error))
        return {
            "tool_name": "reminder_update",
            "arguments": {"reminder_id": resolved["reminder"]["id"], "due_at": due_at},
        }

    remind_before = re.match(r"^remind me\s+(.+?)\s+to\s+(.+)$", text, re.I)
    if remind_before:
        due_candidate = remind_before.group(1).strip()
        title = remind_before.group(2).strip(" .")
        try:
            due_at = _parse_due(due_candidate)
        except DateParseError:
            due_candidate = None
        if due_candidate is not None:
            if not title:
                return _clarification("What should the reminder be for?")
            return {
                "tool_name": "reminder_create",
                "arguments": {"title": title, "due_at": due_at},
            }

    create_match = re.match(r"^(?:remind me to|set (?:a )?reminder to)\s*(.+)$", text, re.I)
    if create_match:
        body = create_match.group(1).strip()
        due_patterns = [
            r"\b(?:tomorrow|today|day after tomorrow)\b.*$",
            r"\bin\s+\d+\s+(?:days?|hours?)\b.*$",
            r"\bnext\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b.*$",
            r"\b(?:january|february|march|april|may|june|july|august|september|october|november|december)\s+\d{1,2}(?:,\s*\d{4})?(?:\s+at\s+.+)?$",
        ]
        due_match = None
        for pattern in due_patterns:
            match = re.search(pattern, body, re.I)
            if match:
                due_match = match
                break
        if due_match is None:
            return _clarification("What date or time should this reminder use?")
        title = body[:due_match.start()].strip(" ,.")
        due_text = due_match.group(0).strip()
        if not title:
            return _clarification("What should the reminder be for?")
        try:
            due_at = _parse_due(due_text)
        except DateParseError as error:
            return _clarification(str(error))
        return {
            "tool_name": "reminder_create",
            "arguments": {"title": title, "due_at": due_at},
        }

    return None
