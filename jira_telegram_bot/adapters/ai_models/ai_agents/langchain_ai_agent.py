from __future__ import annotations

from typing import Any
from typing import Dict

from langchain_core.prompts import PromptTemplate

from jira_telegram_bot.adapters.ai_models.structured_output import (
    StructuredOutputParser,
)
from jira_telegram_bot.adapters.ai_models.utils import llm_result_correction_chain
from jira_telegram_bot.entities.structured_prompt import StructuredPrompt
from jira_telegram_bot.use_cases.interfaces.ai_service_interface import (
    AIServiceProtocol,
)
from jira_telegram_bot.use_cases.interfaces.llm_model_interface import LLMModelInterface

# gpt-4o-mini took a sample of the format as an order to use it; gpt-6-luna
# answers in prose unless the format is enforced.
JSON_MODE = {"type": "json_object"}


class LangChainAiService(AIServiceProtocol):
    def __init__(self, model_registry: LLMModelInterface):
        self.model_registry = model_registry

    async def run(
        self,
        prompt: StructuredPrompt,
        inputs: dict,
        cleanse_llm_text: bool = False,
    ) -> Dict[str, Any]:
        # TODO: get a model with the least used RPM and RPD. Or, that has at least 10% of the max RPM and RPD
        model = self.model_registry[prompt.ai_model_engine, prompt.ai_model_hint]
        parser = StructuredOutputParser.from_response_schemas(prompt.schemas)
        tmpl = PromptTemplate(
            template=prompt.template,
            input_variables=prompt.input_variables,
            partial_variables={"format_instructions": parser.get_format_instructions(only_json=True)},
        )
        if prompt.ai_model_engine == "openai":
            model = model.bind(response_format=JSON_MODE)
        chain = self.create_chain(cleanse_llm_text, model, parser, tmpl)
        return await chain.with_config(
            configurable={"llm_temperature": prompt.temperature},
        ).ainvoke(inputs)

    @staticmethod
    def create_chain(cleanse_llm_text: bool, model, parser, tmpl: PromptTemplate):
        if cleanse_llm_text:
            chain = tmpl | model | llm_result_correction_chain | parser
        else:
            chain = tmpl | model | parser
        return chain

    # TODO: register chains for re-usage and no re-creation
