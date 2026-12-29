"""The scheduled run of a channel: read Jira, judge the conversations, remind."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from datetime import timedelta
from datetime import timezone
from typing import Dict
from typing import List
from typing import Optional

from jira_telegram_bot import LOGGER
from jira_telegram_bot.entities.constants import persian_messages as fa
from jira_telegram_bot.entities.ticketing import Ticket
from jira_telegram_bot.entities.ticketing import TicketChannel
from jira_telegram_bot.entities.ticketing import TicketStage
from jira_telegram_bot.use_cases.interfaces.ticketing import MessengerInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import TicketRepositoryInterface
from jira_telegram_bot.use_cases.ticketing.auto_assign_use_case import AutoAssignUseCase
from jira_telegram_bot.use_cases.ticketing.create_ticket_use_case import MAX_REJECTIONS
from jira_telegram_bot.use_cases.ticketing.judge_conversation_use_case import JudgeConversationUseCase
from jira_telegram_bot.use_cases.ticketing.sync_jira_use_case import SyncJiraUseCase
from jira_telegram_bot.use_cases.ticketing.ticket_list import ticket_line
from jira_telegram_bot.use_cases.ticketing.ticket_locks import TicketLocks
from jira_telegram_bot.use_cases.ticketing.ticket_thread import TicketThread


class ReviewOpenTicketsUseCase:
    """Judging comes before reminding, so nobody is chased about a finished ticket."""

    def __init__(
        self,
        tickets: TicketRepositoryInterface,
        messenger: MessengerInterface,
        thread: TicketThread,
        sync: SyncJiraUseCase,
        judge: JudgeConversationUseCase,
        auto_assign: AutoAssignUseCase,
        locks: TicketLocks,
    ) -> None:
        """Keep the collaborators.

        Args:
            tickets: Ticket store.
            messenger: Telegram.
            thread: Renders people.
            sync: Reads Jira.
            judge: Reads the conversations.
            auto_assign: Finds an owner for tickets without one.
            locks: One lock per ticket.
        """
        self._tickets = tickets
        self._messenger = messenger
        self._thread = thread
        self._sync = sync
        self._judge = judge
        self._auto_assign = auto_assign
        self._locks = locks

    async def execute(self, channel: TicketChannel) -> None:
        """Run once for a channel.

        Args:
            channel: The channel.
        """
        try:
            await self._sync.execute()
        except Exception as error:
            LOGGER.error(f"{channel.name}: Jira could not be read, run skipped: {error}")
            return
        for ticket in self._tickets.unresolved(channel.chat_id):
            if ticket.issue_key is None:
                continue
            try:
                async with self._locks.of(ticket):
                    current = self._tickets.get(ticket.post.channel_id, ticket.post.post_id)
                    await self._judge.execute(await self._auto_assign.catch_up(current))
            except Exception as error:
                LOGGER.error(f"{ticket.issue_key} could not be judged: {error}", exc_info=True)
        await self._remind(channel)

    async def _remind(self, channel: TicketChannel) -> None:
        """Send one message per group, grouped by who has to act.

        Args:
            channel: The channel.
        """
        now = datetime.now(timezone.utc)
        quiet = timedelta(hours=channel.remind_after_hours)
        unresolved = self._tickets.unresolved(channel.chat_id)
        failed = sum(1 for ticket in unresolved if ticket.issue_key is None and ticket.rejected >= MAX_REJECTIONS)
        by_group: Dict[int, List[Ticket]] = defaultdict(list)
        for ticket in unresolved:
            if ticket.issue_key is None or now - ticket.stage_since < quiet:
                continue
            if ticket.group_id is None:
                LOGGER.warning(f"{ticket.issue_key} is open but its thread was never seen; no reminder")
                continue
            by_group[ticket.group_id].append(ticket)
        for group_id, tickets in by_group.items():
            LOGGER.info(f"{channel.name}: reminding about {len(tickets)} tickets in group {group_id}")
            await self._messenger.send(group_id, self._digest(channel, tickets, failed, now))

    def _digest(self, channel: TicketChannel, tickets: List[Ticket], failed: int, now: datetime) -> str:
        """Render the reminder.

        Args:
            channel: The channel.
            tickets: Tickets to remind about, oldest first.
            failed: Posts that never reached Jira.
            now: Current time.

        Returns:
            Telegram HTML.
        """
        listed = tickets[: channel.max_reminded]
        by_person: Dict[Optional[str], List[Ticket]] = defaultdict(list)
        for ticket in listed:
            waits_for_reviewer = ticket.stage is TicketStage.REVIEW and not ticket.reason_asked
            by_person[ticket.reviewer if waits_for_reviewer else ticket.assignee].append(ticket)
        parts = [fa.TICKET_REMINDER.format(count=len(tickets))]
        for person, own in by_person.items():
            parts.append("\n".join([self._heading(channel, person)] + [ticket_line(ticket, now) for ticket in own]))
        if len(tickets) > len(listed):
            parts.append(fa.TICKET_REMINDER_MORE.format(count=len(tickets) - len(listed)))
        if failed:
            parts.append(fa.TICKET_REMINDER_FAILED.format(count=failed))
        return "\n\n".join(parts)

    def _heading(self, channel: TicketChannel, person: Optional[str]) -> str:
        """Mention the person who has to act, or the managers when nobody does."""
        if person:
            return self._thread.mention(person)
        if not channel.managers:
            return fa.TICKET_REMINDER_NO_ONE
        managers = " ".join(self._thread.mention(name) for name in channel.managers)
        return fa.TICKET_REMINDER_NEEDS_OWNER.format(managers=managers)
