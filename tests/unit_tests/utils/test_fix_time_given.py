"""Whose due date counts as the time the assignee gave."""

from __future__ import annotations

import unittest
from datetime import datetime
from datetime import timedelta
from datetime import timezone
from types import SimpleNamespace

from jira_telegram_bot.utils.fix_time_given import fix_time_given_at
from jira_telegram_bot.utils.fix_time_given import fix_time_note


def change(hour: int, author: str, *items) -> SimpleNamespace:
    """A changelog entry; the user key is the name in capitals."""
    return SimpleNamespace(
        created=f"2027-01-02T{hour:02}:00:00.000+0330",
        author=SimpleNamespace(name=author, key=author.upper(), displayName="same name"),
        items=[SimpleNamespace(field=field, **{"from": old, "to": new}) for field, old, new in items],
    )


def issue(assignee, *entries) -> SimpleNamespace:
    """An issue with the entries in the order Jira returned them."""
    person = SimpleNamespace(key=assignee) if assignee else None
    return SimpleNamespace(
        fields=SimpleNamespace(assignee=person),
        changelog=SimpleNamespace(histories=list(entries)),
    )


class FixTimeGivenTest(unittest.TestCase):
    def given(self, *args):
        moment = fix_time_given_at(issue(*args), "bot")
        return moment and int(moment[11:13])

    def test_first_time_of_the_bot_or_the_assignee(self):
        due = ("duedate", None, "2027-01-03")
        self.assertEqual(self.given("DEV", change(12, "bot", due), change(10, "bot", due)), 10)
        self.assertEqual(self.given("DEV", change(10, "dev", due)), 10)

    def test_others_and_other_changes_do_not_count(self):
        due = ("duedate", None, "2027-01-03")
        self.assertIsNone(self.given("DEV", change(10, "manager", due)))
        self.assertIsNone(self.given(None, change(10, "manager", due)))
        self.assertIsNone(self.given("DEV", change(10, "dev", ("status", "1", "2"))))
        self.assertIsNone(self.given("DEV", change(10, "dev", ("duedate", "2027-01-03", None))))

    def test_assignee_of_that_moment_counts(self):
        due = ("duedate", None, "2027-01-03")
        handover = change(11, "manager", ("assignee", "FIRST", "SECOND"))
        self.assertEqual(self.given("SECOND", change(10, "first", due), handover), 10)
        self.assertIsNone(self.given("SECOND", change(10, "second", due), handover))
        self.assertIsNone(self.given("SECOND", change(12, "first", due), handover))
        self.assertEqual(self.given("DEV", change(10, "dev", ("assignee", None, "DEV"), due)), 10)

    def test_message_time_in_the_note_of_the_same_update(self):
        due = ("duedate", None, "2027-01-03")
        written_at = datetime(2027, 1, 2, 9, 30, tzinfo=timezone(timedelta(hours=3, minutes=30)))
        note = fix_time_note(written_at)
        cases = (("bot", 12, note, 9), ("dev", 12, note, 12), ("bot", 11, note, 12), ("bot", 12, "h6. Ticket bot: x", 12))
        for author, hour, body, expected in cases:
            with self.subTest(author=author, hour=hour, body=body):
                found = issue("DEV", change(12, "bot", due))
                comment = change(hour, author)
                comment.body = body
                found.fields.comment = SimpleNamespace(comments=[comment])
                moment = fix_time_given_at(found, "bot")
                self.assertEqual(int(moment[11:13]), expected)


if __name__ == "__main__":
    unittest.main()
