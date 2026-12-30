"""Puts a new ticket in the active sprint."""

from __future__ import annotations

from jira_telegram_bot import LOGGER
from jira_telegram_bot.entities.ticketing import Ticket
from jira_telegram_bot.entities.ticketing import TicketRouting
from jira_telegram_bot.use_cases.interfaces.ticketing import IssueTrackerInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import TicketRepositoryInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import TrackerUnavailable


class PlanTicketUseCase:
    """Done once per ticket, so one that people move out of the sprint stays out."""

    def __init__(
        self,
        routing: TicketRouting,
        tickets: TicketRepositoryInterface,
        tracker: IssueTrackerInterface,
    ) -> None:
        """Keep the collaborators.

        Args:
            routing: Channels and their boards.
            tickets: Ticket store.
            tracker: Jira.
        """
        self._routing = routing
        self._tickets = tickets
        self._tracker = tracker

    async def execute(self, ticket: Ticket) -> Ticket:
        """Add a ticket to the sprint its board works on now.

        Args:
            ticket: The ticket.

        Returns:
            The ticket; it still waits when Jira is down or between two
            sprints, and the next run tries again.
        """
        if not ticket.sprint_pending or ticket.issue_key is None:
            return ticket
        channel = self._routing.find(ticket.post.channel_id)
        if channel is None or channel.board_id is None:
            return self._tickets.update(ticket, sprint_pending=False)
        try:
            sprint = await self._tracker.add_to_active_sprint(ticket.issue_key, channel.board_id)
        except TrackerUnavailable as error:
            LOGGER.warning(f"{ticket.issue_key} joins the sprint later: {error}")
            return ticket
        except Exception as error:
            LOGGER.error(f"{ticket.issue_key} is not accepted in a sprint of board {channel.board_id}: {error}")
            return self._tickets.update(ticket, sprint_pending=False)
        if sprint is None:
            LOGGER.debug(f"{ticket.issue_key} waits: board {channel.board_id} has no active sprint")
            return ticket
        LOGGER.info(f"{ticket.issue_key} is in sprint {sprint}")
        return self._tickets.update(ticket, sprint_pending=False)
