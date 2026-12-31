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
from jira_telegram_bot.entities.status_change import StatusChange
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
OPEN_STEPS = (SupportMetric.FIX, SupportMetric.CONFIRM)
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
            routing: Channels, their projects and the technical team.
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
        ]
        for okr in self._okrs.okrs:
            parts.append(
                fa.OKR_REPORT_OBJECTIVE.format(team=html.escape(okr.team), objective=html.escape(okr.objective)),
            )
            parts += [self._describe(result, counted, recent, now) for result in okr.key_results]
            parts += [self._describe_open(result, counted, now) for result in okr.key_results if result.metric in OPEN_STEPS]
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
            Whether the standard was met, or None while that is still open. It stays
            open for the reviewer when the technical team closed the ticket in time.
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
            answer = _first(ticket, DONE_STATUSES + REOPEN_STATUSES, since=fixed_at)
            in_time = self._in_time(result, fixed_at, answer and answer.changed_at, now)
            return None if in_time and not self._by_reviewer(answer) else in_time
        if _reopened(ticket):
            return False
        return True if self._confirmed(ticket) else None

    def _by_reviewer(self, move: StatusChange) -> bool:
        """Return whether somebody outside the technical team is behind a status change."""
        team = {name.lower() for name in self._routing.team}
        return bool(move.actor) and move.actor.lower() not in team

    def _confirmed(self, ticket: TicketHistory) -> bool:
        """Return whether a reviewer ever closed the ticket."""
        return any(move.to_status in DONE_STATUSES and self._by_reviewer(move) for move in ticket.moves)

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

    def _describe_open(self, limit: SupportKeyResult, counted: Sequence[TicketHistory], now: datetime) -> str:
        """Count the tickets that wait for a step and name those whose time for it is over."""
        if limit.metric is SupportMetric.FIX:
            waiting = [ticket for ticket in counted if ticket.status not in FIXED_STATUSES]
            lines = [fa.OKR_REPORT_UNFIXED.format(count=len(waiting))]
        else:
            waiting = [ticket for ticket in counted if ticket.status in REVIEW_STATUSES]
            lines = [fa.OKR_REPORT_WAITING.format(count=len(waiting))]
            closed = [ticket for ticket in counted if ticket.status in DONE_STATUSES and not self._confirmed(ticket)]
            if closed:
                lines.append(fa.OKR_REPORT_UNCONFIRMED.format(count=len(closed)))
        late = [ticket for ticket in waiting if self.verdict(limit, ticket, now) is False]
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


def _first_move(ticket: TicketHistory, statuses: Sequence[str]) -> Optional[datetime]:
    """Return when a ticket first entered one of the statuses."""
    move = _first(ticket, statuses)
    return move and move.changed_at


def _first(
    ticket: TicketHistory,
    statuses: Sequence[str],
    since: Optional[datetime] = None,
) -> Optional[StatusChange]:
    """Return the first move to one of the statuses, from a moment on."""
    return next(
        (
            move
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
