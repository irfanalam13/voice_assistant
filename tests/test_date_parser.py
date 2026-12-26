from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.tools.date_parser import DateParseError, parse_natural_datetime


NOW = datetime(2026, 12, 26, 10, 0, tzinfo=ZoneInfo("Asia/Kathmandu"))


@pytest.mark.parametrize(
    ("phrase", "expected"),
    [
        ("today", datetime(2026, 12, 26, 23, 59, tzinfo=ZoneInfo("Asia/Kathmandu"))),
        ("tomorrow", datetime(2026, 12, 27, 23, 59, tzinfo=ZoneInfo("Asia/Kathmandu"))),
        ("day after tomorrow", datetime(2026, 12, 28, 23, 59, tzinfo=ZoneInfo("Asia/Kathmandu"))),
        ("in 2 days", datetime(2026, 12, 28, 10, 0, tzinfo=ZoneInfo("Asia/Kathmandu"))),
        ("in 3 hours", datetime(2026, 12, 26, 13, 0, tzinfo=ZoneInfo("Asia/Kathmandu"))),
    ],
)
def test_relative_dates(phrase, expected):
    assert parse_natural_datetime(phrase, now=NOW) == expected


@pytest.mark.parametrize(
    ("phrase", "expected"),
    [
        ("January 10", datetime(2027, 1, 10, 23, 59, tzinfo=ZoneInfo("Asia/Kathmandu"))),
        ("December 26, 2027", datetime(2027, 12, 26, 23, 59, tzinfo=ZoneInfo("Asia/Kathmandu"))),
        ("Tomorrow at 5 PM", datetime(2026, 12, 27, 17, 0, tzinfo=ZoneInfo("Asia/Kathmandu"))),
        ("Tomorrow at 17:30", datetime(2026, 12, 27, 17, 30, tzinfo=ZoneInfo("Asia/Kathmandu"))),
    ],
)
def test_absolute_and_timed_dates(phrase, expected):
    assert parse_natural_datetime(phrase, now=NOW) == expected


def test_timezone_conversion_is_aware():
    parsed = parse_natural_datetime("Tomorrow at 17:30", now=NOW)
    assert parsed.astimezone(ZoneInfo("UTC")).isoformat() == "2026-12-27T11:45:00+00:00"


@pytest.mark.parametrize("phrase", ["February 30", "next somedate"])
def test_invalid_or_unsupported_dates(phrase):
    with pytest.raises(DateParseError):
        parse_natural_datetime(phrase, now=NOW)


def test_numeric_date_is_ambiguous():
    with pytest.raises(DateParseError, match="ambiguous"):
        parse_natural_datetime("10/12/2027", now=NOW)


def test_bare_weekday_is_ambiguous():
    with pytest.raises(DateParseError, match="next Monday"):
        parse_natural_datetime("Monday", now=NOW)


def test_past_deadline():
    with pytest.raises(DateParseError, match="past"):
        parse_natural_datetime("December 26, 2025", now=NOW)


def test_no_year_february_29_resolves_to_next_leap_day():
    parsed = parse_natural_datetime("February 29", now=NOW)
    assert parsed.date().isoformat() == "2028-02-29"


@pytest.mark.parametrize("phrase", ["February 29, 2027", "February 29 2027"])
def test_explicit_non_leap_february_29_is_invalid(phrase):
    with pytest.raises(DateParseError, match="invalid"):
        parse_natural_datetime(phrase, now=NOW)


def test_explicit_leap_february_29_is_valid():
    parsed = parse_natural_datetime("February 29, 2028", now=NOW)
    assert parsed.date().isoformat() == "2028-02-29"


def test_no_year_past_date_moves_to_next_year():
    parsed = parse_natural_datetime("December 25", now=NOW)
    assert parsed.date().isoformat() == "2027-12-25"


def test_in_one_day():
    parsed = parse_natural_datetime("in 1 day", now=NOW)
    assert parsed == datetime(2026, 12, 27, 10, 0, tzinfo=ZoneInfo("Asia/Kathmandu"))


@pytest.mark.parametrize("phrase", ["in 0 days", "in 0 hours"])
def test_zero_relative_deadline_is_rejected(phrase):
    with pytest.raises(DateParseError, match="past"):
        parse_natural_datetime(phrase, now=NOW)
