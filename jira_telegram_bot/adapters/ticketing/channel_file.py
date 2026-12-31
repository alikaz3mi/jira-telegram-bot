"""Reads the configuration files of the ticketing service."""

from __future__ import annotations

from pathlib import Path

import yaml

from jira_telegram_bot.entities.ticketing import SupportOkrs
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


def load_support_okrs(path: Path) -> SupportOkrs:
    """Load and check the support key results.

    Args:
        path: YAML file.

    Returns:
        The key results.

    Raises:
        FileNotFoundError: If the file is missing.
        ValueError: If the content is not valid.
    """
    return SupportOkrs.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
