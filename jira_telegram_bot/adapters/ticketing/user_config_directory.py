"""Team members from the bot's user configuration."""

from __future__ import annotations

from typing import Optional

from jira_telegram_bot.entities.ticketing import Person
from jira_telegram_bot.entities.user_config import UserConfig
from jira_telegram_bot.use_cases.interfaces.ticketing import PeopleDirectoryInterface
from jira_telegram_bot.use_cases.interfaces.user_config_interface import UserConfigInterface


class UserConfigDirectory(PeopleDirectoryInterface):
    """Reads the same file as the main bot."""

    def __init__(self, users: UserConfigInterface) -> None:
        """Keep the configuration.

        Args:
            users: Loaded user configuration.
        """
        self._users = users

    def identify(self, person: Person) -> Person:
        """Fill in what is known about a Telegram user; see the port."""
        members = self._users.get_all_user_configs()
        if person.telegram_id is not None:
            for handle, member in members.items():
                if person.telegram_id in (member.telegram_id, member.telegram_user_chat_id):
                    return self._person(handle, member).model_copy(
                        update={
                            "telegram_id": person.telegram_id,
                            "telegram_username": person.telegram_username,
                            "display_name": person.display_name or handle,
                        },
                    )
        registered = self._entry(person.telegram_username)
        if registered is None:
            return person
        member = registered[1]
        if member.telegram_id is not None or member.telegram_user_chat_id is not None:
            return person
        return person.model_copy(update={"jira_username": member.jira_username})

    def by_handle(self, telegram_username: str) -> Optional[Person]:
        """Return the member with a handle; see the port."""
        entry = self._entry(telegram_username)
        return self._person(*entry) if entry else None

    def by_jira(self, jira_username: str) -> Optional[Person]:
        """Return the member with a Jira username; see the port."""
        for handle, member in self._users.get_all_user_configs().items():
            if member.jira_username.lower() == jira_username.lower():
                return self._person(handle, member)
        return None

    def _entry(self, telegram_username: Optional[str]) -> Optional[tuple[str, UserConfig]]:
        """Return the configuration entry of a handle, ignoring case."""
        if not telegram_username:
            return None
        for handle, member in self._users.get_all_user_configs().items():
            if telegram_username.lower() in (handle.lower(), (member.telegram_username or "").lower()):
                return handle, member
        return None

    @staticmethod
    def _person(handle: str, member: UserConfig) -> Person:
        """Convert a configuration entry."""
        return Person(
            telegram_id=member.telegram_id or member.telegram_user_chat_id,
            telegram_username=member.telegram_username,
            display_name=handle,
            jira_username=member.jira_username,
        )
