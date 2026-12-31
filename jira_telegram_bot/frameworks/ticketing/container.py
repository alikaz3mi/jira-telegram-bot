"""Builds the ticketing service. Only what it needs: no sheets, database or LangChain."""

from __future__ import annotations

from typing import List

import httpx
from jira import JIRA
from lagom import Container
from lagom import Singleton
from telegram import Bot
from telegram.ext import Application
from telegram.request import HTTPXRequest

from jira_telegram_bot import LOGGER
from jira_telegram_bot.adapters.ticketing.channel_file import load_routing
from jira_telegram_bot.adapters.ticketing.channel_file import load_support_okrs
from jira_telegram_bot.adapters.ticketing.decisions.fallback_decision_model import FallbackDecisionModel
from jira_telegram_bot.adapters.ticketing.decisions.http_route import HttpDecisionRoute
from jira_telegram_bot.adapters.ticketing.decisions.jev_route import JevRoute
from jira_telegram_bot.adapters.ticketing.decisions.openai_route import OpenAIRoute
from jira_telegram_bot.adapters.ticketing.jira_issue_tracker import JiraIssueTracker
from jira_telegram_bot.adapters.ticketing.sqlite_ticket_repository import SqliteTicketRepository
from jira_telegram_bot.adapters.ticketing.telegram_messenger import TelegramMessenger
from jira_telegram_bot.adapters.ticketing.user_config_directory import UserConfigDirectory
from jira_telegram_bot.adapters.user_config import UserConfig
from jira_telegram_bot.entities.ticketing import SupportOkrs
from jira_telegram_bot.entities.ticketing import TicketRouting
from jira_telegram_bot.frameworks.scheduler.ap_scheduler_service import APSchedulerService
from jira_telegram_bot.settings.jira_settings import JiraConnectionSettings
from jira_telegram_bot.settings.telegram_settings import TelegramConnectionSettings
from jira_telegram_bot.settings.ticketing_settings import TicketingSettings
from jira_telegram_bot.use_cases.interfaces.ticketing import DecisionModelInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import IssueTrackerInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import MessengerInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import PeopleDirectoryInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import TicketRepositoryInterface
from jira_telegram_bot.use_cases.ticketing.assign_ticket_use_case import AssignTicketUseCase
from jira_telegram_bot.use_cases.ticketing.auto_assign_use_case import AutoAssignUseCase
from jira_telegram_bot.use_cases.ticketing.estimate_use_case import EstimateUseCase
from jira_telegram_bot.use_cases.ticketing.follow_questions_use_case import FollowQuestionsUseCase
from jira_telegram_bot.use_cases.ticketing.judge_conversation_use_case import JudgeConversationUseCase
from jira_telegram_bot.use_cases.ticketing.resolve_ticket_use_case import ResolveTicketUseCase
from jira_telegram_bot.use_cases.ticketing.create_ticket_use_case import CreateTicketUseCase
from jira_telegram_bot.use_cases.ticketing.ticket_locks import TicketLocks
from jira_telegram_bot.use_cases.ticketing.ticket_permissions import TicketPermissions
from jira_telegram_bot.use_cases.ticketing.ticket_thread import TicketThread
from jira_telegram_bot.utils.paced_transport import TELEGRAM_TIMEOUTS
from jira_telegram_bot.utils.paced_transport import telegram_request

JIRA_TIMEOUT_SECONDS = 30
ROUTE_TYPES = {"gapgpt": JevRoute, "openrouter": JevRoute, "openai": OpenAIRoute}


def build_routes(settings: TicketingSettings) -> List[HttpDecisionRoute]:
    """Create every decision route that has a key, in the configured order.

    Args:
        settings: Ticketing settings.

    Returns:
        The usable routes.

    Raises:
        ValueError: If an unknown route is configured.
    """
    routes = []
    for name in settings.decision_routes:
        if name not in ROUTE_TYPES:
            raise ValueError(f"unknown decision route {name!r}; known: {', '.join(ROUTE_TYPES)}")
        key = getattr(settings, f"{name}_api_key").get_secret_value()
        if not key:
            LOGGER.warning(f"Decision route {name} has no key (TICKETING_{name.upper()}_API_KEY) and is skipped")
            continue
        client = httpx.AsyncClient(
            base_url=getattr(settings, f"{name}_base_url"),
            headers={"Authorization": f"Bearer {key}"},
            timeout=settings.decision_timeout_seconds,
        )
        routes.append(ROUTE_TYPES[name](name, getattr(settings, f"{name}_model"), client))
    return routes


