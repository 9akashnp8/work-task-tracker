"""Dates and timezones shared by the worklog commands."""

import os
import re
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from worklog.errors import UsageError


def resolve_tz(tz_name):
    if tz_name in ("", "local"):
        return None
    try:
        return ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, ValueError):
        raise UsageError(f"unknown timezone: {tz_name}")


def now_utc():
    """The current time. WORKLOG_NOW (ISO 8601 with an offset) overrides the clock, for tests."""
    override = os.environ.get("WORKLOG_NOW")
    if not override:
        return datetime.now(timezone.utc)
    try:
        moment = datetime.fromisoformat(override)
    except ValueError:
        moment = None
    if moment is None or moment.tzinfo is None:
        raise UsageError(f"WORKLOG_NOW must be ISO 8601 with an offset, got: {override}")
    return moment


def parse_day(text):
    """A date from exactly YYYY-MM-DD (fromisoformat alone also takes 20261216 and 2026-W51-3)."""
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            return date.fromisoformat(text)
    except ValueError:
        pass
    raise UsageError(f"--date must be YYYY-MM-DD, got: {text}")


def today(tz_name):
    """Today's date in tz_name ('local' for this machine's timezone)."""
    return now_utc().astimezone(resolve_tz(tz_name)).date()


def iso_week(day):
    """The ISO week holding `day`, as YYYY-Www. The year is the ISO year, so 2027-01-01 is 2026-W53."""
    year, week, _ = day.isocalendar()
    return f"{year}-W{week:02d}"


def day_bounds(day, tz_name):
    """The start and end of calendar day `day` in tz_name, as UTC datetimes [start, end)."""
    tz = resolve_tz(tz_name)
    start = datetime.combine(day, time.min)
    end = start + timedelta(days=1)
    if tz is None:
        return start.astimezone().astimezone(timezone.utc), end.astimezone().astimezone(timezone.utc)
    return start.replace(tzinfo=tz).astimezone(timezone.utc), end.replace(tzinfo=tz).astimezone(timezone.utc)
