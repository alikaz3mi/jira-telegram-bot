"""Integration tests for API endpoints."""

import json
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from jira_telegram_bot.entities.api_schemas import WebhookResponse
from jira_telegram_bot.adapters.controllers.jira_webhook_controller import JiraWebhookController
from jira_telegram_bot.frameworks.api.endpoints.jira_webhook import JiraWebhookEndpoint


class TestApiEndpoints(unittest.TestCase):
    """Integration tests for API endpoints."""

    def setUp(self):
        """Set up the test client and mocked dependencies."""
        # Create a test FastAPI app
        self.app = FastAPI()

        # Create mock controllers for Jira webhook
        self.jira_controller = MagicMock(spec=JiraWebhookController)
        self.jira_controller.process_webhook = AsyncMock(return_value=WebhookResponse(
            status="success", message="Jira webhook processed"
        ))

        # Create webhook endpoints
        jira_webhook_endpoint = JiraWebhookEndpoint(jira_webhook_controller=self.jira_controller)

        # Add the routers with api/v1 prefix to match test expectations
        self.app.include_router(jira_webhook_endpoint.create_rest_api_route(), prefix="/api/v1")

        # Create a client for testing
        self.client = TestClient(self.app)

    def tearDown(self):
        """Clean up test fixtures."""
        pass

    def test_jira_webhook_endpoint(self):
        """Test the Jira webhook endpoint."""
        # Arrange
        payload = {
            "issue_event_type_name": "issue_updated",
            "issue": {"key": "TEST-123"}
        }

        # Act
        response = self.client.post("/api/v1/webhook/jira/", json=payload)

        # Assert
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("status", data)
        self.assertIn(data["status"], ["success", "ignored", "error"])
