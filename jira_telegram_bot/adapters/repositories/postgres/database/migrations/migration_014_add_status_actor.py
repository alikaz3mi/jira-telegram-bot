"""Migration 014: Add actor to jira_status_history table."""
from __future__ import annotations

from sqlalchemy import text

from jira_telegram_bot import LOGGER
from jira_telegram_bot.adapters.repositories.postgres.database.migration_interface import (
    MigrationInterface,
)


class Migration014AddStatusActor(MigrationInterface):
    """Add who is behind a status change, also when the ticket bot made it."""

    @property
    def version(self) -> str:
        """Migration version identifier.

        Returns:
            Version string.
        """
        return "014"

    @property
    def description(self) -> str:
        """Get migration description.

        Returns:
            Description string.
        """
        return "Add actor column to jira_status_history table"

    def can_rollback(self) -> bool:
        """Check if migration can be rolled back.

        Returns:
            True if rollback is supported.
        """
        return True

    def up(self, engine) -> None:
        """Add actor column to jira_status_history table.

        The last full syncs are moved back a day, so the next round reads every
        issue again and fills the column.

        Args:
            engine: SQLAlchemy engine.
        """
        LOGGER.info("Adding actor column to jira_status_history table")

        with engine.connect() as connection:
            connection.execute(
                text("""
                    ALTER TABLE jira_status_history
                    ADD COLUMN IF NOT EXISTS actor VARCHAR
                """)
            )
            connection.execute(text("UPDATE sync_status SET last_full_sync = last_full_sync - INTERVAL '1 day'"))
            connection.commit()

        LOGGER.info("actor column added successfully")

    def down(self, engine) -> None:
        """Rollback the migration - drop actor column.

        Args:
            engine: SQLAlchemy engine.
        """
        LOGGER.info("Removing actor column from jira_status_history table")

        with engine.connect() as connection:
            connection.execute(
                text("ALTER TABLE jira_status_history DROP COLUMN IF EXISTS actor")
            )
            connection.commit()

        LOGGER.info("actor column removed successfully")
