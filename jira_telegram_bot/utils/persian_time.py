"""Reads a moment out of Persian text such as «تا فردا ظهر» or «۲ ساعت دیگه».

Only arithmetic: whether the writer promises anything for that moment is a
different question.
"""

from __future__ import annotations

import re
from datetime import datetime
from datetime import timedelta
from typing import Optional
from typing import Tuple

import jdatetime

DAY_END_HOUR = 18
MAX_DAYS_AHEAD = 60
MONTHS = (
    "فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
    "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند",
)  # fmt: skip
WEEKDAY_NAMES = ("دوشنبه", "سه‌شنبه", "چهارشنبه", "پنجشنبه", "جمعه", "شنبه", "یکشنبه")

_LETTERS = str.maketrans("يىكآأ۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩\u200c", "ییکاا01234567890123456789 ")
_WORDS = {
    "نیم": 0.5, "یک": 1, "یه": 1, "یکی": 1, "دو": 2, "سه": 3, "چهار": 4, "چار": 4, "پنج": 5,
    "شش": 6, "شیش": 6, "هفت": 7, "هشت": 8, "نه": 9, "ده": 10, "یازده": 11, "دوازده": 12,
}  # fmt: skip
_NUMBER = rf"(?:\d{{1,3}}|{'|'.join(sorted(_WORDS, key=len, reverse=True))})"
_PART = r"صبح|بعد ?از ?ظهر|ظهر|عصر|غروب|شب"
_PART_HOURS = {"صبح": 10, "ظهر": 12, "بعدازظهر": 15, "عصر": 17, "غروب": 18, "شب": 21}
_WEEKDAYS = {"": 5, "یک": 6, "دو": 0, "سه": 1, "چهار": 2, "پنج": 3}

_DURATION = re.compile(
    rf"(?<!\w)(?:{_NUMBER}(?: ?(?:تا|الی|-) ?| ))?({_NUMBER}) ?(دقیقه|ساعت|روز|هفته)(?!\w)( و نیم)?"
    r"(?P<later> ?(?:ی )?(?:دیگه|دیگر|بعد|اینده))?(?! ?(?:پیش|قبل|گذشته))",
)
_CLOCK = re.compile(
    rf"(?<!\w)(?:ساعت ({_NUMBER})(?!\w)(?::(\d{{2}}))?( و نیم)?(?: ({_PART}))?"
    rf"|(\d{{1,2}}):(\d{{2}})(?: ({_PART}))?|({_NUMBER}) ({_PART}))(?!\w)",
)
_WEEKDAY = re.compile(r"(?<!\w)(?:(یک|دو|سه|چهار|پنج) ?)?شنبه(?!\w)|(?<!\w)جمعه(?!\w)")
_DATE = re.compile(rf"(?<!\w)(\d{{1,2}}) ?({'|'.join(m.translate(_LETTERS) for m in MONTHS)})(?!\w)")
_DAY = re.compile(r"(?<!\w)(پس ?فردا|فردا|امروز|امشب|اخر هفته|اول هفته)(?!\w)")
_NEXT_WEEK = re.compile(r"(?<!\w)هفته ?(?:ی )?(?:بعد|بعدی|اینده|دیگه|دیگر)(?!\w)")
_DAY_PART = re.compile(rf"(?<!\w)({_PART}|اخر وقت|پایان روز|اخر روز)(?!\w)")


def find_time(text: str, now: datetime) -> Optional[datetime]:
    """Find the future moment a text names.

    Args:
        text: Persian text.
        now: When it was written, in the writer's timezone.

    Returns:
        The moment, or None when the text names none, or one that has passed
        or lies more than two months ahead. A day without an hour means the
        end of the working day.
    """
    text = " ".join(text.translate(_LETTERS).lower().split())
    duration = _DURATION.search(text)
    if duration and duration["later"]:
        found = _after(duration, now)
    else:
        found = _on_day(text, now) or (_after(duration, now) if duration else None)
    if found is None or not now < found <= now + timedelta(days=MAX_DAYS_AHEAD):
        return None
    return found


