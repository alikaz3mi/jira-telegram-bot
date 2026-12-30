"""Reminds about tickets nobody reported on: in each thread, in the group and in private."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from datetime import timedelta
from datetime import timezone
from typing import Dict
from typing import FrozenSet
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
from jira_telegram_bot.use_cases.ticketing.create_ticket_use_case import MAX_REJECTIONS
from jira_telegram_bot.use_cases.ticketing.ticket_list import ticket_age
from jira_telegram_bot.use_cases.ticketing.ticket_list import ticket_line
from jira_telegram_bot.use_cases.ticketing.ticket_list import waiting_for
from jira_telegram_bot.use_cases.ticketing.ticket_thread import TicketThread


class ReminderResult(BaseModel):
    """Which messages of a reminder arrived."""

    complete: bool = Field(description="Every thread and group was reached, or nothing was due")
    delivered: FrozenSet[str] = Field(default=frozenset(), description="Messages a repeat must not send again")


class RemindUseCase:
    """One reply under each post, one list per group, one private list per person."""

    def __init__(
        self,
        tickets: TicketRepositoryInterface,
        messenger: MessengerInterface,
        thread: TicketThread,
    ) -> None:
        """Keep the collaborators.

        Args:
            tickets: Ticket store.
            messenger: Telegram.
            thread: Writes in threads and to people.
        """
        self._tickets = tickets
        self._messenger = messenger
        self._thread = thread

    async def execute(self, channel: TicketChannel, delivered: FrozenSet[str] = frozenset()) -> ReminderResult:
        """Remind about every due ticket of a channel.

        Args:
            channel: The channel.
            delivered: What an earlier attempt has already sent.

        Returns:
            What has arrived so far. A private message that fails does not
            make the reminder incomplete: most often the person has never
            started the bot, and a repeat would not change that.
        """
        now = datetime.now(timezone.utc)
        unresolved = self._tickets.unresolved(channel.chat_id)
        failed = sum(1 for ticket in unresolved if ticket.issue_key is None and ticket.rejected >= MAX_REJECTIONS)
        due = [ticket for ticket in unresolved if self._is_due(ticket, channel, now)]
        by_group: Dict[int, List[Ticket]] = defaultdict(list)
        by_person: Dict[str, List[Ticket]] = defaultdict(list)
        for ticket in due:
            by_group[ticket.group_id].append(ticket)
            if self._responsible(ticket):
                by_person[self._responsible(ticket)].append(ticket)
        arrived = set(delivered)
        complete = True
        for ticket in due[: channel.max_reminded]:
            key = f"thread:{ticket.issue_key}"
            if key in arrived:
                continue
            if await self._thread.say(ticket, self._thread_text(channel, ticket, now)):
                arrived.add(key)
            else:
                complete = False
        for group_id, tickets in by_group.items():
            key = f"group:{group_id}"
            if key in arrived:
                continue
            LOGGER.info(f"{channel.name}: reminding about {len(tickets)} tickets in group {group_id}")
            if await self._messenger.send(group_id, self._digest(channel, tickets, failed, now)):
                arrived.add(key)
            else:
                complete = False
        for person, tickets in by_person.items():
            key = f"person:{person}"
            if key not in arrived and await self._thread.tell(person, self._personal(channel, tickets, now)):
                arrived.add(key)
        return ReminderResult(complete=complete, delivered=frozenset(arrived))

    def _is_due(self, ticket: Ticket, channel: TicketChannel, now: datetime) -> bool:
        """Return whether nobody reported on a ticket for long enough."""
        promised_later = ticket.estimate_at is not None and ticket.estimate_at > now and not ticket.waiting_since
        quiet = timedelta(hours=channel.remind_after_hours)
        if ticket.issue_key is None or promised_later or now - self._last_report(ticket) < quiet:
            return False
        if ticket.group_id is None:
            LOGGER.warning(f"{ticket.issue_key} is open but its thread was never seen; no reminder")
            return False
        return True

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

    def _thread_text(self, channel: TicketChannel, ticket: Ticket, now: datetime) -> str:
        """Render the reply under the post of a ticket."""
        return fa.TICKET_REMINDER_THREAD.format(
            who=self._heading(channel, self._responsible(ticket)),
            link=self._thread.link(ticket.issue_key),
            waiting=waiting_for(ticket),
            age=ticket_age(ticket, now),
        )

    def _digest(self, channel: TicketChannel, tickets: List[Ticket], failed: int, now: datetime) -> str:
        """Render the list for a group, by who has to act.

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

    @staticmethod
    def _personal(channel: TicketChannel, tickets: List[Ticket], now: datetime) -> str:
        """Render the private list of one person."""
        lines = [fa.TICKET_REMINDER_DIRECT.format(count=len(tickets))]
        return "\n".join(lines + [ticket_line(ticket, now) for ticket in tickets[: channel.max_reminded]])

    def _heading(self, channel: TicketChannel, person: Optional[str]) -> str:
        """Mention the person who has to act, or the managers when nobody does."""
        if person:
            return self._thread.mention(person)
        if not channel.managers:
            return fa.TICKET_REMINDER_NO_ONE
        managers = " ".join(self._thread.mention(name) for name in channel.managers)
        return fa.TICKET_REMINDER_NEEDS_OWNER.format(managers=managers)
