"""Checks a deployment without writing anything to Telegram or Jira."""

from __future__ import annotations

from typing import Awaitable
from typing import Callable

import httpx
from lagom import Container
from telegram import Bot
from telegram.constants import ChatMemberStatus

from jira_telegram_bot import LOGGER
from jira_telegram_bot.entities.ticketing import SupportOkrs
from jira_telegram_bot.entities.ticketing import TicketChannel
from jira_telegram_bot.entities.ticketing import TicketRouting
from jira_telegram_bot.frameworks.ticketing.container import build_routes
from jira_telegram_bot.settings.telegram_settings import TelegramConnectionSettings
from jira_telegram_bot.settings.ticketing_settings import TicketingSettings
from jira_telegram_bot.use_cases.interfaces.ticketing import IssueTrackerInterface
from jira_telegram_bot.use_cases.ticketing.describe_post_use_case import TYPE_QUESTION


async def _step(name: str, action: Callable[[], Awaitable[str]]) -> bool:
    """Run one check and log its outcome."""
    try:
        LOGGER.info(f"OK    {name}: {await action()}")
        return True
    except Exception as error:
        LOGGER.error(f"FAIL  {name}: {error}")
        return False


async def _check_channel(bot: Bot, channel: TicketChannel) -> str:
    """Check that the bot can read a channel and write in its group."""
    chat = await bot.get_chat(channel.chat_id)
    if chat.linked_chat_id is None:
        raise ValueError(f"'{chat.title}' has no linked discussion group")
    in_channel = await bot.get_chat_member(chat.id, bot.id)
    if in_channel.status is not ChatMemberStatus.ADMINISTRATOR:
        raise ValueError(f"the bot is not an admin of the channel '{chat.title}'")
    in_group = await bot.get_chat_member(chat.linked_chat_id, bot.id)
    reads_all = in_group.status is ChatMemberStatus.MEMBER and (await bot.get_me()).can_read_all_group_messages
    if in_group.status is not ChatMemberStatus.ADMINISTRATOR and not reads_all:
        raise ValueError(
            f"the bot is '{in_group.status}' in the group of '{chat.title}' and cannot read it; make it an admin",
        )
    group = await bot.get_chat(chat.linked_chat_id)
    if in_group.status is not ChatMemberStatus.ADMINISTRATOR:
        LOGGER.warning(f"The bot is not an admin of the group '{group.title}': reactions do not reach it")
    return f"'{chat.title}' with group '{group.title}' feeds {channel.project_key}"


async def run_checks(container: Container) -> bool:
    """Check Telegram, Jira and every decision route.

    Args:
        container: The service container.

    Returns:
        Whether everything needed to run is in place. A failing decision
        route is reported, and is fatal only when none works.
    """
    routing = container[TicketRouting]
    results = []
    async with Bot(container[TelegramConnectionSettings].HOOK_TOKEN) as bot:

        async def webhook() -> str:
            info = await bot.get_webhook_info()
            state = f"webhook set to {info.url}" if info.url else "no webhook"
            return f"@{bot.username}, {state}, {info.pending_update_count} updates waiting"

        results.append(await _step("telegram", webhook))
        for channel in routing.enabled:
            results.append(await _step(f"channel {channel.name}", lambda c=channel: _check_channel(bot, c)))

        async def report() -> str:
            chat_id = container[SupportOkrs].report_chat_id
            if chat_id is None:
                return "off, report_chat_id is not set"
            chat = await bot.get_chat(chat_id)
            member = await bot.get_chat_member(chat_id, bot.id)
            if member.status not in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.MEMBER):
                raise ValueError(f"the bot is '{member.status}' in '{chat.title}'; add it to the group")
            return f"goes to '{chat.title}'"

        results.append(await _step("OKR report", report))

    async def jira() -> str:
        projects = sorted({channel.project_key for channel in routing.enabled})
        issues = await container[IssueTrackerInterface].updated_within(projects, routing.source_label, 60)
        return f"{', '.join(projects)} readable, {len(issues)} tickets changed in the last hour"

    results.append(await _step("jira", jira))
    routes = []
    for route in build_routes(container[TicketingSettings]):

        async def ask(route=route) -> str:
            decision = await route.decide({"message": "دکمه ورود کار نمی‌کند"}, {"type": TYPE_QUESTION})
            return f"{route.model} chose {decision.answers['type'].choice}"

        routes.append(await _step(f"decision route {route.name}", ask))
        if not routes[-1]:
            await _step(f"models of {route.name}", lambda r=route: _models(r.client))
    return all(results) and any(routes)


async def _models(client: httpx.AsyncClient) -> str:
    """List the decision models a provider offers, to correct a wrong model id."""
    response = await client.get("/models")
    response.raise_for_status()
    names = [model["id"] for model in response.json()["data"]]
    return ", ".join(name for name in names if "jev" in name.lower()) or f"no jev among {len(names)} models"
