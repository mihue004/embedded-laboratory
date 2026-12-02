import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "core"))

from llm.provider_client import BaseLLMClient, LLMProviderError
from llm.provider_client_openai import OpenAIClient
from llm.provider_client_anthropic import AnthropicClient
from llm.provider_client_custom import CustomClient


class TestDummyProviderClients(unittest.TestCase):

    CLIENTS = (
        (OpenAIClient, "OpenAI integration is not implemented yet."),
        (AnthropicClient, "Anthropic integration is not implemented yet."),
        (CustomClient, "Custom LLM integration is not implemented yet."),
    )

    def test_all_clients_use_common_interface(self):
        for client_class, _ in self.CLIENTS:
            with self.subTest(client=client_class.__name__):
                client = client_class(provider_config={
                    "provider_id": "test",
                    "model": "test-model",
                })

                self.assertIsInstance(client, BaseLLMClient)
                self.assertIsInstance(client.provider_config, dict)

    def test_generate_reports_not_implemented(self):
        for client_class, expected_error in self.CLIENTS:
            with self.subTest(client=client_class.__name__):
                client = client_class(provider_config={})

                with self.assertRaisesRegex(
                    LLMProviderError,
                    expected_error,
                ):
                    client.generate("Test prompt")


if __name__ == "__main__":
    unittest.main()