def build_application(token: str) -> Application:
    """Create the Telegram application.

    Telegram is slow to reach from here; the default five seconds lost whole
    reminders.

    Args:
        token: Token of the ticket bot.

    Returns:
        The application.
    """
    polling = HTTPXRequest(connection_pool_size=1, **TELEGRAM_TIMEOUTS)
    return Application.builder().token(token).request(telegram_request()).get_updates_request(polling).build()


def build_tracker(settings: JiraConnectionSettings) -> JiraIssueTracker:
    """Connect to Jira with the credentials of the main bot.

    A call that never returns would stop the sync without a trace, hence the
    timeout. The library's own retries are off: it would repeat a creation
    whose answer was lost, while the service first looks whether it worked.

    Args:
        settings: Jira settings.

    Returns:
        The tracker.
    """
    server = str(settings.domain).rstrip("/")
    login = (
        {"basic_auth": (settings.username, settings.password)} if settings.password else {"token_auth": settings.token}
    )
    return JiraIssueTracker(JIRA(server=server, timeout=JIRA_TIMEOUT_SECONDS, max_retries=0, **login), server)


def check_tokens(settings: TelegramConnectionSettings) -> TelegramConnectionSettings:
    """Refuse to poll with the main bot's token.

    Args:
        settings: Telegram settings.

    Returns:
        The settings unchanged.

    Raises:
        ValueError: If both bots share a token; two pollers would steal
            each other's updates.
    """
    if settings.HOOK_TOKEN == settings.TOKEN:
        raise ValueError("TELEGRAM_HOOK_TOKEN must belong to another bot than TELEGRAM_TOKEN")
    return settings


def build_container() -> Container:
    """Bind the ports. Use cases are built from their type hints.

    Returns:
        The container.
    """
    container = Container()
    container[TicketingSettings] = Singleton(lambda: TicketingSettings())
    container[JiraConnectionSettings] = Singleton(lambda: JiraConnectionSettings())
    container[TelegramConnectionSettings] = Singleton(lambda: check_tokens(TelegramConnectionSettings()))
    container[TicketRouting] = Singleton(lambda c: load_routing(c[TicketingSettings].channels_file))
    container[SupportOkrs] = Singleton(lambda c: load_support_okrs(c[TicketingSettings].support_okrs_file))
    container[Application] = Singleton(
        lambda c: build_application(c[TelegramConnectionSettings].HOOK_TOKEN),
    )
    container[MessengerInterface] = Singleton(
        lambda c: TelegramMessenger(c[Application].bot, Bot(c[TelegramConnectionSettings].TOKEN, request=telegram_request())),
    )
    container[IssueTrackerInterface] = Singleton(lambda c: build_tracker(c[JiraConnectionSettings]))
    container[TicketRepositoryInterface] = Singleton(
        lambda c: SqliteTicketRepository(c[TicketingSettings].database_file),
    )
    container[PeopleDirectoryInterface] = Singleton(lambda: UserConfigDirectory(UserConfig()))
    container[DecisionModelInterface] = Singleton(
        lambda c: FallbackDecisionModel(build_routes(c[TicketingSettings])),
    )
    container[APSchedulerService] = Singleton(lambda: APSchedulerService())
    container[TicketLocks] = Singleton(lambda: TicketLocks())
    container[CreateTicketUseCase] = Singleton(CreateTicketUseCase)
    container[AutoAssignUseCase] = Singleton(
        lambda c: AutoAssignUseCase(
            c[TicketRouting],
            c[TicketRepositoryInterface],
            c[PeopleDirectoryInterface],
            c[DecisionModelInterface],
            c[AssignTicketUseCase],
            c[TicketingSettings].decision_threshold,
        ),
    )
    container[EstimateUseCase] = Singleton(
        lambda c: EstimateUseCase(
            c[TicketRouting],
            c[TicketRepositoryInterface],
            c[IssueTrackerInterface],
            c[DecisionModelInterface],
            c[TicketPermissions],
            c[TicketThread],
            c[TicketLocks],
            c[TicketingSettings].estimate_threshold,
        ),
    )
    container[FollowQuestionsUseCase] = Singleton(
        lambda c: FollowQuestionsUseCase(
            c[TicketRouting],
            c[TicketRepositoryInterface],
            c[DecisionModelInterface],
            c[TicketingSettings].waiting_threshold,
        ),
    )
    container[JudgeConversationUseCase] = Singleton(
        lambda c: JudgeConversationUseCase(
            c[TicketRepositoryInterface],
            c[DecisionModelInterface],
            c[ResolveTicketUseCase],
            c[TicketingSettings].decision_threshold,
        ),
    )
    return container
