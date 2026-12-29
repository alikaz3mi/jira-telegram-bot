"""Reads the channel configuration file."""

from __future__ import annotations

from pathlib import Path

import yaml

from jira_telegram_bot.entities.ticketing import TicketRouting


def load_routing(path: Path) -> TicketRouting:
    """Load and check the channels.

    Args:
        path: YAML file.

    Returns:
        The routing.

    Raises:
        FileNotFoundError: If the file is missing.
        ValueError: If the content is not valid; the message names the channel.
    """
    return TicketRouting.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
