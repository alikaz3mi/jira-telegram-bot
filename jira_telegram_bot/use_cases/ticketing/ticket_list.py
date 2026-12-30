"""Renders unresolved tickets as lines of a list."""

from __future__ import annotations

from datetime import datetime
from html import escape

from jira_telegram_bot.entities.constants import persian_messages as fa
from jira_telegram_bot.entities.ticketing import Ticket
from jira_telegram_bot.entities.ticketing import TicketStage
from jira_telegram_bot.use_cases.ticketing.issue_draft import post_link
from jira_telegram_bot.use_cases.ticketing.post_text import shorten


def waiting_for(ticket: Ticket) -> str:
    """Return what a ticket waits for.

    Args:
        ticket: An unresolved ticket.

    Returns:
        A short Persian phrase.
    """
    if ticket.reason_asked:
        return fa.TICKET_WAITING_REASON
    if ticket.stage is TicketStage.REVIEW:
        return fa.TICKET_WAITING_REVIEW
    if ticket.waiting_since:
        return fa.TICKET_WAITING_ANSWER
    return fa.TICKET_WAITING_FIX if ticket.assignee else fa.TICKET_WAITING_OWNER


def ticket_age(ticket: Ticket, now: datetime) -> str:
    """Return how long a ticket has been in its stage.

    Args:
        ticket: An unresolved ticket.
        now: Current time.

    Returns:
        Hours, or days from the first full day on.
    """
    hours = max(0, int((now - ticket.stage_since).total_seconds() // 3600))
    return fa.TICKET_AGE_DAYS.format(count=hours // 24) if hours >= 24 else fa.TICKET_AGE_HOURS.format(count=hours)


def ticket_line(ticket: Ticket, now: datetime) -> str:
    """Return one line of a list, linked to the thread where people answer.

    Args:
        ticket: An unresolved ticket.
        now: Current time.

    Returns:
        Telegram HTML.
    """
    if ticket.group_id and ticket.thread_id:
        url = post_link(ticket.group_id, ticket.thread_id)
    else:
        url = post_link(ticket.post.channel_id, ticket.post.post_id)
    return fa.TICKET_REMINDER_LINE.format(
        link=f'<a href="{url}">{escape(ticket.issue_key or "")}</a>',
        summary=escape(shorten(ticket.summary, 60)),
        waiting=waiting_for(ticket),
        age=ticket_age(ticket, now),
    )
