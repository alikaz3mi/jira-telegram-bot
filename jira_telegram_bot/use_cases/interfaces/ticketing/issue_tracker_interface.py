"""Port to the issue tracker."""

from __future__ import annotations

from abc import ABC
from abc import abstractmethod
from datetime import datetime
from typing import Dict
from typing import List
from typing import Optional
from typing import Sequence

from jira_telegram_bot.entities.ticketing import IssueDraft
from jira_telegram_bot.entities.ticketing import IssueSnapshot
from jira_telegram_bot.entities.ticketing import TicketHistory


class TrackerUnavailable(Exception):
    """The tracker did not answer properly; the same request may work in a minute."""


class IssueRejected(Exception):
    """The tracker understood the issue and will not accept it; trying again cannot help."""


class TransitionUnavailable(Exception):
    """The workflow offers no way from the current status to the wanted one."""


class IssueTrackerInterface(ABC):
    """Reads and changes issues. Every method may raise ``TrackerUnavailable``."""

    @abstractmethod
    async def create(self, draft: IssueDraft) -> IssueSnapshot:
        """Create an issue; drops a reporter or assignee the tracker refuses.

        Raises:
            IssueRejected: If the tracker will never accept it. Any other
                exception is worth another try.
        """

    @abstractmethod
    async def find_by_source(self, draft: IssueDraft) -> Optional[IssueSnapshot]:
        """Return the issue already created from the same post, if any."""

    @abstractmethod
    async def get(self, issue_key: str) -> IssueSnapshot:
        """Return the current state of an issue."""

    @abstractmethod
    async def updated_within(self, project_keys: Sequence[str], label: str, minutes: int) -> List[IssueSnapshot]:
        """Return labelled issues changed in the last minutes."""

    @abstractmethod
    async def histories(self, project_keys: Sequence[str], label: str, since: datetime) -> List[TicketHistory]:
        """Return labelled issues created since a moment, with their history, oldest first."""

    @abstractmethod
    async def revise(self, issue_key: str, before: IssueDraft, after: IssueDraft) -> Optional[IssueSnapshot]:
        """Rewrite an issue after its post was edited.

        Args:
            issue_key: The issue.
            before: The draft it was created from.
            after: The draft of the edited post.

        Returns:
            The issue, or None when somebody has changed the description in
            the tracker; then nothing is overwritten.
        """

    @abstractmethod
    async def attach(self, issue_key: str, filename: str, content: bytes) -> None:
        """Attach a file."""

    @abstractmethod
    async def add_comment(self, issue_key: str, body: str) -> str:
        """Add a comment and return its id."""

    @abstractmethod
    async def edit_comment(self, issue_key: str, comment_id: str, body: str) -> None:
        """Replace the text of a comment."""

    @abstractmethod
    async def assign(self, issue_key: str, jira_username: str) -> None:
        """Assign an issue."""

    @abstractmethod
    async def set_due_date(self, issue_key: str, due_date: str, given_at: Optional[datetime] = None) -> None:
        """Set the day an issue should be done, replacing an earlier one.

        Args:
            issue_key: The issue.
            due_date: The day, YYYY-MM-DD.
            given_at: When the assignee said so; kept on the issue.
        """

    @abstractmethod
    async def add_to_active_sprint(self, issue_key: str, board_id: int) -> Optional[str]:
        """Add an issue to the sprint a board works on; returns its name, or None when none is active."""

    @abstractmethod
    async def move(self, issue_key: str, statuses: Sequence[str]) -> str:
        """Move an issue to the first reachable of the statuses.

        Args:
            issue_key: The issue.
            statuses: Target status names, most wanted first.

        Returns:
            The status reached.

        Raises:
            TransitionUnavailable: If none can be reached.
        """

    @abstractmethod
    async def root_causes(self, issue_key: str) -> Dict[str, str]:
        """Return the selectable root causes, option id to name; empty if the field is not on the issue."""

    @abstractmethod
    async def set_root_cause(self, issue_key: str, option_id: str) -> None:
        """Select a root cause."""

    @abstractmethod
    def link(self, issue_key: str) -> str:
        """Return the browser link of an issue."""
