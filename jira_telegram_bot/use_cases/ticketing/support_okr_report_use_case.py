"""Measures the support key results and writes the weekly report."""

from __future__ import annotations

import html
from datetime import datetime
from datetime import time
from datetime import timedelta
from datetime import timezone
from typing import List
from typing import Optional
from typing import Sequence
from zoneinfo import ZoneInfo

from jira_telegram_bot.entities.constants import persian_messages as fa
from jira_telegram_bot.entities.ticketing import SupportKeyResult
from jira_telegram_bot.entities.ticketing import SupportMetric
from jira_telegram_bot.entities.ticketing import SupportOkrs
from jira_telegram_bot.entities.ticketing import TicketHistory
from jira_telegram_bot.entities.ticketing import TicketRouting
from jira_telegram_bot.use_cases.interfaces.ticketing import IssueTrackerInterface
from jira_telegram_bot.use_cases.ticketing.resolve_ticket_use_case import DONE_STATUSES
from jira_telegram_bot.use_cases.ticketing.resolve_ticket_use_case import REOPEN_STATUSES
from jira_telegram_bot.use_cases.ticketing.resolve_ticket_use_case import REVIEW_STATUSES
from jira_telegram_bot.utils.persian_time import write_day
from jira_telegram_bot.utils.work_hours import work_hours

FIXED_STATUSES = REVIEW_STATUSES + DONE_STATUSES
CANCELLED_STATUSES = ("Cancel",)
WEEK = timedelta(days=7)
NEAR_PERCENT = 10
MAX_LATE_LISTED = 5
SUMMARY_LENGTH = 60


