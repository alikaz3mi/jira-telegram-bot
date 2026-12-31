"""Migration 013: Add fix_time_given_at to jira_tasks_enhanced table."""
from __future__ import annotations

from sqlalchemy import text

from jira_telegram_bot import LOGGER
from jira_telegram_bot.adapters.repositories.postgres.database.migration_interface import (
    MigrationInterface,
)


class Migration013AddFixTimeGivenAt(MigrationInterface):
    """Add the moment the assignee first said by when an issue will be fixed."""

    @property
    def version(self) -> str:
        """Migration version identifier.

        Returns:
            Version string.
        """
        return "013"

    @property
    def description(self) -> str:
        """Get migration description.

        Returns:
            Description string.
        """
        return "Add fix_time_given_at column to jira_tasks_enhanced table"

    def can_rollback(self) -> bool:
        """Check if migration can be rolled back.

        Returns:
            True if rollback is supported.
        """
        return True

    def up(self, engine) -> None:
        """Add fix_time_given_at column to jira_tasks_enhanced table.

        The last full syncs are moved back a day, so the next round reads every
        issue again and fills the column.

        Args:
            engine: SQLAlchemy engine.
        """
        LOGGER.info("Adding fix_time_given_at column to jira_tasks_enhanced table")

        with engine.connect() as connection:
            connection.execute(
                text("""
                    ALTER TABLE jira_tasks_enhanced
                    ADD COLUMN IF NOT EXISTS fix_time_given_at TIMESTAMP
                """)
            )
            connection.execute(text("UPDATE sync_status SET last_full_sync = last_full_sync - INTERVAL '1 day'"))
            connection.commit()

        LOGGER.info("fix_time_given_at column added successfully")

    def down(self, engine) -> None:
        """Rollback the migration - drop fix_time_given_at column.

        Args:
            engine: SQLAlchemy engine.
        """
        LOGGER.info("Removing fix_time_given_at column from jira_tasks_enhanced table")

        with engine.connect() as connection:
            connection.execute(
                text("ALTER TABLE jira_tasks_enhanced DROP COLUMN IF EXISTS fix_time_given_at")
            )
            connection.commit()

        LOGGER.info("fix_time_given_at column removed successfully")
