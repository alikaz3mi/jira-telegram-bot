"""What the issue of a channel post looks like."""

from __future__ import annotations

from jira_telegram_bot.entities.constants import persian_messages as fa
from jira_telegram_bot.entities.ticketing import IssueDraft
from jira_telegram_bot.entities.ticketing import Ticket
from jira_telegram_bot.entities.ticketing import TicketChannel
from jira_telegram_bot.entities.ticketing import TicketRouting
from jira_telegram_bot.use_cases.ticketing.post_text import hashtags
from jira_telegram_bot.use_cases.ticketing.post_text import hide_passwords


def post_link(channel_id: int, message_id: int) -> str:
    """Return the link of a message in a private channel or supergroup.

    Args:
        channel_id: Chat id with its -100 prefix.
        message_id: Message id.

    Returns:
        A t.me/c link.
    """
    return f"https://t.me/c/{str(channel_id).removeprefix('-100')}/{message_id}"


def build_draft(routing: TicketRouting, channel: TicketChannel, ticket: Ticket) -> IssueDraft:
    """Build the issue of a ticket that has a summary and a type.

    Args:
        routing: Channels, for the labels.
        channel: The ticket's channel.
        ticket: The ticket.

    Returns:
        The draft. The same ticket always gives the same draft, so an edited
        post can be compared with what was written before.
    """
    link = post_link(ticket.post.channel_id, ticket.text_message_id or ticket.post.post_id)
    poster = ticket.post.author.jira_username or ticket.post.author.display_name
    parts = [
        f"h3. Original Message from User:\n{hide_passwords(ticket.post.text) or fa.TICKET_NO_TEXT}",
        f"h3. Telegram Channel Post:\n{link}\nChannel: {channel.name}\nPosted by: {poster or 'unknown'}",
    ]
    return IssueDraft(
        project_key=channel.project_key,
        issue_type=ticket.issue_type,
        summary=ticket.summary,
        description="\n\n".join(parts),
        labels=routing.labels_for(channel) + hashtags(ticket.post.text),
        reporter=ticket.post.author.jira_username,
        assignee=channel.default_assignee,
        source_link=link,
        posted_at=ticket.post.sent_at,
    )
