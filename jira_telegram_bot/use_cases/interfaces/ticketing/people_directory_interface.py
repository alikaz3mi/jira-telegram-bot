"""Port to the list of team members."""

from __future__ import annotations

from abc import ABC
from abc import abstractmethod
from typing import Optional

from jira_telegram_bot.entities.ticketing import Person


class PeopleDirectoryInterface(ABC):
    """Finds the same person in Telegram and Jira."""

    @abstractmethod
    def identify(self, person: Person) -> Person:
        """Fill in what is known about a Telegram user.

        The numeric id decides. A handle counts only for a member whose id was
        never recorded, because a handle can be given up and taken by someone else.
        """

    @abstractmethod
    def by_handle(self, telegram_username: str) -> Optional[Person]:
        """Return the member registered with a Telegram handle; never use this to authorise."""

    @abstractmethod
    def by_jira(self, jira_username: str) -> Optional[Person]:
        """Return the member with a Jira username."""
