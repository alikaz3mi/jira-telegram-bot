"""Takes the resolve steps from «حل شد» and from a thumbs up, without a command."""

from __future__ import annotations

from datetime import datetime

from jira_telegram_bot import LOGGER
from jira_telegram_bot.entities.constants import persian_messages as fa
from jira_telegram_bot.entities.ticketing import Person
from jira_telegram_bot.entities.ticketing import ThreadMessage
from jira_telegram_bot.entities.ticketing import Ticket
from jira_telegram_bot.entities.ticketing import TicketStage
from jira_telegram_bot.use_cases.interfaces.ticketing import TicketRepositoryInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import TrackerUnavailable
from jira_telegram_bot.use_cases.ticketing.message_author import MessageAuthor
from jira_telegram_bot.use_cases.ticketing.resolve_ticket_use_case import ResolveTicketUseCase
from jira_telegram_bot.use_cases.ticketing.resolved_words import is_approving_emoji
from jira_telegram_bot.use_cases.ticketing.resolved_words import says_resolved
from jira_telegram_bot.use_cases.ticketing.ticket_locks import TicketLocks
from jira_telegram_bot.use_cases.ticketing.ticket_permissions import TicketPermissions
from jira_telegram_bot.use_cases.ticketing.ticket_permissions import same_user
from jira_telegram_bot.use_cases.ticketing.ticket_thread import TicketThread


class HearResolutionUseCase:
    """Everybody else is ignored in silence: they were talking, not giving a command."""

    def __init__(
        self,
        tickets: TicketRepositoryInterface,
        authors: MessageAuthor,
        permissions: TicketPermissions,
        resolve: ResolveTicketUseCase,
        thread: TicketThread,
        locks: TicketLocks,
    ) -> None:
        """Keep the collaborators.

        Args:
            tickets: Ticket store.
            authors: Finds out who reacted.
            permissions: Who may do what.
            resolve: The two steps.
            thread: Thread writer.
            locks: One lock per ticket.
        """
        self._tickets = tickets
        self._authors = authors
        self._permissions = permissions
        self._resolve = resolve
        self._thread = thread
        self._locks = locks

    async def react(self, reaction: ThreadMessage) -> None:
        """Handle emoji put on a message in a ticket thread.

        Args:
            reaction: The new emoji as text, with the id of the message they are on.
        """
        ticket = self._tickets.by_message(reaction.group_id, reaction.message_id)
        if ticket is None or ticket.issue_key is None:
            return
        actor = self._authors.of(reaction, ticket)
        async with self._locks.of(ticket):
            ticket = self._tickets.get(ticket.post.channel_id, ticket.post.post_id)
            await self.execute(ticket, actor, reaction.text, reaction.sent_at)

    async def execute(
        self,
        ticket: Ticket,
        actor: Person,
        text: str,
        sent_at: datetime,
        just_assigned: bool = False,
    ) -> Ticket:
        """Take the step a message stands for, the ticket's lock held.

        Args:
            ticket: The ticket.
            actor: Who wrote it.
            text: The message.
            sent_at: When it was written.
            just_assigned: The message itself gave the ticket to its author,
                so a thumbs up means "I take it".

        Returns:
            The ticket afterwards.
        """
        if not actor.jira_username or ticket.stage not in (TicketStage.OPEN, TicketStage.REVIEW):
            return ticket
        emoji, words = is_approving_emoji(text), says_resolved(text)
        if ticket.confirmed_at and same_user(actor.jira_username, ticket.reviewer) and not (emoji or words):
            return self._tickets.update(ticket, confirmed_at=None)
        try:
            if self._confirms(ticket, actor, emoji, words):
                return await self._resolve.confirm_solved(ticket, actor, sent_at)
            if self._reports_fix(ticket, actor, emoji and not just_assigned, words):
                return await self._resolve.report_fixed(ticket, actor, claimed_at=sent_at)
        except TrackerUnavailable as error:
            LOGGER.warning(f"{ticket.issue_key}: step of {actor.jira_username} not taken: {error}")
            await self._thread.say(ticket, fa.TICKET_JIRA_DOWN)
        return ticket

    def _confirms(self, ticket: Ticket, actor: Person, emoji: bool, words: bool) -> bool:
        """Return whether the poster's step is meant.

        Before a fix is reported a thumbs up only answers what was said. An
        assignee who is also a manager must not confirm their own fix by it.
        """
        reviewer = same_user(actor.jira_username, ticket.reviewer)
        assignee = same_user(actor.jira_username, ticket.assignee)
        if not reviewer and (assignee or ticket.stage is TicketStage.OPEN):
            return False
        claimed = ticket.stage is TicketStage.REVIEW or ticket.fix_claimed_at is not None
        return self._permissions.may_approve(ticket, actor) and (words or (emoji and (claimed or assignee)))

    def _reports_fix(self, ticket: Ticket, actor: Person, emoji: bool, words: bool) -> bool:
        """Return whether the assignee's step is meant. A manager has to say it in words."""
        if ticket.stage is not TicketStage.OPEN or not self._permissions.may_fix(ticket, actor):
            return False
        owner = same_user(actor.jira_username, ticket.assignee)
        return words or (emoji and owner and not ticket.reason_asked)
