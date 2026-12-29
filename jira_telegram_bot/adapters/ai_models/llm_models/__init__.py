from __future__ import annotations

import re

from langchain_core.runnables import ConfigurableField
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_openai import ChatOpenAI

from jira_telegram_bot.settings.gemini_settings import GeminiConnectionSetting
from jira_telegram_bot.settings.openai_settings import OpenAISettings
from jira_telegram_bot.use_cases.interfaces.llm_model_interface import (
    LLMModelInterface,
)

REASONING_MODELS = re.compile(r"(?:o\d|gpt-(?:[5-9]|\d{2}))")
EFFORT_NONE_MODELS = re.compile(r"gpt-6")


class LLMModels(LLMModelInterface):
    def __init__(
        self,
        openai_settings: OpenAISettings,
        gemini_settings: GeminiConnectionSetting,
    ):
        self.models = {}
        self.openai_settings = openai_settings
        self.gemini_settings = gemini_settings

    def __getitem__(self, key: tuple[str, str]):
        # TODO: In here, create the algorithm and caching to return the model with the least used RPM and RPD,
        #  or 10% of the max RPM and RPD
        """Get a model by engine and model name.

        Args:
            key: Tuple containing (engine_name, model_name).

        Returns:
            The requested LLM model instance.

        Raises:
            Exception: If unable to get the model.
        """
        if not isinstance(key, tuple) or len(key) != 2:
            raise ValueError("Key must be a tuple of (engine_name, model_name)")
        engine_name, model_name = key
        try:
            return self.models[engine_name][model_name]
        except KeyError:
            self.register(engine_name, model_name)
            return self.models[engine_name][model_name]
        except Exception as e:
            raise Exception(f"Unable to get embedding model. {e}")

    def register(self, engine_name: str, model_name: str, **kwargs):
        try:
            if self.models.get(engine_name) is None:
                self.models[engine_name] = {}
            if self.models[engine_name].get(model_name) is not None:
                return

            self.models[engine_name][model_name] = (
                self.__getattribute__(f"register_{engine_name}_model")
            )(model_name, **kwargs)
        except Exception as e:
            raise Exception(f"Unable to register embedding model. {e}")

    def register_openai_model(self, model_name: str):
        """Create an OpenAI chat model.

        Reasoning models refuse a temperature, so theirs is not configurable
        and the value in the prompt file is ignored. GPT-6 answers without
        reasoning, which is as quick and cheap as the gpt-4o-mini it replaced.

        Args:
            model_name: OpenAI model id.

        Returns:
            The chat model.
        """
        if REASONING_MODELS.match(model_name):
            effort = "none" if EFFORT_NONE_MODELS.match(model_name) else None
            return ChatOpenAI(
                model=model_name,
                api_key=self.openai_settings.api_key,
                base_url=self.openai_settings.base_url,
                reasoning_effort=effort,
            )
        # TODO: create models by the number of tokens
        return ChatOpenAI(
            model=model_name,
            api_key=self.openai_settings.api_key,
            base_url=self.openai_settings.base_url,
        ).configurable_fields(
            temperature=ConfigurableField(
                id="llm_temperature",
                name="LLM Temperature",
                description="The temperature of the LLM",
            ),
        )

    def register_gemini_model(self, model_name: str):
        return ChatGoogleGenerativeAI(
            model=model_name,
            google_api_key=self.gemini_settings.token,
        ).configurable_fields(
            temperature=ConfigurableField(
                id="llm_temperature",
                name="LLM Temperature",
                description="The temperature of the LLM",
            ),
        )
