import os
import re
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app import reminders, tasks


DEFAULT_TIMEZONE = "Asia/Kathmandu"


def configured_timezone() -> ZoneInfo:
    name = os.getenv("IRRU_TIMEZONE", DEFAULT_TIMEZONE).strip()
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError as error:
        raise ValueError(f"Configured timezone '{name}' is invalid.") from error


def _parse_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("Stored timestamps must be timezone-aware.")
    return parsed.astimezone(timezone.utc)


def _local_day_bounds(day, tz: ZoneInfo):
    start = datetime.combine(day, time.min, tzinfo=tz)
    end = start + timedelta(days=1)
    return start, end


def _resolve_day(date_value, now: datetime, tz: ZoneInfo):
    if date_value is None:
        if now.tzinfo is None:
            now = now.replace(tzinfo=tz)
        return now.astimezone(tz).date()
    if isinstance(date_value, str):
        if date_value.lower() == "tomorrow":
            base = now.astimezone(tz) if now.tzinfo else now.replace(tzinfo=tz)
            return base.date() + timedelta(days=1)
        if date_value.lower() == "today":
            base = now.astimezone(tz) if now.tzinfo else now.replace(tzinfo=tz)
            return base.date()
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date_value):
            raise ValueError("Date must use YYYY-MM-DD format.")
        try:
            return datetime.strptime(date_value, "%Y-%m-%d").date()
        except ValueError as error:
            raise ValueError("Date must use YYYY-MM-DD format.") from error
    raise ValueError("Date must use YYYY-MM-DD format.")


def rank_tasks(
    task_records: list[dict],
    day,
    tz: ZoneInfo,
    *,
    now: datetime,
) -> list[dict]:
    today_start, today_end = _local_day_bounds(day, tz)
    now_utc = now.astimezone(timezone.utc)
    selected_is_today = day == now.astimezone(tz).date()
    overdue_cutoff_utc = (
        now_utc
        if selected_is_today
        else today_start.astimezone(timezone.utc)
    )
    ranked = []
    for task in task_records:
        if task["status"] in {"completed", "cancelled"}:
            continue
        priority = {"low": 100, "medium": 200, "high": 400, "urgent": 600}[task["priority"]]
        if not task.get("due_at"):
            if task["status"] == "in_progress":
                priority += 25
            reasons = ["no deadline"]
            if task["priority"] in {"urgent", "high"}:
                reasons.append(f"{task['priority']} priority")
            if task["status"] == "in_progress":
                reasons.append("already in progress")
            ranked.append({
                "task": task,
                "score": priority,
                "reason": ", ".join(reasons),
            })
            continue
        due = _parse_utc(task["due_at"]).astimezone(tz)
        overdue = due.astimezone(timezone.utc) < overdue_cutoff_utc
        if overdue:
            priority += 300
        elif today_start <= due < today_end:
            priority += 200
        else:
            days = (due.date() - day).days
            priority += max(0, 100 - days * 10)
        if task["status"] == "in_progress":
            priority += 25
        reasons = []
        if overdue:
            reasons.append("overdue")
        elif today_start <= due < today_end:
            reasons.append("due today")
        else:
            reasons.append(f"due in {(due.date() - day).days} days")
        if task["priority"] in {"urgent", "high"}:
            reasons.append(f"{task['priority']} priority")
        if task["status"] == "in_progress":
            reasons.append("already in progress")
        ranked.append({
            "task": task,
            "score": priority,
            "reason": ", ".join(reasons),
        })
    ranked.sort(key=lambda item: (-item["score"], item["task"].get("due_at") or "", item["task"]["id"]))
    return ranked


def build_daily_briefing(
    date_value=None,
    *,
    now: datetime | None = None,
) -> dict:
    tz = configured_timezone()
    if now is None:
        now = datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    day = _resolve_day(date_value, now, tz)
    day_start, day_end = _local_day_bounds(day, tz)
    start_utc = day_start.astimezone(timezone.utc)
    end_utc = day_end.astimezone(timezone.utc)
    week_end = (day_end + timedelta(days=7)).astimezone(timezone.utc)

    task_records = tasks.list_all_tasks()
    reminder_records = reminders.list_reminders()

    overdue_tasks = []
    today_tasks = []
    upcoming_tasks = []
    no_deadline_tasks = []
    completed_today = []

    for task in task_records:
        if task["status"] == "completed":
            if task.get("completed_at"):
                try:
                    if _parse_utc(task["completed_at"]).astimezone(tz).date() == day:
                        completed_today.append(task)
                except ValueError:
                    pass
            continue
        if task["status"] == "cancelled":
            continue
        if not task.get("due_at"):
            no_deadline_tasks.append(task)
            continue
        due_utc = _parse_utc(task["due_at"])
        overdue_cutoff_utc = (
            now.astimezone(timezone.utc)
            if day == now.astimezone(tz).date()
            else start_utc
        )
        if due_utc < overdue_cutoff_utc:
            overdue_tasks.append(task)
        elif start_utc <= due_utc < end_utc:
            today_tasks.append(task)
        elif end_utc <= due_utc < week_end:
            upcoming_tasks.append(task)

    today_reminders = []
    upcoming_reminders = []
    for reminder in reminder_records:
        if reminder["status"] != "pending":
            continue
        due_utc = _parse_utc(reminder["due_at"])
        if start_utc <= due_utc < end_utc:
            today_reminders.append(reminder)
        elif end_utc <= due_utc < week_end:
            upcoming_reminders.append(reminder)

    ranked = rank_tasks(task_records, day, tz, now=now)
    recommendations = [
        {
            "task": item["task"],
            "score": item["score"],
            "reason": item["reason"],
        }
        for item in ranked[:5]
    ]

    return {
        "local_date": day.isoformat(),
        "timezone": str(tz),
        "overdue_tasks": overdue_tasks,
        "today_tasks": today_tasks,
        "upcoming_tasks": upcoming_tasks,
        "tasks_without_deadlines": no_deadline_tasks,
        "completed_today": completed_today,
        "today_reminders": today_reminders,
        "upcoming_reminders": upcoming_reminders,
        "recommended_priorities": recommendations,
        "counts": {
            "overdue_tasks": len(overdue_tasks),
            "today_tasks": len(today_tasks),
            "upcoming_tasks": len(upcoming_tasks),
            "tasks_without_deadlines": len(no_deadline_tasks),
            "completed_today": len(completed_today),
            "today_reminders": len(today_reminders),
            "upcoming_reminders": len(upcoming_reminders),
        },
    }
