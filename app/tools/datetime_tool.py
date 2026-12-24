from datetime import datetime


def get_current_datetime() -> dict:
    """Return the current local date and time."""

    now = datetime.now().astimezone()

    return {
        "date": now.strftime("%Y-%m-%d"),
        "time": now.strftime("%H:%M:%S"),
        "day": now.strftime("%A"),
        "timezone": str(now.tzinfo),
        "iso": now.isoformat(),
    }
