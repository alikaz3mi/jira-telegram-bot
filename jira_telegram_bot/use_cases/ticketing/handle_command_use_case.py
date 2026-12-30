"""Runs the commands people write under a ticket."""

from __future__ import annotations

import re
from datetime import datetime
from datetime import timezone
from html import escape

from jira_telegram_bot.entities.constants import persian_messages as fa
from jira_telegram_bot.entities.ticketing import Person
from jira_telegram_bot.entities.ticketing import ThreadMessage
from jira_telegram_bot.entities.ticketing import Ticket
from jira_telegram_bot.entities.ticketing import TicketStage
from jira_telegram_bot.use_cases.interfaces.ticketing import MessengerInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import PeopleDirectoryInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import TicketRepositoryInterface
from jira_telegram_bot.use_cases.ticketing.assign_ticket_use_case import AssignTicketUseCase
from jira_telegram_bot.use_cases.ticketing.estimate_use_case import EstimateUseCase
from jira_telegram_bot.use_cases.ticketing.message_author import MessageAuthor
from jira_telegram_bot.use_cases.ticketing.resolve_ticket_use_case import ResolveTicketUseCase
from jira_telegram_bot.use_cases.ticketing.ticket_list import ticket_line
from jira_telegram_bot.use_cases.ticketing.ticket_locks import TicketLocks
from jira_telegram_bot.use_cases.ticketing.ticket_thread import TicketThread

ALIASES = {
    "help": "help",
    "open": "open",
    "status": "status",
    "assign": "assign",
    "eta": "eta",
    "fixed": "fixed",
    "review": "fixed",
    "resolve": "resolve",
    "done": "resolve",
    "reopen": "reopen",
}
GROUP_COMMANDS = ("help", "open")
MAX_LISTED = 30

_COMMAND = re.compile(r"^/([a-z_]+)(?:@(\w+))?(?:\s+(.*))?$", re.IGNORECASE | re.DOTALL)
_HANDLE = re.compile(r"@(\w+)")


class HandleCommandUseCase:
    """/review and /done stay as aliases, because the team already types them."""

    def __init__(
        self,
        tickets: TicketRepositoryInterface,
        messenger: MessengerInterface,
        people: PeopleDirectoryInterface,
        authors: MessageAuthor,
        thread: TicketThread,
        resolve: ResolveTicketUseCase,
        assign: AssignTicketUseCase,
        estimate: EstimateUseCase,
        locks: TicketLocks,
    ) -> None:
        """Keep the collaborators.

        Args:
            tickets: Ticket store.
            messenger: Telegram.
            people: Team members.
            authors: Finds out who wrote a message.
            thread: Thread writer.
            resolve: The two resolve steps.
            assign: Assignment.
            estimate: Promised times.
            locks: One lock per ticket.
        """
        self._tickets = tickets
        self._messenger = messenger
        self._people = people
        self._authors = authors
        self._thread = thread
        self._resolve = resolve
        self._assign = assign
        self._estimate = estimate
        self._locks = locks

    async def execute(self, message: ThreadMessage, bot_username: str) -> bool:
        """Run a command.

        Args:
            message: A message in a discussion group.
            bot_username: This bot's handle; commands for other bots are left alone.

        Returns:
            Whether the message was a command. A command is not mirrored to Jira.
        """
        match = _COMMAND.match(message.text.strip())
        if not match:
            return False
        name, addressee, argument = match.group(1).lower(), match.group(2), match.group(3) or ""
        if name not in ALIASES or (addressee and addressee.lower() != bot_username.lower()):
            return True
        command = ALIASES[name]
        if command in GROUP_COMMANDS:
            text = fa.TICKET_HELP if command == "help" else self._open_list(message.group_id)
            await self._messenger.send(message.group_id, text, reply_to=message.message_id)
            return True
        ticket = self._tickets.by_thread(message.group_id, message.root_ids)
        if ticket is None or ticket.issue_key is None:
            text = fa.TICKET_HELP if ticket is None else fa.TICKET_NOT_READY
            await self._messenger.send(message.group_id, text, reply_to=message.message_id)
            return True
        async with self._locks.of(ticket):
            ticket = self._tickets.get(ticket.post.channel_id, ticket.post.post_id)
            await self._run(command, ticket, message, argument)
        return True

    async def choose_reason(self, issue_key: str, option_id: str, person: Person) -> None:
        """Handle a tap on one of the reason buttons.

        Args:
            issue_key: Issue named by the button.
            option_id: Chosen option.
            person: Who tapped.
        """
        ticket = self._tickets.by_issue(issue_key)
        if ticket is None:
            return
        async with self._locks.of(ticket):
            ticket = self._tickets.get(ticket.post.channel_id, ticket.post.post_id)
            await self._resolve.choose_reason(ticket, option_id, self._people.identify(person))

    async def _run(self, command: str, ticket: Ticket, message: ThreadMessage, argument: str) -> None:
        """Run a ticket command with the lock held."""
        if command == "status":
            await self._thread.say(ticket, self._status(ticket))
            return
        actor = self._authors.of(message, ticket)
        if not actor.jira_username:
            await self._thread.say(ticket, fa.TICKET_ONLY_MEMBERS)
            return
        if command == "assign":
            await self._run_assign(ticket, message, argument, actor)
        elif command == "eta":
            await self._estimate.set(ticket, argument, actor, message.sent_at)
        elif command == "fixed":
            await self._resolve.report_fixed(ticket, actor)
        elif command == "resolve":
            await self._resolve.approve(ticket, actor)
        else:
            await self._resolve.reopen(ticket, actor)

    async def _run_assign(self, ticket: Ticket, message: ThreadMessage, argument: str, actor: Person) -> None:
        """Find out who is meant and assign the ticket."""
        handle = _HANDLE.search(argument)
        if message.mentioned:
            target = self._people.identify(message.mentioned)
        elif handle:
            target = self._people.by_handle(handle.group(1))
        elif argument.strip():
            await self._thread.say(ticket, fa.TICKET_ASSIGN_USAGE)
            return
        else:
            target = actor
        if target is None or not target.jira_username:
            await self._thread.say(ticket, fa.TICKET_ASSIGN_UNKNOWN)
            return
        await self._assign.execute(ticket, target)

    def _status(self, ticket: Ticket) -> str:
        """Render the state of a ticket."""
        return fa.TICKET_STATUS.format(
            link=self._thread.link(ticket.issue_key),
            summary=escape(ticket.summary),
            status=escape(ticket.status),
            assignee=self._thread.mention(ticket.assignee),
            reviewer=self._thread.mention(ticket.reviewer),
            estimate=self._estimate.written(ticket),
            due_date=escape(ticket.due_date or fa.TICKET_UNASSIGNED),
            reason=escape(ticket.root_cause or fa.TICKET_UNASSIGNED),
        )

    def _open_list(self, group_id: int) -> str:
        """Render the unresolved tickets of a group."""
        tickets = [
            ticket
            for ticket in self._tickets.unresolved()
            if ticket.group_id == group_id and ticket.stage is not TicketStage.PENDING
        ]
        if not tickets:
            return fa.TICKET_OPEN_NONE
        now = datetime.now(timezone.utc)
        lines = [fa.TICKET_OPEN_LIST.format(count=len(tickets))]
        lines += [ticket_line(ticket, now) for ticket in tickets[:MAX_LISTED]]
        return "\n".join(lines)
