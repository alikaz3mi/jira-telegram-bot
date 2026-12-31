"""Renders unresolved tickets as lines of a list."""

from __future__ import annotations

from datetime import datetime
from html import escape
from typing import Optional

from jira_telegram_bot.entities.constants import persian_messages as fa
from jira_telegram_bot.entities.ticketing import Ticket
from jira_telegram_bot.entities.ticketing import TicketStage
from jira_telegram_bot.use_cases.ticketing.issue_draft import post_link
from jira_telegram_bot.use_cases.ticketing.post_text import shorten


def responsible(ticket: Ticket) -> Optional[str]:
    """Return who has to act.

    Args:
        ticket: An unresolved ticket.

    Returns:
        Jira username of the poster while a fix or a question waits for them,
        else of the assignee.
    """
    in_review = ticket.stage is TicketStage.REVIEW and not ticket.reason_asked
    return ticket.reviewer if in_review or ticket.waiting_since is not None else ticket.assignee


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


def channel_url(ticket: Ticket) -> str:
    """Return the address of the channel post of a ticket.

    Args:
        ticket: The ticket.

    Returns:
        A t.me/c link, to the part of the post that holds the text.
    """
    return post_link(ticket.post.channel_id, ticket.text_message_id or ticket.post.post_id)


def channel_link(ticket: Ticket) -> str:
    """Return a link to the channel post of a ticket.

    Args:
        ticket: The ticket.

    Returns:
        Telegram HTML.
    """
    return f'<a href="{channel_url(ticket)}">{fa.TICKET_POST_LINK}</a>'


def ticket_line(ticket: Ticket, now: datetime) -> str:
    """Return one line of a list, linked to the thread where people answer and to the channel post.

    Args:
        ticket: An unresolved ticket.
        now: Current time.

    Returns:
        Telegram HTML.
    """
    in_thread = ticket.group_id and ticket.thread_id
    url = post_link(ticket.group_id, ticket.thread_id) if in_thread else channel_url(ticket)
    return fa.TICKET_REMINDER_LINE.format(
        link=f'<a href="{url}">{escape(ticket.issue_key or "")}</a>',
        summary=escape(shorten(ticket.summary, 60)),
        waiting=waiting_for(ticket),
        age=ticket_age(ticket, now),
        post=channel_link(ticket),
    )
