from llm.provider_client import LLMProviderError
from llm.provider_client_google import GoogleGeminiClient
from llm.provider_client_openai import OpenAIClient
from llm.provider_client_anthropic import AnthropicClient
from llm.provider_client_custom import CustomClient


class LLMProviderSelectionError(LLMProviderError):
    """Raised when no supported provider is selected."""


class LLMProviderManager:
    """Manages and selects LLM provider clients."""

    CLIENTS = {
        "google": GoogleGeminiClient,
        "openai": OpenAIClient,
        "anthropic": AnthropicClient,
        "self-hosted": CustomClient,
    }

    def __init__(self, config_store=None, client_classes=None):
        self.config_store = config_store
        self.client_classes = (
            client_classes
            if client_classes is not None
            else self.CLIENTS
        )
        self._clients = {}

    def get_active_client(self):
        if self.config_store is None:
            raise LLMProviderError(
                "No LLM configuration store available."
            )

        config = self.config_store.get_config()
        provider_id = config.get("active_provider")

        if not provider_id:
            raise LLMProviderSelectionError(
                "No LLM provider is active."
            )

        client_class = self.client_classes.get(provider_id)

        if client_class is None:
            raise LLMProviderSelectionError(
                f"The provider '{provider_id}' is not supported."
            )

        provider_config = (
            self.config_store.get_provider_runtime_config(provider_id)
        )

        if provider_id not in self._clients:
            self._clients[provider_id] = client_class(
                provider_config=provider_config
            )
        else:
            self._clients[provider_id].provider_config = provider_config

        return self._clients[provider_id]

    def generate(self, prompt):
        if not isinstance(prompt, str) or not prompt.strip():
            raise LLMProviderError(
                "A non-empty prompt is required."
            )

        client = self.get_active_client()
        return client.generate(prompt)
