"""Adapters for the existing SQLite task CRUD functions."""

from app import tasks


def task_create(
    title: str,
    description: str = "",
    priority: str = "medium",
    due_at: str | None = None,
) -> dict:
    return tasks.create_task(
        title=title,
        description=description,
        priority=priority,
        due_at=due_at,
    )


def task_list(status: str | None = None, priority: str | None = None) -> list[dict]:
    return tasks.list_tasks(status=status, priority=priority)


def task_get(task_id: int) -> dict | None:
    return tasks.get_task(task_id)


def task_update(
    task_id: int,
    title: str | None = None,
    description: str | None = None,
    priority: str | None = None,
    due_at=tasks._UNSET,
    status: str | None = None,
) -> dict | None:
    kwargs = {}
    if title is not None:
        kwargs["title"] = title
    if description is not None:
        kwargs["description"] = description
    if priority is not None:
        kwargs["priority"] = priority
    if due_at is not tasks._UNSET:
        kwargs["due_at"] = due_at
    if status is not None:
        kwargs["status"] = status
    return tasks.update_task(task_id, **kwargs)


def task_complete(task_id: int) -> dict | None:
    return tasks.complete_task(task_id)


def task_delete(task_id: int, confirmed: bool = False) -> dict:
    if confirmed is not True:
        raise ValueError(
            "Task deletion requires explicit confirmation."
        )
    deleted = tasks.delete_task(task_id)
    if not deleted:
        raise ValueError("Task not found.")
    return {"deleted": True, "task_id": task_id}
