from datetime import datetime, timezone

import pytest

from app import memory, reminders, tasks
from app.planning.service import build_daily_briefing, _local_day_bounds
from zoneinfo import ZoneInfo
from app.tools.intent_router import detect_tool_intent


@pytest.fixture
def planning_db(tmp_path, monkeypatch):
    monkeypatch.setenv("IRRU_TIMEZONE", "America/New_York")
    monkeypatch.setattr(memory, "DATABASE_PATH", tmp_path / "planning.db")
    monkeypatch.setattr(tasks, "_now", lambda: "2027-03-08T12:00:00+00:00")
    tasks.initialize_tasks()
    reminders.initialize_reminders()
    return tmp_path


def test_briefing_task_and_reminder_aggregation(planning_db):
    tasks.create_task("Overdue", due_at="2027-03-07T12:00:00+00:00")
    tasks.create_task("Today", due_at="2027-03-08T15:00:00+00:00")
    tasks.create_task("Tomorrow", due_at="2027-03-09T15:00:00+00:00")
    tasks.create_task("No deadline")
    completed = tasks.create_task("Done", due_at="2027-03-08T15:00:00+00:00")
    tasks.complete_task(completed["id"])
    reminders.create_reminder("Today reminder", due_at="2027-03-08T15:00:00+00:00")
    reminders.create_reminder("Upcoming reminder", due_at="2027-03-10T15:00:00+00:00")

    briefing = build_daily_briefing(
        "2027-03-08",
        now=datetime(2027, 3, 8, 12, tzinfo=timezone.utc),
    )
    assert {item["title"] for item in briefing["overdue_tasks"]} == {"Overdue"}
    assert {item["title"] for item in briefing["today_tasks"]} == {"Today"}
    assert "Tomorrow" in {item["title"] for item in briefing["upcoming_tasks"]}
    assert "No deadline" in {item["title"] for item in briefing["tasks_without_deadlines"]}
    assert "Today reminder" in {item["title"] for item in briefing["today_reminders"]}
    assert "Upcoming reminder" in {item["title"] for item in briefing["upcoming_reminders"]}
    assert "Done" in {item["title"] for item in briefing["completed_today"]}


def test_empty_planning_data(planning_db):
    briefing = build_daily_briefing(
        "2027-03-08",
        now=datetime(2027, 3, 8, 12, tzinfo=timezone.utc),
    )
    assert briefing["counts"]["today_tasks"] == 0
    assert briefing["recommended_priorities"] == []


def test_priority_ranking_overdue_and_urgent(planning_db):
    tasks.create_task("Urgent overdue", priority="urgent", due_at="2027-03-07T12:00:00+00:00")
    tasks.create_task("High later", priority="high", due_at="2027-03-10T12:00:00+00:00")
    briefing = build_daily_briefing(
        "2027-03-08",
        now=datetime(2027, 3, 8, 12, tzinfo=timezone.utc),
    )
    assert briefing["recommended_priorities"][0]["task"]["title"] == "Urgent overdue"
    assert "overdue" in briefing["recommended_priorities"][0]["reason"]


def test_dst_boundary(planning_db):
    briefing = build_daily_briefing(
        "2027-03-14",
        now=datetime(2027, 3, 8, 12, tzinfo=timezone.utc),
    )
    assert briefing["timezone"] == "America/New_York"
    assert briefing["local_date"] == "2027-03-14"
    start, end = _local_day_bounds(
        datetime(2027, 3, 14).date(),
        ZoneInfo("America/New_York"),
    )
    assert (end.astimezone(timezone.utc) - start.astimezone(timezone.utc)).total_seconds() == 23 * 3600


def test_invalid_date_and_natural_language(planning_db):
    with pytest.raises(ValueError):
        build_daily_briefing("2026-02-30")
    assert detect_tool_intent("Give me my daily briefing")["tool_name"] == "daily_briefing"
    assert detect_tool_intent("What do I have scheduled for tomorrow")["arguments"]["date"] == "tomorrow"
