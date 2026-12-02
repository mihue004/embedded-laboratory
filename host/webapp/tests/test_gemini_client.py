import json
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "host" / "webapp"))
sys.path.insert(0, str(ROOT / "core"))

from llm.provider_client import LLMProviderError
from llm.provider_client_google import GoogleGeminiClient


class TestGeminiClient(unittest.TestCase):

    def setUp(self):
        self.provider_config = {
            "provider_id": "google",
            "model": "gemini-test-model",
            "api_key": "test-api-key",
            "generation": {
                "temperature": 0.7,
                "max_tokens": 4096,
                "timeout": 120,
            },
        }

        self.response = Mock()
        self.response.read.return_value = json.dumps({
            "candidates": [{
                "content": {
                    "parts": [{"text": "Test response"}]
                }
            }]
        }).encode("utf-8")
        self.response.__enter__ = Mock(return_value=self.response)
        self.response.__exit__ = Mock(return_value=False)

        self.urlopen = Mock(return_value=self.response)
        self.client = GoogleGeminiClient(
            provider_config=self.provider_config,
            urlopen_func=self.urlopen,
        )

    def test_generate_sends_correct_request(self):
        result = self.client.generate("Hello Gemini")

        self.assertEqual(result, "Test response")

        request = self.urlopen.call_args.args[0]
        self.assertEqual(
            request.full_url,
            "https://generativelanguage.googleapis.com/v1beta/"
            "models/gemini-test-model:generateContent",
        )
        self.assertEqual(
            request.get_header("X-goog-api-key"),
            "test-api-key",
        )

        payload = json.loads(request.data.decode("utf-8"))
        self.assertEqual(
            payload["contents"][0]["parts"][0]["text"],
            "Hello Gemini",
        )

    def test_empty_prompt_is_rejected(self):
        with self.assertRaises(LLMProviderError):
            self.client.generate("")

        self.urlopen.assert_not_called()

    def test_invalid_response_is_rejected(self):
        self.response.read.return_value = b'{}'

        with self.assertRaises(LLMProviderError):
            self.client.generate("Hello")

    def test_http_error_is_handled(self):
        from urllib.error import HTTPError

        self.urlopen.side_effect = HTTPError(
            url="https://example.com",
            code=429,
            msg="Too Many Requests",
            hdrs=None,
            fp=None,
        )

        with self.assertRaisesRegex(
            LLMProviderError,
            "HTTP 429",
        ):
            self.client.generate("Hello")

    def test_connection_error_is_handled(self):
        from urllib.error import URLError

        self.urlopen.side_effect = URLError("Connection failed")

        with self.assertRaisesRegex(
            LLMProviderError,
            "Could not connect",
        ):
            self.client.generate("Hello")


if __name__ == "__main__":
    unittest.main()