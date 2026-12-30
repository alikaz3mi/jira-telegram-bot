"""Times as the team writes them."""

from __future__ import annotations

import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from jira_telegram_bot.utils.persian_time import find_time
from jira_telegram_bot.utils.persian_time import write_time

TUESDAY = datetime(2026, 12, 29, 11, 40, tzinfo=ZoneInfo("Asia/Tehran"))
FUTURE = {
    "۲ ساعت دیگه": "2026-12-29 13:40",
    "تا نیم ساعت دیگه درست میشه": "2026-12-29 12:10",
    "یکی دو ساعت دیگه": "2026-12-29 13:40",
    "یک ساعت و نیم دیگه": "2026-12-29 13:10",
    "دو تا سه ساعت زمان می‌بره": "2026-12-29 14:40",
    "تا ساعت ۵ درستش می‌کنم": "2026-12-29 17:00",
    "تا ۵ عصر": "2026-12-29 17:00",
    "ساعت پنج و نیم": "2026-12-29 17:30",
    "تا ۱۷:۳۰": "2026-12-29 17:30",
    "تا فردا ظهر": "2026-12-30 12:00",
    "فردا درست میشه": "2026-12-30 18:00",
    "فردا ساعت ۱۰": "2026-12-30 10:00",
    "فردا صبح": "2026-12-30 10:00",
    "پس‌فردا": "2026-12-31 18:00",
    "تا پنج‌شنبه": "2026-12-31 18:00",
    "تا سه‌شنبه": "2027-01-05 18:00",
    "شنبه صبح": "2027-01-02 10:00",
    "یکشنبه": "2027-01-03 18:00",
    "امروز": "2026-12-29 18:00",
    "امشب": "2026-12-29 21:00",
    "تا آخر وقت امروز": "2026-12-29 18:00",
    "۲ روز دیگه": "2026-12-31 18:00",
    "یک هفته دیگه": "2027-01-05 18:00",
    "تا آخر هفته": "2026-12-31 18:00",
    "۱۲ دی": "2027-01-02 18:00",
    "تا ساعت ۱۰": "2026-12-29 22:00",
    "ساعت ۱۰ صبح": "2026-12-30 10:00",
    "۲۰ دقیقه": "2026-12-29 12:00",
    "شنبه هفته بعد انجام میشه": "2027-01-02 18:00",
    "چهارشنبه هفته آینده": "2027-01-06 18:00",
    "سه‌شنبه هفته‌ی بعد ساعت ۱۰": "2027-01-05 10:00",
    "پنج‌شنبه هفته دیگه": "2027-01-07 18:00",
    "هفته بعد": "2027-01-07 18:00",
    "اول هفته بعد": "2027-01-02 18:00",
    "آخر هفته بعد": "2027-01-07 18:00",
    "دو هفته دیگه": "2027-01-12 18:00",
    "بعد از ظهر": "2026-12-29 15:00",
}
NO_TIME = (
    "۲ ساعت پیش درست شد",
    "سلام",
    "نه هنوز",
    "خطای 503 در پنل",
    "دیگه مشکلی نیست",
    "به زودی",
    "دیروز",
    "۳۵ دی",
)


class TestPersianTime(unittest.TestCase):
    def test_future_times(self) -> None:
        for text, expected in FUTURE.items():
            with self.subTest(text):
                found = find_time(text, TUESDAY)
                self.assertEqual(found and found.strftime("%Y-%m-%d %H:%M"), expected)

    def test_next_week_starts_on_saturday(self) -> None:
        saturday = TUESDAY.replace(year=2027, month=1, day=2)
        for text, expected in (("دوشنبه", 4), ("دوشنبه هفته بعد", 11), ("شنبه هفته بعد", 9), ("جمعه هفته بعد", 15)):
            with self.subTest(text):
                self.assertEqual(find_time(text, saturday).day, expected)

    def test_no_future_time(self) -> None:
        for text in NO_TIME:
            with self.subTest(text):
                self.assertIsNone(find_time(text, TUESDAY))

    def test_written_for_people(self) -> None:
        self.assertEqual(write_time(TUESDAY), "سه‌شنبه 8 دی ساعت 11:40")


if __name__ == "__main__":
    unittest.main()
