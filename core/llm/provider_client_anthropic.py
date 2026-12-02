from llm.provider_client import BaseLLMClient, LLMProviderError


class AnthropicClient(BaseLLMClient):
    """Client for the Anthropic API."""

    def generate(self, prompt):
        raise LLMProviderError(
            "Anthropic integration is not implemented yet."
        )
