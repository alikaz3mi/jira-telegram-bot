"""Converts Telegram messages to the entities the use cases read."""

from __future__ import annotations

import json
from typing import List
from typing import Optional
from typing import Sequence
from typing import Tuple

from telegram import Message
from telegram import MessageEntity
from telegram import MessageOriginChannel
from telegram import MessageReactionUpdated
from telegram import ReactionTypeEmoji
from telegram import User

from jira_telegram_bot.entities.ticketing import Attachment
from jira_telegram_bot.entities.ticketing import ChannelPost
from jira_telegram_bot.entities.ticketing import Person
from jira_telegram_bot.entities.ticketing import PostCopy
from jira_telegram_bot.entities.ticketing import ThreadMessage

SERVICE_USER_IDS = (777000, 1087968824, 136817688)


def person_of(user: Optional[User], signature: Optional[str] = None) -> Person:
    """Convert a Telegram user.

    Args:
        user: The sender, if Telegram names one.
        signature: Author signature of a channel post.

    Returns:
        The person. Telegram's own accounts stand for "somebody anonymous"
        and never count as an identity.
    """
    if user is None or user.id in SERVICE_USER_IDS:
        return Person(display_name=signature or "")
    return Person(telegram_id=user.id, telegram_username=user.username, display_name=user.full_name)


def attachments_of(message: Message) -> List[Attachment]:
    """List the files of a message.

    Args:
        message: A Telegram message.

    Returns:
        Its files, with a name for those Telegram leaves unnamed.
    """
    number = message.message_id
    found: List[Tuple[object, str]] = []
    if message.photo:
        found.append((message.photo[-1], f"photo_{number}.jpg"))
    for file, fallback in (
        (message.document, f"document_{number}"),
        (message.video, f"video_{number}.mp4"),
        (message.audio, f"audio_{number}.mp3"),
        (message.voice, f"voice_{number}.ogg"),
        (message.video_note, f"video_note_{number}.mp4"),
    ):
        if file:
            found.append((file, getattr(file, "file_name", None) or fallback))
    return [Attachment(file_id=file.file_id, filename=name, size=file.file_size or 0) for file, name in found]


def channel_post_of(messages: Sequence[Message]) -> ChannelPost:
    """Convert a post, or all messages of an album.

    Args:
        messages: At least one channel post.

    Returns:
        One post. The caption of an album may sit on any of its messages.
    """
    ordered = sorted(messages, key=lambda message: message.message_id)
    first = ordered[0]
    return ChannelPost(
        channel_id=first.chat.id,
        message_ids=[message.message_id for message in ordered],
        text="\n".join(filter(None, (message.text or message.caption for message in ordered))),
        author=person_of(first.from_user, first.author_signature),
        attachments=[attachment for message in ordered for attachment in attachments_of(message)],
        sent_at=first.date,
        origins=[origin for origin in map(origin_of, ordered) if origin],
    )


def thread_message_of(message: Message) -> ThreadMessage:
    """Convert a message in a discussion group.

    Args:
        message: A group message.

    Returns:
        The message; an edited one is dated by its edit.
    """
    reply = message.reply_to_message
    roots = [message.message_thread_id, reply.message_id if reply else None]
    entities = message.parse_entities([MessageEntity.TEXT_MENTION]) or message.parse_caption_entities(
        [MessageEntity.TEXT_MENTION],
    )
    mentioned = next((person_of(entity.user) for entity in entities if entity.user), None)
    return ThreadMessage(
        group_id=message.chat.id,
        message_id=message.message_id,
        root_ids=list(dict.fromkeys(root for root in roots if root is not None)),
        text=message.text or message.caption or "",
        author=person_of(message.from_user, message.author_signature),
        anonymous=message.sender_chat is not None or message.from_user is None,
        as_group=message.sender_chat is not None and message.sender_chat.id == message.chat.id,
        mentioned=mentioned,
        attachments=attachments_of(message),
        sent_at=message.edit_date or message.date,
    )


def reaction_of(update: MessageReactionUpdated) -> ThreadMessage:
    """Convert a changed reaction in a discussion group.

    Args:
        update: The reactions of one person on one message, before and after.

    Returns:
        The emoji that were added, as the text of a message. It carries the
        id of the message they are on; the text is empty when some were only removed.
    """
    before = {reaction.emoji for reaction in update.old_reaction if isinstance(reaction, ReactionTypeEmoji)}
    after = [reaction.emoji for reaction in update.new_reaction if isinstance(reaction, ReactionTypeEmoji)]
    return ThreadMessage(
        group_id=update.chat.id,
        message_id=update.message_id,
        root_ids=[],
        text="".join(emoji for emoji in after if emoji not in before),
        author=person_of(update.user),
        anonymous=update.user is None,
        as_group=update.actor_chat is not None and update.actor_chat.id == update.chat.id,
        sent_at=update.date,
    )


def channel_reply_of(message: Message) -> ThreadMessage:
    """Convert a channel post that answers another post.

    Args:
        message: A channel post with ``reply_to_message``.

    Returns:
        The reply. Every channel post is sent as the channel, so the author
        is known only when the channel shows its authors.
    """
    author = person_of(message.from_user, message.author_signature)
    return thread_message_of(message).model_copy(
        update={"author": author, "anonymous": author.telegram_id is None, "as_group": False},
    )


def origin_of(message: Message) -> Optional[str]:
    """Identify the first source of a forwarded message.

    Args:
        message: A Telegram message.

    Returns:
        The same text for every copy of one source message, or None for an
        original message.
    """
    origin = message.forward_origin
    if origin is None:
        return None
    return json.dumps(origin.to_dict(), sort_keys=True, ensure_ascii=False)


def post_copy_of(message: Optional[Message]) -> Optional[PostCopy]:
    """Read which channel post a group message copies.

    Telegram names the first source of a forward. When somebody forwards a
    customer's message, or a post of another channel, into the channel, the
    group copy names that source and not the channel post. Only
    ``sender_chat`` always names the channel.

    Args:
        message: A group message, or None.

    Returns:
        The copy, or None when the message is something else.
    """
    if message is None or not message.is_automatic_forward or message.sender_chat is None:
        return None
    origin = message.forward_origin
    channel_id = message.sender_chat.id
    direct = isinstance(origin, MessageOriginChannel) and origin.chat.id == channel_id
    return PostCopy(
        group_id=message.chat.id,
        message_id=message.message_id,
        channel_id=channel_id,
        post_id=origin.message_id if direct else None,
        origin=origin_of(message),
    )
