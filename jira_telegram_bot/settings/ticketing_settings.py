"""Settings of the channel ticketing service."""

from __future__ import annotations

from pathlib import Path
from typing import List

from pydantic import AliasChoices
from pydantic import Field
from pydantic import SecretStr
from pydantic_settings import BaseSettings
from pydantic_settings import SettingsConfigDict

from jira_telegram_bot import DEFAULT_PATH


class TicketingSettings(BaseSettings):
    """Environment variables start with ``TICKETING_``."""

    channels_file: Path = Field(
        default=DEFAULT_PATH / "config" / "ticketing_channels.yaml",
        description="Channels and the projects they feed",
    )
    support_okrs_file: Path = Field(
        default=DEFAULT_PATH / "config" / "support_okrs.yaml",
        description="Key results of the tickets and their weekly report",
    )
    database_file: Path = Field(
        default=DEFAULT_PATH / "data" / "ticketing" / "tickets.sqlite3",
        description="Ticket store",
    )
    decision_routes: List[str] = Field(
        default=["gapgpt", "openrouter", "openai"],
        description="Decision routes in the order they are tried",
    )
    decision_threshold: float = Field(
        default=0.85,
        ge=0.5,
        le=1,
        description="Lowest probability on which a ticket is moved without a command",
    )
    estimate_threshold: float = Field(
        default=0.6,
        ge=0.5,
        le=1,
        description="Same for noticing a promised time; lower, because the bot repeats it and /eta corrects it",
    )
    waiting_threshold: float = Field(
        default=0.6,
        ge=0.5,
        le=1,
        description="Same for noticing that the assignee waits for an answer; it only changes who is reminded",
    )
    decision_timeout_seconds: float = Field(default=15, description="Time one route gets to answer")
    gapgpt_api_key: SecretStr = Field(default=SecretStr(""), description="GapGPT key")
    gapgpt_base_url: str = Field(default="https://api.gapgpt.app/v1", description="GapGPT address")
    gapgpt_model: str = Field(default="typesafe/jev-1.13", description="Jev as GapGPT names it")
    openrouter_api_key: SecretStr = Field(default=SecretStr(""), description="OpenRouter key")
    openrouter_base_url: str = Field(default="https://openrouter.ai/api/v1", description="OpenRouter address")
    openrouter_model: str = Field(default="typesafe/jev-1.13", description="Jev as OpenRouter names it")
    openai_api_key: SecretStr = Field(
        default=SecretStr(""),
        validation_alias=AliasChoices("ticketing_openai_api_key", "openai_token"),
        description="OpenAI key; the main bot's OPENAI_TOKEN by default",
    )
    openai_base_url: str = Field(default="https://api.openai.com/v1", description="OpenAI address")
    openai_model: str = Field(default="gpt-6-luna", description="Model of OpenAI's decisions endpoint")

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="TICKETING_",
        extra="ignore",
    )
