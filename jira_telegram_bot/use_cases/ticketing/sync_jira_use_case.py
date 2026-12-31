"""Brings changes made in Jira to the discussion threads."""

from __future__ import annotations

import re
from datetime import datetime
from datetime import timezone
from html import escape
from math import ceil
from typing import Set

from jira_telegram_bot import LOGGER
from jira_telegram_bot.entities.constants import persian_messages as fa
from jira_telegram_bot.entities.ticketing import IssueComment
from jira_telegram_bot.entities.ticketing import IssueSnapshot
from jira_telegram_bot.entities.ticketing import MessageSource
from jira_telegram_bot.entities.ticketing import RecordedMessage
from jira_telegram_bot.entities.ticketing import Ticket
from jira_telegram_bot.entities.ticketing import TicketRouting
from jira_telegram_bot.entities.ticketing import TicketStage
from jira_telegram_bot.use_cases.interfaces.ticketing import IssueTrackerInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import PeopleDirectoryInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import TicketRepositoryInterface
from jira_telegram_bot.use_cases.ticketing.assign_ticket_use_case import AssignTicketUseCase
from jira_telegram_bot.use_cases.ticketing.post_text import shorten
from jira_telegram_bot.use_cases.ticketing.record_thread_message_use_case import MIRROR_HEADER
from jira_telegram_bot.use_cases.ticketing.resolve_ticket_use_case import BOT_COMMENT_HEADER
from jira_telegram_bot.use_cases.ticketing.resolve_ticket_use_case import REVIEW_STATUSES
from jira_telegram_bot.use_cases.ticketing.resolve_ticket_use_case import ResolveTicketUseCase
from jira_telegram_bot.use_cases.ticketing.ticket_locks import TicketLocks
from jira_telegram_bot.use_cases.ticketing.ticket_thread import TicketThread

OVERLAP_MINUTES = 5
FIRST_WINDOW_MINUTES = 24 * 60
MAX_COMMENT_LENGTH = 3000

_MENTION = re.compile(r"\[~([\w.\-@]+)\]")


def stage_of(issue: IssueSnapshot) -> TicketStage:
    """Derive the stage from a Jira status.

    Args:
        issue: The issue.

    Returns:
        Closed for any status in the done category, review, or open.
    """
    if issue.done:
        return TicketStage.CLOSED
    return TicketStage.REVIEW if issue.status in REVIEW_STATUSES else TicketStage.OPEN


