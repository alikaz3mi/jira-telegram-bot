"""Who is behind a status change the ticket bot made."""

from __future__ import annotations

import unittest
from types import SimpleNamespace

from jira_telegram_bot.utils.status_actor import status_actor


def at(second: int, author: str, body: str = "") -> SimpleNamespace:
    """A comment or changelog entry, seconds after ten."""
    return SimpleNamespace(
        created=f"2027-01-02T10:{second // 60:02}:{second % 60:02}.000+0330",
        author=SimpleNamespace(name=author),
        body=body,
    )


class StatusActorTest(unittest.TestCase):
    def actor(self, entry, *comments):
        issue = SimpleNamespace(fields=SimpleNamespace(comment=SimpleNamespace(comments=list(comments))))
        return status_actor(issue, entry, "bot")

    def test_change_by_hand(self):
        self.assertEqual(self.actor(at(0, "dev")), "dev")

    def test_bot_names_the_person_right_after(self):
        fixed = at(1, "bot", "h6. Ticket bot: fix reported by [~dev]")
        closed = at(5, "bot", "h6. Ticket bot: confirmed by [~sup] in the Telegram thread, read by the decision model")
        self.assertEqual(self.actor(at(0, "bot"), closed, fixed), "dev")
        self.assertEqual(self.actor(at(4, "bot"), closed, fixed), "sup")

    def test_other_comments_name_nobody(self):
        forged = at(1, "someone", "h6. Ticket bot: confirmed by [~sup]")
        given = at(2, "bot", "h6. Ticket bot: fix time given at 2027-01-02T09:00:00.000+0330")
        mirrored = at(2, "bot", "h6. Telegram: a message about [~sup]")
        late = at(400, "bot", "h6. Ticket bot: confirmed by [~sup]")
        self.assertIsNone(self.actor(at(0, "bot"), forged, given, mirrored, late))
        self.assertIsNone(self.actor(at(0, "bot")))


if __name__ == "__main__":
    unittest.main()
