from __future__ import annotations

from typing import Literal
from typing import Optional

from pydantic import AliasChoices
from pydantic import Field
from pydantic import SecretStr
from pydantic_settings import SettingsConfigDict

from jira_telegram_bot.utils.pydantic_advanced_settings import CustomizedSettings


class OpenAISettings(CustomizedSettings):
    """How OpenAI's models are reached: through GapGPT, or directly.

    Clients take ``api_key`` and ``base_url`` from here, never ``token``, so
    the provider is chosen in one place.
    """

    provider: Literal["gapgpt", "openai"] = Field(
        default="gapgpt",
        description="Who serves the models. Without a GapGPT key, OpenAI is used directly",
    )
    token: str = Field(default="", description="OpenAI's own key")
    gapgpt_api_key: SecretStr = Field(
        default=SecretStr(""),
        validation_alias=AliasChoices("gapgpt_api_key", "ticketing_gapgpt_api_key"),
        description="GapGPT key, shared with the ticketing service",
    )
    gapgpt_base_url: str = Field(default="https://api.gapgpt.app/v1", description="GapGPT address")

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="openai_",
        extra="ignore",
        populate_by_name=True,
    )

    @property
    def uses_gapgpt(self) -> bool:
        """Whether requests go through GapGPT."""
        return self.provider == "gapgpt" and bool(self.gapgpt_api_key.get_secret_value())

    @property
    def api_key(self) -> str:
        """Key of the provider in use."""
        return self.gapgpt_api_key.get_secret_value() if self.uses_gapgpt else self.token

    @property
    def base_url(self) -> Optional[str]:
        """Address of the provider in use; None is OpenAI's own."""
        return self.gapgpt_base_url if self.uses_gapgpt else None
