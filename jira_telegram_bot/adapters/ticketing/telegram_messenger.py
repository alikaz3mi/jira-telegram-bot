"""Telegram as the messenger."""

from __future__ import annotations

import asyncio
from typing import Any
from typing import Optional
from typing import Sequence
from typing import Tuple

import httpx
from telegram import Bot
from telegram import InlineKeyboardButton
from telegram import InlineKeyboardMarkup
from telegram import LinkPreviewOptions
from telegram import Message
from telegram import ReplyParameters
from telegram.error import BadRequest
from telegram.error import Forbidden
from telegram.error import TelegramError

from jira_telegram_bot import LOGGER
from jira_telegram_bot.use_cases.interfaces.ticketing import MessengerInterface

SEND_ATTEMPTS = 4
SEND_PAUSE_SECONDS = 5
NO_PREVIEW = LinkPreviewOptions(is_disabled=True)


class TelegramMessenger(MessengerInterface):
    """Everything goes through the ticket bot; the main bot only helps with private messages."""

    def __init__(self, bot: Bot, fallback_bot: Bot) -> None:
        """Keep both bots.

        Args:
            bot: The ticket bot.
            fallback_bot: The main bot, for people who only started that one.
        """
        self._bot = bot
        self._fallback_bot = fallback_bot

    async def send(
        self,
        chat_id: int,
        text: str,
        reply_to: Optional[int] = None,
        buttons: Sequence[Tuple[str, str]] = (),
    ) -> Optional[int]:
        """Send a message to a group; see the port."""
        keyboard = [[InlineKeyboardButton(label, callback_data=data)] for label, data in buttons]
        try:
            sent = await self._send(
                chat_id,
                text,
                parse_mode="HTML",
                link_preview_options=NO_PREVIEW,
                reply_parameters=ReplyParameters(reply_to, allow_sending_without_reply=True) if reply_to else None,
                reply_markup=InlineKeyboardMarkup(keyboard) if keyboard else None,
            )
        except TelegramError as error:
            LOGGER.error(f"Message to group {chat_id} was not sent: {error}")
            return None
        LOGGER.info(f"Message {sent.message_id} sent to group {chat_id}, reply to {reply_to}")
        if reply_to and sent.reply_to_message is None:
            LOGGER.warning(f"Message {sent.message_id} stands alone: {reply_to} no longer exists in {chat_id}")
        return sent.message_id

    async def _send(self, *args: Any, **kwargs: Any) -> Message:
        """Send a message, again when the connection could not even be opened.

        Nothing has left this machine then, so it cannot arrive twice.
        """
        for attempt in range(1, SEND_ATTEMPTS + 1):
            try:
                return await self._bot.send_message(*args, **kwargs)
            except TelegramError as error:
                unopened = isinstance(error.__cause__, (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout))
                if not unopened or attempt == SEND_ATTEMPTS:
                    raise
                LOGGER.warning(f"Telegram not reached, attempt {attempt} of {SEND_ATTEMPTS}: {error}")
                await asyncio.sleep(SEND_PAUSE_SECONDS)

    async def send_direct(self, telegram_id: int, text: str) -> bool:
        """Send a private message; see the port.

        A bot reaches only people who have started it, so the main bot is
        tried for those who have not started the ticket bot yet.
        """
        for bot in (self._bot, self._fallback_bot):
            try:
                await bot.send_message(telegram_id, text, parse_mode="HTML", link_preview_options=NO_PREVIEW)
                return True
            except (BadRequest, Forbidden) as error:
                LOGGER.info(f"{telegram_id} has not started this bot: {error}")
            except TelegramError as error:
                LOGGER.warning(f"Private message to {telegram_id} was not sent: {error}")
                return False
        return False

    async def download(self, file_id: str) -> bytes:
        """Return the content of a file; see the port."""
        file = await self._bot.get_file(file_id)
        return bytes(await file.download_as_bytearray())
