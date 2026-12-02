from llm.provider_client import BaseLLMClient, LLMProviderError


class OpenAIClient(BaseLLMClient):
    """Client for the OpenAI API."""

    def generate(self, prompt):
        raise LLMProviderError(
            "OpenAI integration is not implemented yet."
        )
