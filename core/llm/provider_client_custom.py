from llm.provider_client import BaseLLMClient, LLMProviderError


class CustomClient(BaseLLMClient):
    """Client for custom or self-hosted LLM APIs."""

    def generate(self, prompt):
        raise LLMProviderError(
            "Custom LLM integration is not implemented yet."
        )