class SyncJiraUseCase:
    """Compares each issue with what the store remembers.

    Comparing states rather than replaying the changelog means a restart
    cannot announce old changes again. Jira is asked with a relative time
    window, so its server timezone does not matter.
    """

    def __init__(
        self,
        routing: TicketRouting,
        tickets: TicketRepositoryInterface,
        tracker: IssueTrackerInterface,
        people: PeopleDirectoryInterface,
        thread: TicketThread,
        resolve: ResolveTicketUseCase,
        assign: AssignTicketUseCase,
        locks: TicketLocks,
    ) -> None:
        """Keep the collaborators.

        Args:
            routing: Channels and projects.
            tickets: Ticket store.
            tracker: Jira.
            people: Team members.
            thread: Thread writer.
            resolve: The two resolve steps.
            assign: Assignment.
            locks: One lock per ticket.
        """
        self._routing = routing
        self._tickets = tickets
        self._tracker = tracker
        self._people = people
        self._thread = thread
        self._resolve = resolve
        self._assign = assign
        self._locks = locks

    async def execute(self) -> None:
        """Read what changed since the last successful run."""
        started = datetime.now(timezone.utc)
        last = self._tickets.last_sync()
        minutes = ceil((started - last).total_seconds() / 60) + OVERLAP_MINUTES if last else FIRST_WINDOW_MINUTES
        projects = sorted({channel.project_key for channel in self._routing.enabled})
        issues = await self._tracker.updated_within(projects, self._routing.source_label, minutes)
        failed = 0
        for issue in issues:
            ticket = self._tickets.by_issue(issue.key)
            if ticket is None or not self._differs(ticket, issue):
                continue
            try:
                async with self._locks.of(ticket):
                    await self._apply(ticket)
            except Exception as error:
                failed += 1
                LOGGER.error(f"Changes of {issue.key} not applied: {error}", exc_info=True)
        if failed:
            LOGGER.warning(f"{failed} of {len(issues)} changed issues failed; the same window is read again")
            return
        self._tickets.set_last_sync(started)

    @staticmethod
    def _differs(ticket: Ticket, issue: IssueSnapshot) -> bool:
        """Return whether Jira knows something the store does not."""
        newest = max((comment.comment_id for comment in issue.comments), default=0)
        return newest > ticket.last_comment_id or any(
            getattr(ticket, field) != getattr(issue, field)
            for field in ("status", "assignee", "due_date", "root_cause", "summary", "issue_type")
        )

    async def _apply(self, ticket: Ticket) -> None:
        """Store and announce the differences, with the lock held.

        Args:
            ticket: The ticket as it was before waiting for the lock.
        """
        issue = await self._tracker.get(ticket.issue_key)
        old = self._tickets.get(ticket.post.channel_id, ticket.post.post_id)
        new = self._tickets.update(
            old,
            summary=issue.summary,
            issue_type=issue.issue_type,
            assignee=issue.assignee,
            due_date=issue.due_date,
            root_cause=issue.root_cause,
        )
        if issue.status != old.status:
            new = await self._apply_status(new, issue)
        if new.assignee != old.assignee:
            new = self._tickets.update(new, estimate_at=None, waiting_since=None)
            await self._assign.announce(new)
        if new.due_date != old.due_date:
            due_date = escape(new.due_date or fa.TICKET_UNASSIGNED)
            await self._thread.say(
                new,
                fa.TICKET_DUE_CHANGED.format(link=self._thread.link(issue.key), due_date=due_date),
            )
        for comment in issue.comments:
            if comment.comment_id > new.last_comment_id:
                new = await self._apply_comment(new, comment)

    async def _apply_status(self, ticket: Ticket, issue: IssueSnapshot) -> Ticket:
        """Follow a status that was changed in Jira itself."""
        stage = stage_of(issue)
        text = fa.TICKET_STATUS_CHANGED.format(
            link=self._thread.link(issue.key),
            old=escape(ticket.status),
            new=escape(issue.status),
        )
        if stage is ticket.stage:
            ticket = self._tickets.update(ticket, status=issue.status)
        else:
            now = datetime.now(timezone.utc)
            ticket = self._tickets.update(
                ticket,
                status=issue.status,
                stage=stage,
                stage_since=now,
                fix_claimed_at=now if stage is TicketStage.REVIEW else None,
                confirmed_at=None,
                checked_until=None,
                reason_asked=False,
                estimate_at=None,
                waiting_since=None,
            )
        await self._thread.say(ticket, text)
        if stage is TicketStage.REVIEW:
            await self._resolve.call_reviewer(ticket)
            if await self._resolve.reason_missing(ticket):
                ticket = await self._resolve.ask_reason(ticket)
        return ticket

    async def _apply_comment(self, ticket: Ticket, comment: IssueComment) -> Ticket:
        """Mirror one Jira comment, unless the bot wrote it."""
        if comment.body.lstrip().startswith((MIRROR_HEADER, BOT_COMMENT_HEADER)):
            return self._tickets.update(ticket, last_comment_id=comment.comment_id)
        self._tickets.record(
            ticket,
            RecordedMessage(
                source=MessageSource.JIRA,
                message_id=comment.comment_id,
                jira_username=comment.author,
                text=comment.body,
                sent_at=comment.created_at,
            ),
        )
        ticket = self._tickets.update(ticket, last_comment_id=comment.comment_id)
        author = self._people.by_jira(comment.author)
        name = self._thread.person(author) if author else escape(comment.author_name)
        text = _MENTION.sub(
            lambda match: self._thread.mention(match.group(1)),
            escape(shorten(comment.body, MAX_COMMENT_LENGTH), quote=False),
        )
        await self._thread.say(ticket, fa.TICKET_COMMENT.format(author=name, text=text))
        for addressee in self._addressees(ticket, comment):
            await self._thread.tell(
                addressee,
                fa.TICKET_COMMENT_DIRECT.format(author=name, link=self._thread.link(ticket.issue_key), text=text),
            )
        return ticket

    @staticmethod
    def _addressees(ticket: Ticket, comment: IssueComment) -> Set[str]:
        """Return who is told privately: the assignee and everyone mentioned, never the author."""
        names = set(_MENTION.findall(comment.body)) | ({ticket.assignee} if ticket.assignee else set())
        return {name for name in names if name.lower() != comment.author.lower()}
