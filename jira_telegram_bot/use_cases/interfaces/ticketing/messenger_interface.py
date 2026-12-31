"""Port to Telegram."""

from __future__ import annotations

from abc import ABC
from abc import abstractmethod
from typing import Optional
from typing import Sequence
from typing import Tuple


class MessengerInterface(ABC):
    """Sends messages and fetches files. Text is Telegram HTML."""

    @abstractmethod
    async def send(
        self,
        chat_id: int,
        text: str,
        reply_to: Optional[int] = None,
        buttons: Sequence[Tuple[str, str]] = (),
    ) -> Optional[int]:
        """Send a message to a group.

        Args:
            chat_id: Target chat.
            text: Telegram HTML.
            reply_to: Message to reply to.
            buttons: Label and callback data of each inline button.

        Returns:
            The id of the message, or None when Telegram did not accept it.
        """

    @abstractmethod
    async def send_direct(self, telegram_id: int, text: str) -> bool:
        """Send a private message; returns False when the person cannot be reached."""

    @abstractmethod
    async def download(self, file_id: str) -> bytes:
        """Return the content of a file."""
