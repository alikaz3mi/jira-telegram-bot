"""What a sync round reads and how far it says it has read."""

from __future__ import annotations

import unittest
from datetime import datetime
from datetime import timedelta
from unittest.mock import AsyncMock

from jira_telegram_bot.entities.sync_status import SyncStatus
from jira_telegram_bot.use_cases.sync_jira_issue_use_case import SYNC_OVERLAP
from jira_telegram_bot.use_cases.sync_jira_issue_use_case import SyncJiraIssueUseCase

FULL = datetime(2026, 1, 2, 2)
CHANGES = datetime(2026, 1, 2, 12)


class SyncTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.jira = AsyncMock()
        self.jira.fetch_updated_issues.return_value = ["issue"]
        self.jira.fetch_project_issues.return_value = ["issue", "issue"]
        self.repository = AsyncMock()
        self.status = SyncStatus(
            project_key="P",
            last_full_sync=FULL,
            last_incremental_sync=CHANGES,
            errors={"bulk_sync_error": "old"},
        )
        self.repository.get_sync_status.return_value = self.status
        self.sync = SyncJiraIssueUseCase(self.jira, self.repository)

    async def test_reads_what_changed_since_the_last_round(self):
        before = datetime.now()
        self.assertEqual(await self.sync.bulk_sync_issues("P"), {"synced": 1, "failed": 0})
        self.jira.fetch_updated_issues.assert_awaited_once_with("P", CHANGES - SYNC_OVERLAP)
        self.jira.fetch_project_issues.assert_not_awaited()
        self.assertEqual(self.status.last_full_sync, FULL)
        self.assertGreaterEqual(self.status.last_incremental_sync, before)
        self.assertIsNone(self.status.errors)

    async def test_round_counts_from_its_start(self):
        async def slow(*_):
            self.fetched_at = datetime.now()
            return ["issue"]

        self.jira.fetch_updated_issues.side_effect = slow
        await self.sync.bulk_sync_issues("P")
        self.assertLessEqual(self.status.last_incremental_sync, self.fetched_at)

    async def test_quiet_round_is_a_success(self):
        self.jira.fetch_updated_issues.return_value = []
        await self.sync.bulk_sync_issues("P")
        self.repository.store_issues.assert_not_awaited()
        self.assertGreater(self.status.last_incremental_sync, CHANGES)
        self.assertEqual(self.status.last_sync_status, "success")

    async def test_failed_round_is_read_again(self):
        self.repository.store_issues.side_effect = RuntimeError("database is down")
        for full in (False, True):
            await self.sync.bulk_sync_issues("P", full_sync=full)
            self.assertEqual((self.status.last_full_sync, self.status.last_incremental_sync), (FULL, CHANGES))
            self.assertEqual(self.status.last_sync_status, "failed")

    async def test_single_issues_do_not_move_the_mark(self):
        await self.sync.bulk_sync_issues("P", issue_keys=["P-1"])
        await self.sync.sync_issue_from_webhook("P-1", "issue_updated")
        self.assertEqual((self.status.last_full_sync, self.status.last_incremental_sync), (FULL, CHANGES))

    async def test_unknown_project_is_read_completely(self):
        self.repository.get_sync_status.return_value = None
        await self.sync.bulk_sync_issues("P")
        self.jira.fetch_project_issues.assert_awaited_once_with("P")
        self.assertTrue(await self.sync.full_sync_due("P", FULL))

    async def test_full_sync_is_due_after_the_boundary(self):
        self.assertFalse(await self.sync.full_sync_due("P", FULL))
        self.assertTrue(await self.sync.full_sync_due("P", FULL + timedelta(days=1)))


if __name__ == "__main__":
    unittest.main()
