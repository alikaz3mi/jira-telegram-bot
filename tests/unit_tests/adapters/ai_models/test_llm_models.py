"""Which parameters each OpenAI model is sent."""

from __future__ import annotations

import unittest
from types import SimpleNamespace

from langchain_core.messages import HumanMessage

from jira_telegram_bot.adapters.ai_models.llm_models import LLMModels
from jira_telegram_bot.settings.openai_settings import OpenAISettings


class TestLLMModels(unittest.TestCase):
    def payload(self, name: str) -> dict:
        models = LLMModels(OpenAISettings(token="x", _env_file=None), SimpleNamespace(token="x"))
        model = models["openai", name].with_config(configurable={"llm_temperature": 0.3})
        while not hasattr(model, "_get_request_payload"):
            model = model._prepare(model.config)[0] if hasattr(model, "_prepare") else model.bound
        return model._get_request_payload([HumanMessage("hi")])

    def test_reasoning_models_get_no_temperature(self) -> None:
        for name in ("gpt-6-luna", "o3-mini", "gpt-5.6-luna"):
            self.assertIsNone(self.payload(name).get("temperature"), name)

    def test_gpt_6_answers_without_reasoning(self) -> None:
        self.assertEqual(self.payload("gpt-6-luna")["reasoning_effort"], "none")
        self.assertIsNone(self.payload("o3-mini").get("reasoning_effort"))

class TestProvider(unittest.TestCase):
    def test_gapgpt_is_used_when_it_has_a_key(self) -> None:
        settings = OpenAISettings(token="own", gapgpt_api_key="gap", _env_file=None)
        self.assertEqual((settings.api_key, settings.base_url), ("gap", "https://api.gapgpt.app/v1"))

    def test_openai_directly_without_a_key_or_when_chosen(self) -> None:
        for settings in (
            OpenAISettings(token="own", _env_file=None),
            OpenAISettings(token="own", gapgpt_api_key="gap", provider="openai", _env_file=None),
        ):
            self.assertEqual((settings.api_key, settings.base_url), ("own", None))


if __name__ == "__main__":
    unittest.main()
