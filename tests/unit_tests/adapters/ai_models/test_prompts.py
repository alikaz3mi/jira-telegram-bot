"""Every prompt receives its data and says what the answer looks like."""

from __future__ import annotations

import unittest
from pathlib import Path

import yaml

import jira_telegram_bot.adapters.ai_models.prompts as prompts


class TestPrompts(unittest.TestCase):
    def test_placeholders(self) -> None:
        for path in sorted(Path(prompts.__file__).parent.glob("*.yaml")):
            prompt = yaml.safe_load(path.read_text(encoding="utf-8"))
            plain = prompt["prompt"].replace("{{", "").replace("}}", "")
            for name in prompt["input_variables"]:
                with self.subTest(prompt=path.stem, placeholder=name):
                    self.assertIn("{" + name + "}", plain)
            with self.subTest(prompt=path.stem):
                self.assertTrue("{format_instructions}" in plain or "json" in plain.lower())


if __name__ == "__main__":
    unittest.main()
