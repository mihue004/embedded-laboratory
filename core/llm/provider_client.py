from abc import ABC, abstractmethod


class LLMProviderError(Exception):
    """Raised when an LLM provider request fails."""


class BaseLLMClient(ABC):
    """Common interface for all LLM provider clients."""

    def __init__(self, provider_config):
        self.provider_config = provider_config

    @abstractmethod
    def generate(self, prompt):
        """Generate a response from the configured LLM provider."""
        raise NotImplementedError
