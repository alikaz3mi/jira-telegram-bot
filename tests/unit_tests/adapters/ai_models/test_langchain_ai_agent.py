"""The answer format is enforced, not hinted at."""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock

from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

from jira_telegram_bot.adapters.ai_models.ai_agents.langchain_ai_agent import LangChainAiService
from jira_telegram_bot.adapters.repositories.file_storage.prompt_catalog import FilePromptCatalog


class TestLangChainAiService(unittest.IsolatedAsyncioTestCase):
    async def test_openai_prompts_run_in_json_mode(self) -> None:
        seen = {}

        def answer(prompt: object, **kwargs: object) -> AIMessage:
            seen.update(kwargs, prompt=prompt.to_string())
            return AIMessage('{"answer": "ok"}')

        registry = MagicMock()
        registry.__getitem__.return_value = RunnableLambda(answer)
        prompt = await FilePromptCatalog().get_prompt("answer_task_question")
        inputs = {name: "x" for name in prompt.input_variables}
        result = await LangChainAiService(registry).run(prompt, inputs)
        self.assertEqual(result, {"answer": "ok"})
        self.assertEqual(seen["response_format"], {"type": "json_object"})
        self.assertIn("Return only a JSON object", seen["prompt"])


if __name__ == "__main__":
    unittest.main()
