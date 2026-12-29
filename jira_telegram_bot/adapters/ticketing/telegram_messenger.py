"""Telegram as the messenger."""

from __future__ import annotations

from typing import Optional
from typing import Sequence
from typing import Tuple

from telegram import Bot
from telegram import InlineKeyboardButton
from telegram import InlineKeyboardMarkup
from telegram import LinkPreviewOptions
from telegram import ReplyParameters
from telegram.error import TelegramError

from jira_telegram_bot import LOGGER
from jira_telegram_bot.use_cases.interfaces.ticketing import MessengerInterface

NO_PREVIEW = LinkPreviewOptions(is_disabled=True)


class TelegramMessenger(MessengerInterface):
    """The ticket bot writes to groups; the main bot, which people have started, writes privately."""

    def __init__(self, group_bot: Bot, direct_bot: Bot) -> None:
        """Keep both bots.

        Args:
            group_bot: Admin of the channels and groups.
            direct_bot: The bot people have a private chat with.
        """
        self._group_bot = group_bot
        self._direct_bot = direct_bot

    async def send(
        self,
        chat_id: int,
        text: str,
        reply_to: Optional[int] = None,
        buttons: Sequence[Tuple[str, str]] = (),
    ) -> bool:
        """Send a message to a group; see the port."""
        keyboard = [[InlineKeyboardButton(label, callback_data=data)] for label, data in buttons]
        try:
            await self._group_bot.send_message(
                chat_id,
                text,
                parse_mode="HTML",
                link_preview_options=NO_PREVIEW,
                reply_parameters=ReplyParameters(reply_to, allow_sending_without_reply=True) if reply_to else None,
                reply_markup=InlineKeyboardMarkup(keyboard) if keyboard else None,
            )
            return True
        except TelegramError as error:
            LOGGER.error(f"Message to group {chat_id} was not sent: {error}")
            return False

    async def send_direct(self, telegram_id: int, text: str) -> bool:
        """Send a private message; see the port."""
        try:
            await self._direct_bot.send_message(
                telegram_id,
                text,
                parse_mode="HTML",
                link_preview_options=NO_PREVIEW,
            )
            return True
        except TelegramError as error:
            LOGGER.warning(f"Private message to {telegram_id} was not sent: {error}")
            return False

    async def download(self, file_id: str) -> bytes:
        """Return the content of a file; see the port."""
        file = await self._group_bot.get_file(file_id)
        return bytes(await file.download_as_bytearray())