class SupportOkrReportUseCase:
    """Judges the history Jira keeps of every ticket."""

    def __init__(
        self,
        okrs: SupportOkrs,
        routing: TicketRouting,
        tracker: IssueTrackerInterface,
    ) -> None:
        """Keep the collaborators.

        Args:
            okrs: Key results and their targets.
            routing: Channels and their projects.
            tracker: Issue tracker.
        """
        self._okrs = okrs
        self._routing = routing
        self._tracker = tracker
        self._zone = ZoneInfo(routing.timezone)

    async def execute(self, now: Optional[datetime] = None) -> str:
        """Write the report.

        Args:
            now: The moment of the report; the current time when omitted.

        Returns:
            Telegram HTML.
        """
        now = now or datetime.now(timezone.utc)
        projects = sorted({channel.project_key for channel in self._routing.enabled})
        start = datetime.combine(self._okrs.period_start, time(), self._zone)
        end = datetime.combine(self._okrs.period_end, time(), self._zone) + timedelta(days=1)
        found = await self._tracker.histories(projects, self._routing.source_label, start)
        counted = [
            ticket
            for ticket in found
            if ticket.status not in CANCELLED_STATUSES and start <= ticket.created_at < end
        ]
        recent = [ticket for ticket in counted if ticket.created_at >= now - WEEK]
        parts = [
            fa.OKR_REPORT_TITLE.format(
                start=write_day((now - WEEK).astimezone(self._zone)),
                end=write_day(now.astimezone(self._zone)),
            ),
            fa.OKR_REPORT_OBJECTIVE.format(objective=html.escape(self._okrs.objective)),
            *(self._describe(result, counted, recent, now) for result in self._okrs.key_results),
            self._describe_open(counted, now),
        ]
        if not self._okrs.approved:
            parts.append(fa.OKR_REPORT_PROPOSED)
        return "\n\n".join(parts)

    def verdict(self, result: SupportKeyResult, ticket: TicketHistory, now: datetime) -> Optional[bool]:
        """Judge one ticket by one key result.

        Args:
            result: The key result.
            ticket: The ticket.
            now: The moment of the report.

        Returns:
            Whether the standard was met, or None while that is still open.
        """
        fixed_at = _first_move(ticket, FIXED_STATUSES)
        if result.metric is SupportMetric.RESPONSE:
            answers = [moment for moment in (ticket.fix_time_given_at, fixed_at) if moment]
            return self._in_time(result, ticket.created_at, min(answers, default=None), now)
        if result.metric is SupportMetric.FIX:
            return self._in_time(result, ticket.created_at, fixed_at, now)
        if fixed_at is None:
            return None
        if result.metric is SupportMetric.CONFIRM:
            answered_at = _first_move(ticket, DONE_STATUSES + REOPEN_STATUSES, since=fixed_at)
            return self._in_time(result, fixed_at, answered_at, now)
        if _reopened(ticket):
            return False
        return True if _first_move(ticket, DONE_STATUSES) else None

    def _in_time(
        self,
        result: SupportKeyResult,
        start: datetime,
        end: Optional[datetime],
        now: datetime,
    ) -> Optional[bool]:
        """Compare the working hours of a step with the limit; an unfinished step fails once the time is over."""
        day = self._okrs.workday
        spent = work_hours(start, end or now, self._zone, day.start_hour, day.end_hour, day.holidays)
        if spent > result.within_hours:
            return False
        return True if end else None

    def _describe(
        self,
        result: SupportKeyResult,
        counted: Sequence[TicketHistory],
        recent: Sequence[TicketHistory],
        now: datetime,
    ) -> str:
        """Write one key result: the period, the week, the target and the owner."""
        period = self._verdicts(result, counted, now)
        week = self._verdicts(result, recent, now)
        return fa.OKR_REPORT_RESULT.format(
            sign=_sign(result, period),
            title=html.escape(result.title),
            period=_share(period),
            week=_share(week),
            target=f"{result.target_percent:g}",
            owner=html.escape(result.owner),
        )

    def _verdicts(self, result: SupportKeyResult, tickets: Sequence[TicketHistory], now: datetime) -> List[bool]:
        """Return the known outcomes."""
        verdicts = [self.verdict(result, ticket, now) for ticket in tickets]
        return [verdict for verdict in verdicts if verdict is not None]

    def _describe_open(self, counted: Sequence[TicketHistory], now: datetime) -> str:
        """Count the unfinished tickets and name those whose time for the fix is over."""
        waiting = [ticket for ticket in counted if ticket.status in REVIEW_STATUSES]
        unfixed = [ticket for ticket in counted if ticket.status not in FIXED_STATUSES]
        limit = next((result for result in self._okrs.key_results if result.metric is SupportMetric.FIX), None)
        late = [ticket for ticket in unfixed if limit and self.verdict(limit, ticket, now) is False]
        lines = [fa.OKR_REPORT_OPEN.format(unfixed=len(unfixed), waiting=len(waiting))]
        if late:
            lines.append(fa.OKR_REPORT_LATE.format(count=len(late)))
        lines += [
            fa.OKR_REPORT_LATE_LINE.format(
                link=f'<a href="{html.escape(self._tracker.link(ticket.key))}">{ticket.key}</a>',
                summary=html.escape(ticket.summary[:SUMMARY_LENGTH]),
            )
            for ticket in sorted(late, key=lambda ticket: ticket.created_at)[:MAX_LATE_LISTED]
        ]
        return "\n".join(lines)


def _first_move(
    ticket: TicketHistory,
    statuses: Sequence[str],
    since: Optional[datetime] = None,
) -> Optional[datetime]:
    """Return when a ticket first entered one of the statuses, from a moment on."""
    return next(
        (
            move.changed_at
            for move in ticket.moves
            if move.to_status in statuses and (since is None or move.changed_at >= since)
        ),
        None,
    )


def _reopened(ticket: TicketHistory) -> bool:
    """Return whether a reported fix was ever sent back."""
    return any(move.from_status in FIXED_STATUSES and move.to_status in REOPEN_STATUSES for move in ticket.moves)


def _percent(verdicts: Sequence[bool]) -> float:
    """Return the share that met the standard."""
    return 100 * sum(verdicts) / len(verdicts)


def _share(verdicts: Sequence[bool]) -> str:
    """Write a share with the number of tickets behind it."""
    if not verdicts:
        return fa.OKR_REPORT_NO_DATA
    return fa.OKR_REPORT_SHARE.format(percent=round(_percent(verdicts)), count=len(verdicts))


def _sign(result: SupportKeyResult, verdicts: Sequence[bool]) -> str:
    """Return the sign of a key result."""
    if not verdicts:
        return "⚪️"
    percent = _percent(verdicts)
    if percent >= result.target_percent:
        return "🟢"
    return "🟡" if percent >= result.target_percent - NEAR_PERCENT else "🔴"