def write_time(moment: datetime) -> str:
    """Write a moment for people.

    Args:
        moment: The moment, in the reader's timezone.

    Returns:
        Weekday, Jalali day and month, and the hour.
    """
    day = jdatetime.date.fromgregorian(date=moment.date())
    return f"{WEEKDAY_NAMES[moment.weekday()]} {day.day} {MONTHS[day.month - 1]} ساعت {moment:%H:%M}"


def write_day(moment: datetime) -> str:
    """Write a day for people.

    Args:
        moment: The moment, in the reader's timezone.

    Returns:
        Jalali day and month.
    """
    day = jdatetime.date.fromgregorian(date=moment.date())
    return f"{day.day} {MONTHS[day.month - 1]}"


def _number(word: str) -> float:
    """Read a digit string or a number word."""
    return float(word) if word.isdigit() else _WORDS[word]


def _after(match: re.Match, now: datetime) -> datetime:
    """Add a duration; days and weeks end with the working day."""
    amount = _number(match[1]) + (0.5 if match[3] else 0)
    if match[2] in ("دقیقه", "ساعت"):
        return now + timedelta(minutes=amount * (60 if match[2] == "ساعت" else 1))
    return _at(now + timedelta(days=amount * (7 if match[2] == "هفته" else 1)), DAY_END_HOUR)


def _on_day(text: str, now: datetime) -> Optional[datetime]:
    """Combine a named day with a named hour; either may be missing."""
    day = _day(text, now)
    hour = _hour(text)
    if day is None and hour is None:
        return None
    base = day or now
    if hour is None:
        end = _at(base, DAY_END_HOUR)
        return end if end > now else _at(base, _PART_HOURS["شب"])
    clock, minute, certain = hour
    moment = _at(base, clock, minute)
    if not certain and clock < 12 and (clock < 8 or moment <= now):
        moment += timedelta(hours=12)
    if moment <= now and day is None:
        moment = _at(now + timedelta(days=1), clock, minute)
    return moment


def _day(text: str, now: datetime) -> Optional[datetime]:
    """Find the named day."""
    date = _DATE.search(text)
    if date:
        month = [name.translate(_LETTERS) for name in MONTHS].index(date[2]) + 1
        today = jdatetime.date.fromgregorian(date=now.date())
        year = today.year + (1 if month < today.month else 0)
        try:
            day = jdatetime.date(year, month, int(date[1])).togregorian()
        except ValueError:
            return None
        return now.replace(year=day.year, month=day.month, day=day.day)
    named = _DAY.search(text)
    if named and "هفته" not in named[1]:
        return now + timedelta(days={"فردا": 1, "پسفردا": 2}.get(named[1].replace(" ", ""), 0))
    weekday = _WEEKDAY.search(text)
    next_week = _NEXT_WEEK.search(text)
    if not weekday and not named and not next_week:
        return None
    if weekday:
        target = 4 if weekday[0] == "جمعه" else _WEEKDAYS[weekday[1] or ""]
    else:
        target = 5 if named and named[1] == "اول هفته" else 3
    if next_week:
        return now + timedelta(days=7 - _day_of_week(now.weekday()) + _day_of_week(target))
    return now + timedelta(days=(target - now.weekday()) % 7 or (0 if named else 7))


def _day_of_week(weekday: int) -> int:
    """Count a weekday from Saturday, where the week starts here."""
    return (weekday + 2) % 7


def _hour(text: str) -> Optional[Tuple[int, int, bool]]:
    """Find the named hour, and whether morning or evening is settled."""
    clock = _CLOCK.search(text)
    if clock:
        hour = int(_number(clock[1] or clock[5] or clock[8]))
        minute = int(clock[2] or clock[6] or (30 if clock[3] else 0))
        part = (clock[4] or clock[7] or clock[9] or "").replace(" ", "")
        if hour > 23 or minute > 59:
            return None
        if part and part != "صبح" and hour < 12 and not (part == "ظهر" and hour > 9):
            hour += 12
        return hour, minute, bool(part) or hour >= 12
    if "امشب" in text:
        return _PART_HOURS["شب"], 0, True
    part = _DAY_PART.search(text)
    return (_PART_HOURS.get(part[1].replace(" ", ""), DAY_END_HOUR), 0, True) if part else None


def _at(day: datetime, hour: int, minute: int = 0) -> datetime:
    """Return an hour of a day."""
    return day.replace(hour=hour, minute=minute, second=0, microsecond=0)
