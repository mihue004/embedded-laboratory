import sys
import unittest
from pathlib import Path
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "core"))

from llm.provider_manager import (
    LLMProviderManager,
    LLMProviderSelectionError,
)
from llm.provider_client import LLMProviderError


class TestLLMProviderManager(unittest.TestCase):

    def setUp(self):
        self.config_store = Mock()
        self.client = Mock()
        self.client.generate.return_value = "Test response"
        self.client.provider_config = {}

        self.client_class = Mock(return_value=self.client)

        self.runtime_config = {
            "provider_id": "google",
            "model": "test-model",
            "api_key": "test-key",
            "generation": {
                "temperature": 0.7,
                "max_tokens": 4096,
                "timeout": 120,
            },
        }

        self.config_store.get_provider_runtime_config.return_value = (
            self.runtime_config
        )

    def test_selects_active_provider(self):
        self.config_store.get_config.return_value = {
            "active_provider": "google",
        }

        manager = LLMProviderManager(
            config_store=self.config_store,
            client_classes={"google": self.client_class},
        )

        result = manager.generate("Hello")

        self.assertEqual(result, "Test response")
        self.client_class.assert_called_once_with(
            provider_config=self.runtime_config
        )
        self.client.generate.assert_called_once_with("Hello")

    def test_reuses_client_instance(self):
        self.config_store.get_config.return_value = {
            "active_provider": "google",
        }

        manager = LLMProviderManager(
            config_store=self.config_store,
            client_classes={"google": self.client_class},
        )

        manager.generate("First prompt")
        manager.generate("Second prompt")

        self.client_class.assert_called_once()
        self.assertEqual(self.client.generate.call_count, 2)
        self.assertEqual(
            self.config_store.get_provider_runtime_config.call_count,
            2,
        )

    def test_runtime_config_is_updated_for_cached_client(self):
        self.config_store.get_config.return_value = {
            "active_provider": "google",
        }

        manager = LLMProviderManager(
            config_store=self.config_store,
            client_classes={"google": self.client_class},
        )

        manager.get_active_client()

        updated_config = {
            **self.runtime_config,
            "model": "updated-model",
            "api_key": "updated-key",
        }
        self.config_store.get_provider_runtime_config.return_value = (
            updated_config
        )

        client = manager.get_active_client()

        self.assertIs(client, self.client)
        self.assertEqual(client.provider_config, updated_config)
        self.client_class.assert_called_once()

    def test_selects_all_registered_providers(self):
        providers = (
            "google",
            "openai",
            "anthropic",
            "self-hosted",
        )

        for provider_id in providers:
            with self.subTest(provider=provider_id):
                self.config_store.get_config.return_value = {
                    "active_provider": provider_id,
                }
                self.config_store.get_provider_runtime_config.return_value = {
                    "provider_id": provider_id,
                    "model": "test-model",
                    "api_key": None,
                    "generation": {},
                }

                manager = LLMProviderManager(
                    config_store=self.config_store,
                )

                client = manager.get_active_client()

                self.assertIsNotNone(client)

    def test_missing_config_store_is_rejected(self):
        manager = LLMProviderManager()

        with self.assertRaises(LLMProviderError):
            manager.generate("Hello")

    def test_missing_active_provider_is_rejected(self):
        self.config_store.get_config.return_value = {
            "active_provider": None,
        }

        manager = LLMProviderManager(
            config_store=self.config_store,
        )

        with self.assertRaises(LLMProviderSelectionError):
            manager.generate("Hello")

    def test_unknown_provider_is_rejected(self):
        self.config_store.get_config.return_value = {
            "active_provider": "unknown",
        }

        manager = LLMProviderManager(
            config_store=self.config_store,
        )

        with self.assertRaises(LLMProviderSelectionError):
            manager.generate("Hello")

    def test_empty_prompt_is_rejected(self):
        manager = LLMProviderManager(
            config_store=self.config_store,
        )

        with self.assertRaises(LLMProviderError):
            manager.generate(" ")

        self.config_store.get_config.assert_not_called()


if __name__ == "__main__":
    unittest.main()
