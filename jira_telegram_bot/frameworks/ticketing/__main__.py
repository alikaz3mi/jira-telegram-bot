"""Entry point.

``python -m jira_telegram_bot.frameworks.ticketing`` runs the service;
adding ``check`` only tests the configuration and connections.
"""

from __future__ import annotations

import asyncio
import sys

from jira_telegram_bot.frameworks.ticketing.check import run_checks
from jira_telegram_bot.frameworks.ticketing.container import build_container
from jira_telegram_bot.frameworks.ticketing.ticketing_bot import TicketingBot


def main() -> int:
    """Run or check the service.

    Returns:
        Process exit code.
    """
    container = build_container()
    if sys.argv[1:] == ["check"]:
        return 0 if asyncio.run(run_checks(container)) else 1
    container[TicketingBot].run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
