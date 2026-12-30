"""Follows changes the poster makes to a channel post."""

from __future__ import annotations

from jira_telegram_bot import LOGGER
from jira_telegram_bot.entities.constants import persian_messages as fa
from jira_telegram_bot.entities.ticketing import ChannelPost
from jira_telegram_bot.entities.ticketing import Ticket
from jira_telegram_bot.entities.ticketing import TicketRouting
from jira_telegram_bot.use_cases.interfaces.ticketing import IssueTrackerInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import TicketRepositoryInterface
from jira_telegram_bot.use_cases.ticketing.announce_ticket_use_case import AnnounceTicketUseCase
from jira_telegram_bot.use_cases.ticketing.auto_assign_use_case import AutoAssignUseCase
from jira_telegram_bot.use_cases.ticketing.describe_post_use_case import DescribePostUseCase
from jira_telegram_bot.use_cases.ticketing.issue_draft import build_draft
from jira_telegram_bot.use_cases.ticketing.post_text import hide_passwords
from jira_telegram_bot.use_cases.ticketing.resolve_ticket_use_case import BOT_COMMENT_HEADER
from jira_telegram_bot.use_cases.ticketing.ticket_locks import TicketLocks
from jira_telegram_bot.use_cases.ticketing.ticket_thread import TicketThread


class EditPostUseCase:
    """Telegram reports edits but not deletions.

    When the first photo of an album is deleted, its text and the thread
    below it go too, and the poster writes the text again on another photo.
    An edit of a later photo is therefore the sign to move to its thread.
    """

    def __init__(
        self,
        routing: TicketRouting,
        tickets: TicketRepositoryInterface,
        tracker: IssueTrackerInterface,
        describe: DescribePostUseCase,
        announce: AnnounceTicketUseCase,
        auto_assign: AutoAssignUseCase,
        thread: TicketThread,
        locks: TicketLocks,
    ) -> None:
        """Keep the collaborators.

        Args:
            routing: Channels and projects.
            tickets: Ticket store.
            tracker: Jira.
            describe: Names the issue.
            announce: Tells the thread.
            auto_assign: Gives the ticket to whoever the new text mentions.
            thread: Thread writer.
            locks: One lock per ticket.
        """
        self._routing = routing
        self._tickets = tickets
        self._tracker = tracker
        self._describe = describe
        self._announce = announce
        self._auto_assign = auto_assign
        self._thread = thread
        self._locks = locks

    async def execute(self, edited: ChannelPost) -> None:
        """Bring the ticket of an edited post up to date.

        Args:
            edited: The edited message as it reads now.
        """
        channel = self._routing.find(edited.channel_id)
        ticket = self._tickets.get(edited.channel_id, edited.post_id)
        if channel is None or ticket is None or not edited.text:
            return
        if edited.post_id not in ticket.post.message_ids:
            LOGGER.info(f"Post {edited.post_id} only answers {ticket.issue_key}; its edit does not change the issue")
            return
        async with self._locks.of(ticket):
            ticket = self._tickets.get(edited.channel_id, edited.post_id)
            if edited.text != ticket.post.text:
                ticket = await self._rewrite(ticket, edited)
            await self._follow_thread(ticket, edited.post_id)

    async def _rewrite(self, ticket: Ticket, edited: ChannelPost) -> Ticket:
        """Store the new text and change the issue.

        Args:
            ticket: The ticket with the old text.
            edited: The edited message.

        Returns:
            The updated ticket.
        """
        text, message_id = edited.text, edited.post_id
        post = ticket.post.model_copy(update={"text": text})
        if ticket.issue_key is None:
            return self._tickets.update(ticket, post=post, text_message_id=message_id, summary="", issue_type="")
        channel = self._routing.find(post.channel_id)
        before = build_draft(self._routing, channel, ticket)
        description = await self._describe.execute(text)
        changed = ticket.model_copy(update={"post": post, "summary": description.summary, "text_message_id": message_id})
        after = build_draft(self._routing, channel, changed)
        issue = await self._tracker.revise(ticket.issue_key, before, after)
        if issue is None:
            note = f"{BOT_COMMENT_HEADER} the Telegram post was edited and now reads:\n\n{hide_passwords(text)}"
            await self._tracker.add_comment(ticket.issue_key, note)
            issue = await self._tracker.get(ticket.issue_key)
        LOGGER.info(f"{ticket.issue_key}: post was edited, issue updated")
        ticket = self._tickets.update(ticket, post=post, text_message_id=message_id, summary=issue.summary)
        await self._thread.say(ticket, fa.TICKET_POST_EDITED.format(link=self._thread.link(ticket.issue_key)))
        return await self._auto_assign.execute(ticket, text, None)

    async def _follow_thread(self, ticket: Ticket, message_id: int) -> None:
        """Announce the ticket again when the text moved to a later photo."""
        copy = self._tickets.forward_of(ticket.post.channel_id, [message_id])
        if message_id == ticket.post.post_id or copy is None or copy == (ticket.group_id, ticket.thread_id):
            return
        LOGGER.info(f"{ticket.issue_key}: thread moved to message {copy[1]}")
        ticket = self._tickets.update(ticket, group_id=copy[0], thread_id=copy[1], announced=False)
        await self._announce.execute(ticket)
