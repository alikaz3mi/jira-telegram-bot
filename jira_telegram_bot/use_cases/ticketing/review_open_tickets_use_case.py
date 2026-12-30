"""The scheduled run of a channel: read Jira, judge the conversations, remind."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from datetime import timedelta
from datetime import timezone
from typing import Dict
from typing import List
from typing import Optional

from pydantic import BaseModel
from pydantic import Field

from jira_telegram_bot import LOGGER
from jira_telegram_bot.entities.constants import persian_messages as fa
from jira_telegram_bot.entities.ticketing import Ticket
from jira_telegram_bot.entities.ticketing import TicketChannel
from jira_telegram_bot.entities.ticketing import TicketStage
from jira_telegram_bot.use_cases.interfaces.ticketing import MessengerInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import TicketRepositoryInterface
from jira_telegram_bot.use_cases.ticketing.auto_assign_use_case import AutoAssignUseCase
from jira_telegram_bot.use_cases.ticketing.create_ticket_use_case import MAX_REJECTIONS
from jira_telegram_bot.use_cases.ticketing.follow_questions_use_case import FollowQuestionsUseCase
from jira_telegram_bot.use_cases.ticketing.judge_conversation_use_case import JudgeConversationUseCase
from jira_telegram_bot.use_cases.ticketing.sync_jira_use_case import SyncJiraUseCase
from jira_telegram_bot.use_cases.ticketing.ticket_list import ticket_line
from jira_telegram_bot.use_cases.ticketing.ticket_locks import TicketLocks
from jira_telegram_bot.use_cases.ticketing.ticket_thread import TicketThread


class RunResult(BaseModel):
    """What a scheduled run achieved."""

    checked: bool = Field(description="Jira was read and every conversation judged")
    reminded: bool = Field(description="The reminder was delivered, or none was due")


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
        questions: FollowQuestionsUseCase,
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
            questions: Notices when the assignee needs an answer.
            locks: One lock per ticket.
        """
        self._tickets = tickets
        self._messenger = messenger
        self._thread = thread
        self._sync = sync
        self._judge = judge
        self._auto_assign = auto_assign
        self._questions = questions
        self._locks = locks

    async def execute(self, channel: TicketChannel, remind: bool = True) -> RunResult:
        """Run once for a channel.

        Args:
            channel: The channel.
            remind: False when an earlier attempt has already sent the reminder.

        Returns:
            What worked; the caller repeats the rest later.
        """
        checked = await self._check(channel)
        return RunResult(checked=checked, reminded=await self._remind(channel) if remind else True)

    async def _check(self, channel: TicketChannel) -> bool:
        """Read Jira and judge the conversations; returns whether all of it worked."""
        try:
            await self._sync.execute()
        except Exception as error:
            LOGGER.error(f"{channel.name}: Jira could not be read, going on with what is known: {error}")
            return False
        complete = True
        for ticket in self._tickets.unresolved(channel.chat_id):
            if ticket.issue_key is None:
                continue
            try:
                async with self._locks.of(ticket):
                    current = self._tickets.get(ticket.post.channel_id, ticket.post.post_id)
                    current = await self._judge.execute(await self._auto_assign.catch_up(current))
                    await self._questions.execute(current)
            except Exception as error:
                complete = False
                LOGGER.error(f"{ticket.issue_key} could not be judged: {error}", exc_info=True)
        return complete

    async def _remind(self, channel: TicketChannel) -> bool:
        """Send one message per group, grouped by who has to act.

        Args:
            channel: The channel.

        Returns:
            Whether every message was delivered; also when there was none to send.
        """
        now = datetime.now(timezone.utc)
        quiet = timedelta(hours=channel.remind_after_hours)
        unresolved = self._tickets.unresolved(channel.chat_id)
        failed = sum(1 for ticket in unresolved if ticket.issue_key is None and ticket.rejected >= MAX_REJECTIONS)
        by_group: Dict[int, List[Ticket]] = defaultdict(list)
        for ticket in unresolved:
            promised_later = ticket.estimate_at is not None and ticket.estimate_at > now and not ticket.waiting_since
            if ticket.issue_key is None or promised_later or now - self._last_report(ticket) < quiet:
                continue
            if ticket.group_id is None:
                LOGGER.warning(f"{ticket.issue_key} is open but its thread was never seen; no reminder")
                continue
            by_group[ticket.group_id].append(ticket)
        delivered = True
        for group_id, tickets in by_group.items():
            LOGGER.info(f"{channel.name}: reminding about {len(tickets)} tickets in group {group_id}")
            delivered &= await self._messenger.send(group_id, self._digest(channel, tickets, failed, now))
        return delivered

    def _last_report(self, ticket: Ticket) -> datetime:
        """Return when whoever must act was last heard of.

        Args:
            ticket: An unresolved ticket.

        Returns:
            Their last message, the time they promised, or the start of the
            stage, whichever is latest.
        """
        moments = [ticket.stage_since]
        person = self._responsible(ticket)
        if person:
            moments += [message.sent_at for message in self._tickets.messages(ticket, person, ticket.stage_since)]
        if ticket.estimate_at:
            moments.append(ticket.estimate_at)
        if ticket.waiting_since:
            moments = [moment for moment in moments if moment <= ticket.waiting_since] + [ticket.waiting_since]
        return max(moments)

    @staticmethod
    def _responsible(ticket: Ticket) -> Optional[str]:
        """Return who has to act: the poster while a fix or a question waits for them, else the assignee."""
        in_review = ticket.stage is TicketStage.REVIEW and not ticket.reason_asked
        waits_for_reviewer = in_review or ticket.waiting_since is not None
        return ticket.reviewer if waits_for_reviewer else ticket.assignee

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
            by_person[self._responsible(ticket)].append(ticket)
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
