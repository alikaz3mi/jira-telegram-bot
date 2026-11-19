"""Which worklogs count as one person's, for one Tehran calendar day."""
import asyncio
import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import Mock

from jira_telegram_bot.adapters.repositories.jira.jira_cloud_repository import (
    JiraCloudRepository,
)
from jira_telegram_bot.adapters.repositories.jira.jira_server_repository import (
    JiraServerRepository,
)

DAY = date(2026, 11, 5)


def _worklog(author, started, seconds=3600, comment=""):
    return SimpleNamespace(
        author=SimpleNamespace(name=author),
        started=started, timeSpentSeconds=seconds, comment=comment,
    )


def _repo(cls, worklogs_by_issue):
    # JiraCloudRepository cannot be instantiated (other abstract methods are
    # unimplemented), so the method is exercised on a stand-in with a client.
    repo = SimpleNamespace(jira=Mock())
    repo.jira.search_issues.return_value = [
        SimpleNamespace(key=key, fields=SimpleNamespace(summary=f"sum {key}"))
        for key in worklogs_by_issue
    ]
    repo.jira.worklogs.side_effect = lambda key: worklogs_by_issue[key]
    return repo


class TestUserWorklogsForDay(unittest.TestCase):
    def test_keeps_only_that_person_on_that_tehran_day(self):
        repo = _repo(JiraServerRepository, {
            "A-1": [
                _worklog("a_kazemi", "2026-11-05T10:30:00.000+0330", 5400, "[git] r: s (abc)"),
                _worklog("someone_else", "2026-11-05T10:30:00.000+0330"),
                _worklog("A_Kazemi", "2026-11-04T10:30:00.000+0330"),      # yesterday
                # 22:00 UTC on the 4th is 01:30 on the 5th in Tehran
                _worklog("a_kazemi", "2026-11-04T22:00:00.000+0000", 1800),
                # 21:00 UTC on the 5th is 00:30 on the 6th in Tehran
                _worklog("a_kazemi", "2026-11-05T21:00:00.000+0000"),
            ],
        })

        found = asyncio.run(JiraServerRepository.get_user_worklogs_for_day(repo, "a_kazemi", DAY))

        self.assertEqual([w.hours for w in found], [1.5, 0.5])
        self.assertTrue(found[0].is_git)
        self.assertFalse(found[1].is_git)
        self.assertEqual(found[0].issue_key, "A-1")
        self.assertEqual(found[0].issue_summary, "sum A-1")

    def test_queries_a_window_around_the_day(self):
        repo = _repo(JiraServerRepository, {})

        asyncio.run(JiraServerRepository.get_user_worklogs_for_day(repo, "a_kazemi", DAY))

        jql = repo.jira.search_issues.call_args.args[0]
        self.assertIn('worklogAuthor = "a_kazemi"', jql)
        self.assertIn('worklogDate >= "2026-11-04"', jql)
        self.assertIn('worklogDate <= "2026-11-06"', jql)

    def test_a_jira_error_propagates(self):
        repo = _repo(JiraServerRepository, {})
        repo.jira.search_issues.side_effect = RuntimeError("504")

        with self.assertRaises(RuntimeError):
            asyncio.run(JiraServerRepository.get_user_worklogs_for_day(repo, "a_kazemi", DAY))

    def test_cloud_matches_on_account_id(self):
        repo = _repo(JiraCloudRepository, {
            "A-1": [SimpleNamespace(
                author=SimpleNamespace(accountId="ABC123"),
                started="2026-11-05T10:30:00.000+0330",
                timeSpentSeconds=3600, comment="",
            )],
        })

        found = asyncio.run(
            JiraCloudRepository.get_user_worklogs_for_day(repo, "abc123", DAY),
        )

        self.assertEqual(len(found), 1)


if __name__ == "__main__":
    unittest.main()
