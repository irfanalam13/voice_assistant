import os
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


DEFAULT_TIMEZONE = "Asia/Kathmandu"


class DateParseError(ValueError):
    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind


def configured_timezone() -> ZoneInfo:
    name = os.getenv("IRRU_TIMEZONE", DEFAULT_TIMEZONE).strip()
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError as error:
        raise DateParseError(
            "timezone",
            f"Configured timezone '{name}' is invalid.",
        ) from error


def _parse_time(text: str) -> tuple[int, int] | None:
    text = text.strip().lower()
    match = re.fullmatch(
        r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)",
        text,
    )
    if match:
        hour = int(match.group(1))
        minute = int(match.group(2) or 0)
        if hour < 1 or hour > 12 or minute > 59:
            raise DateParseError("invalid", "That time is invalid.")
        hour = hour % 12 + (12 if match.group(3) == "pm" else 0)
        return hour, minute

    match = re.fullmatch(r"(\d{1,2}):(\d{2})", text)
    if match:
        hour, minute = int(match.group(1)), int(match.group(2))
        if hour > 23 or minute > 59:
            raise DateParseError("invalid", "That time is invalid.")
        return hour, minute
    return None


def _split_at(text: str) -> tuple[str, str | None]:
    match = re.search(r"\s+at\s+(.+)$", text.strip(), re.I)
    if not match:
        return text.strip(), None
    return text[:match.start()].strip(), match.group(1).strip()


def parse_natural_datetime(
    text: str,
    *,
    now: datetime | None = None,
    timezone_name: str | None = None,
) -> datetime:
    """Parse supported task deadline phrases into a timezone-aware datetime."""
    if not isinstance(text, str) or not text.strip():
        raise DateParseError("missing", "No date was provided.")

    tz = (
        ZoneInfo(timezone_name)
        if timezone_name
        else configured_timezone()
    )
    if now is None:
        now = datetime.now(tz)
    elif now.tzinfo is None:
        now = now.replace(tzinfo=tz)
    else:
        now = now.astimezone(tz)

    raw = text.strip()
    date_text, time_text = _split_at(raw)
    lower = date_text.lower()

    parsed_time = None
    if time_text is not None:
        if not time_text:
            raise DateParseError("missing", "A time was provided without a value.")
        parsed_time = _parse_time(time_text)
        if parsed_time is None:
            raise DateParseError(
                "unsupported",
                f"The time format '{time_text}' is unsupported.",
            )

    if re.fullmatch(r"today", lower):
        date = now.date()
    elif re.fullmatch(r"tomorrow", lower):
        date = now.date() + timedelta(days=1)
    elif re.fullmatch(r"(?:the )?day after tomorrow", lower):
        date = now.date() + timedelta(days=2)
    else:
        relative = re.fullmatch(r"in (\d+) days?", lower)
        if relative:
            date = now.date() + timedelta(days=int(relative.group(1)))
            if parsed_time is None:
                parsed_time = (now.hour, now.minute)
        else:
            hours = re.fullmatch(r"in (\d+) hours?", lower)
            if hours:
                if time_text is not None:
                    raise DateParseError(
                        "ambiguous",
                        "A relative hour deadline should not also include 'at'.",
                    )
                result = now + timedelta(hours=int(hours.group(1)))
                if result <= now:
                    raise DateParseError("past", "The deadline is in the past.")
                return result

            weekday_match = re.fullmatch(r"(?:next )?(monday|tuesday|wednesday|thursday|friday|saturday|sunday)", lower)
            if weekday_match:
                if "next " not in lower:
                    raise DateParseError(
                        "ambiguous",
                        "Please say 'next Monday' (or another specific weekday) to clarify.",
                    )
                weekday = {
                    "monday": 0,
                    "tuesday": 1,
                    "wednesday": 2,
                    "thursday": 3,
                    "friday": 4,
                    "saturday": 5,
                    "sunday": 6,
                }[weekday_match.group(1)]
                days_ahead = (weekday - now.weekday()) % 7
                if days_ahead == 0:
                    days_ahead = 7
                date = now.date() + timedelta(days=days_ahead)
            else:
                months = {
                    "january": 1, "february": 2, "march": 3, "april": 4,
                    "may": 5, "june": 6, "july": 7, "august": 8,
                    "september": 9, "october": 10, "november": 11,
                    "december": 12,
                }
                month_match = re.fullmatch(
                    r"([a-z]+)\s+(\d{1,2})(?:,\s*|\s+)?(\d{4})?",
                    lower,
                )
                if not month_match or month_match.group(1) not in months:
                    numeric = re.fullmatch(r"(\d{1,2})[/-](\d{1,2})(?:[/-](\d{4}))?", lower)
                    if numeric:
                        raise DateParseError(
                            "ambiguous",
                            "Numeric dates are ambiguous. Use a month name and include the year if needed.",
                        )
                    raise DateParseError(
                        "unsupported",
                        f"The date format '{text}' is unsupported.",
                    )
                month = months[month_match.group(1)]
                day = int(month_match.group(2))
                year = int(month_match.group(3)) if month_match.group(3) else now.year
                explicit_year = month_match.group(3) is not None
                if not explicit_year and month == 2 and day == 29:
                    candidate_year = now.year
                    date = None
                    while candidate_year <= now.year + 400:
                        try:
                            candidate = datetime(candidate_year, month, day).date()
                        except ValueError:
                            candidate_year += 1
                            continue
                        if candidate >= now.date():
                            date = candidate
                            break
                        candidate_year += 1
                    if date is None:
                        raise DateParseError(
                            "invalid",
                            f"Could not find a future valid date for {text}.",
                        )
                else:
                    try:
                        date = datetime(year, month, day).date()
                    except ValueError as error:
                        raise DateParseError(
                            "invalid",
                            f"That calendar date is invalid: {text}.",
                        ) from error
                    if not explicit_year and date < now.date():
                        try:
                            date = datetime(year + 1, month, day).date()
                        except ValueError as error:
                            raise DateParseError(
                                "invalid",
                                f"That calendar date is invalid: {text}.",
                            ) from error

    if parsed_time is None:
        # Date-only deadlines are interpreted as end of local day.
        parsed_time = (23, 59)

    result = datetime(
        date.year,
        date.month,
        date.day,
        parsed_time[0],
        parsed_time[1],
        tzinfo=tz,
    )
    if result <= now:
        raise DateParseError("past", "The deadline is in the past.")
    return result
