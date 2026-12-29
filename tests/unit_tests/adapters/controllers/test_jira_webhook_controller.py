"""Test suite for JiraWebhookController."""

import unittest
from unittest.mock import AsyncMock, MagicMock

from jira_telegram_bot.adapters.controllers.jira_webhook_controller import JiraWebhookController


class TestJiraWebhookController(unittest.IsolatedAsyncioTestCase):
    """Test suite for JiraWebhookController."""
    
    def setUp(self):
        """Set up test fixtures."""
        self.process_jira_event_use_case = AsyncMock()
        
        self.controller = JiraWebhookController(
            process_jira_event_use_case=self.process_jira_event_use_case
        )
    
    async def test_a_process_webhook_success(self):
        """Test successful webhook processing."""
        # Arrange
        webhook_data = {
            "webhookEvent": "jira:issue_created",
            "issue": {"key": "TEST-123"},
            "user": {"displayName": "Test User"}
        }
        
        self.process_jira_event_use_case.process_jira_webhook.return_value = True
        
        # Act
        result = await self.controller.process_webhook(webhook_data)
        
        # Assert
        self.assertEqual(result.status, "success")
        self.assertIn("TEST-123", result.message)
        self.assertIn("Metrics: Successfully processed", result.message)
        
        self.process_jira_event_use_case.process_jira_webhook.assert_called_once_with(webhook_data)
    
    async def test_a_process_webhook_invalid_data(self):
        """Test webhook processing with invalid data."""
        # Arrange
        webhook_data = {"invalid": "data"}
        
        # Act
        result = await self.controller.process_webhook(webhook_data)
        
        # Assert
        self.assertEqual(result.status, "ignored")
        self.assertIn("No event_type found", result.message)
        
        self.process_jira_event_use_case.process_jira_webhook.assert_not_called()
    
    async def test_a_process_webhook_missing_issue_key(self):
        """Test webhook processing with missing issue key."""
        # Arrange
        webhook_data = {
            "webhookEvent": "jira:issue_created",
            "issue": {}
        }
        
        self.process_jira_event_use_case.process_jira_webhook.return_value = False
        
        # Act
        result = await self.controller.process_webhook(webhook_data)
        
        # Assert - Should still process even without issue key
        self.assertEqual(result.status, "ignored")
        self.assertIn("Metrics: Processing failed", result.message)
    
    async def test_a_process_webhook_metrics_failed(self):
        """Test webhook processing when metrics fails."""
        # Arrange
        webhook_data = {
            "webhookEvent": "jira:issue_created",
            "issue": {"key": "TEST-123"}
        }
        
        self.process_jira_event_use_case.process_jira_webhook.return_value = False
        
        # Act
        result = await self.controller.process_webhook(webhook_data)
        
        # Assert
        self.assertEqual(result.status, "ignored")
        self.assertIn("Metrics: Processing failed", result.message)
    
    async def test_a_process_webhook_exception_handling(self):
        """Test webhook processing with exception handling."""
        # Arrange
        webhook_data = {
            "webhookEvent": "jira:issue_created",
            "issue": {"key": "TEST-123"}
        }
        
        self.process_jira_event_use_case.process_jira_webhook.side_effect = Exception("Test error")
        
        # Act
        result = await self.controller.process_webhook(webhook_data)
        
        # Assert
        self.assertEqual(result.status, "error")
        self.assertIn("Error processing webhook", result.message)
