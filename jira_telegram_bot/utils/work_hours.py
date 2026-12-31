"""Counts working hours between two moments."""

from __future__ import annotations

from datetime import date
from datetime import datetime
from datetime import time
from datetime import timedelta
from datetime import tzinfo
from typing import Collection

FRIDAY = 4


def work_hours(
    start: datetime,
    end: datetime,
    zone: tzinfo,
    start_hour: int = 9,
    end_hour: int = 18,
    holidays: Collection[date] = (),
) -> float:
    """Count the working hours between two moments.

    Args:
        start: First moment, with a timezone.
        end: Last moment, with a timezone.
        zone: Timezone of the working day.
        start_hour: First working hour.
        end_hour: End of the working day.
        holidays: Days off besides Fridays.

    Returns:
        The hours; 0 when the end is not after the start.
    """
    first, last = start.astimezone(zone), end.astimezone(zone)
    total = timedelta()
    day = first.date()
    while day <= last.date():
        if day.weekday() != FRIDAY and day not in holidays:
            opens = datetime.combine(day, time(start_hour), zone)
            closes = datetime.combine(day, time(end_hour), zone)
            total += max(timedelta(), min(last, closes) - max(first, opens))
        day += timedelta(days=1)
    return total.total_seconds() / 3600
