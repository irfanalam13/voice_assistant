from app import reminders


def reminder_create(title: str, description: str = "", due_at=None) -> dict:
    return reminders.create_reminder(title, description, due_at)


def reminder_list(status: str | None = None) -> list[dict]:
    return reminders.list_reminders(status=status)


def reminder_get(reminder_id: int) -> dict | None:
    return reminders.get_reminder(reminder_id)


def reminder_update(
    reminder_id: int,
    title: str | None = None,
    description: str | None = None,
    due_at=reminders._UNSET,
    status: str | None = None,
) -> dict | None:
    kwargs = {}
    if title is not None:
        kwargs["title"] = title
    if description is not None:
        kwargs["description"] = description
    if due_at is not reminders._UNSET:
        kwargs["due_at"] = due_at
    if status is not None:
        kwargs["status"] = status
    return reminders.update_reminder(reminder_id, **kwargs)


def reminder_cancel(reminder_id: int) -> dict | None:
    return reminders.cancel_reminder(reminder_id)


def reminder_due() -> list[dict]:
    return reminders.due_reminders()


def reminder_deliver(reminder_id: int) -> dict | None:
    return reminders.claim_delivered(reminder_id)
