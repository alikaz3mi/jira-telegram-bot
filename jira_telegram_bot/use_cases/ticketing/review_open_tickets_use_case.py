"""The scheduled run of a channel: read Jira, judge the conversations, remind."""

from __future__ import annotations

from typing import FrozenSet

from pydantic import BaseModel
from pydantic import Field

from jira_telegram_bot import LOGGER
from jira_telegram_bot.entities.ticketing import TicketChannel
from jira_telegram_bot.use_cases.interfaces.ticketing import TicketRepositoryInterface
from jira_telegram_bot.use_cases.ticketing.auto_assign_use_case import AutoAssignUseCase
from jira_telegram_bot.use_cases.ticketing.follow_questions_use_case import FollowQuestionsUseCase
from jira_telegram_bot.use_cases.ticketing.judge_conversation_use_case import JudgeConversationUseCase
from jira_telegram_bot.use_cases.ticketing.remind_use_case import RemindUseCase
from jira_telegram_bot.use_cases.ticketing.remind_use_case import ReminderResult
from jira_telegram_bot.use_cases.ticketing.sync_jira_use_case import SyncJiraUseCase
from jira_telegram_bot.use_cases.ticketing.ticket_locks import TicketLocks


class RunResult(BaseModel):
    """What a scheduled run achieved."""

    checked: bool = Field(description="Jira was read and every conversation judged")
    reminded: bool = Field(description="The reminder was delivered, or none was due")
    delivered: FrozenSet[str] = Field(default=frozenset(), description="Messages a repeat must not send again")


class ReviewOpenTicketsUseCase:
    """Judging comes before reminding, so nobody is chased about a finished ticket."""

    def __init__(
        self,
        tickets: TicketRepositoryInterface,
        reminder: RemindUseCase,
        sync: SyncJiraUseCase,
        judge: JudgeConversationUseCase,
        auto_assign: AutoAssignUseCase,
        questions: FollowQuestionsUseCase,
        locks: TicketLocks,
    ) -> None:
        """Keep the collaborators.

        Args:
            tickets: Ticket store.
            reminder: Sends the reminders.
            sync: Reads Jira.
            judge: Reads the conversations.
            auto_assign: Finds an owner for tickets without one.
            questions: Notices when the assignee needs an answer.
            locks: One lock per ticket.
        """
        self._tickets = tickets
        self._reminder = reminder
        self._sync = sync
        self._judge = judge
        self._auto_assign = auto_assign
        self._questions = questions
        self._locks = locks

    async def execute(
        self,
        channel: TicketChannel,
        remind: bool = True,
        delivered: FrozenSet[str] = frozenset(),
    ) -> RunResult:
        """Run once for a channel.

        Args:
            channel: The channel.
            remind: False when an earlier attempt has already sent the whole reminder.
            delivered: Messages an earlier attempt has already sent.

        Returns:
            What worked; the caller repeats the rest later.
        """
        checked = await self._check(channel)
        sent = await self._reminder.execute(channel, delivered) if remind else ReminderResult(complete=True)
        return RunResult(checked=checked, reminded=sent.complete, delivered=sent.delivered)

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
