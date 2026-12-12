
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[2] / "core" / "orchestrator"),
)

from test_case_generator import (
    TestCaseGenerationError,
    TestCaseGenerator,
)


class TestTestCaseGenerator(unittest.TestCase):

    def setUp(self):
        self.requirements = [
            {
                "id": "REQ-001",
                "title": "GPIO 13 als Ausgang",
                "description": "GPIO 13 muss ein digitales Signal ausgeben.",
            }
        ]

        self.valid_response = {
            "test_cases": [
                {
                    "title": "GPIO 13 prüfen",
                    "description": "Digitalen Ausgang prüfen.",
                    "objective": "Ausgangsfunktion verifizieren.",
                    "preconditions": "ESP32 ist angeschlossen.",
                    "expected_result": "GPIO 13 gibt ein digitales Signal aus.",
                    "execution_type": "hardware",
                    "requirement_ids": ["REQ-001"],
                    "steps": [
                        {
                            "description": "GPIO 13 messen.",
                            "expected_result": "Digitales Signal erkannt.",
                            "parameters": {
                                "signal": "GPIO13",
                                "measurement": "digital_level",
                            },
                        }
                    ],
                }
            ]
        }

        self.provider = Mock()
        self.generator = TestCaseGenerator(self.provider)

    def test_successful_generation(self):
        self.provider.generate.return_value = json.dumps(
            self.valid_response
        )

        result = self.generator.generate(self.requirements)

        self.assertEqual(result, self.valid_response)
        self.provider.generate.assert_called_once()

    def test_empty_requirements_are_rejected(self):
        with self.assertRaises(TestCaseGenerationError):
            self.generator.generate([])

        self.provider.generate.assert_not_called()

    def test_invalid_json_is_rejected(self):
        self.provider.generate.return_value = "invalid JSON"

        with self.assertRaises(TestCaseGenerationError):
            self.generator.generate(self.requirements)

    def test_unknown_requirement_id_is_rejected(self):
        response = json.loads(json.dumps(self.valid_response))
        response["test_cases"][0]["requirement_ids"] = ["REQ-UNKNOWN"]
        self.provider.generate.return_value = json.dumps(response)

        with self.assertRaises(TestCaseGenerationError):
            self.generator.generate(self.requirements)

    def test_invalid_execution_type_is_rejected(self):
        response = json.loads(json.dumps(self.valid_response))
        response["test_cases"][0]["execution_type"] = "automatic"
        self.provider.generate.return_value = json.dumps(response)

        with self.assertRaises(TestCaseGenerationError):
            self.generator.generate(self.requirements)

    def test_missing_test_steps_are_rejected(self):
        response = json.loads(json.dumps(self.valid_response))
        response["test_cases"][0]["steps"] = []
        self.provider.generate.return_value = json.dumps(response)

        with self.assertRaises(TestCaseGenerationError):
            self.generator.generate(self.requirements)

    def test_invalid_step_parameters_are_rejected(self):
        response = json.loads(json.dumps(self.valid_response))
        response["test_cases"][0]["steps"][0]["parameters"] = []
        self.provider.generate.return_value = json.dumps(response)

        with self.assertRaises(TestCaseGenerationError):
            self.generator.generate(self.requirements)

    def test_unknown_test_case_field_is_rejected(self):
        response = json.loads(json.dumps(self.valid_response))
        response["test_cases"][0]["unknown"] = "value"
        self.provider.generate.return_value = json.dumps(response)

        with self.assertRaises(TestCaseGenerationError):
            self.generator.generate(self.requirements)

    def test_provider_error_is_wrapped(self):
        self.provider.generate.side_effect = RuntimeError("Provider failed")

        with self.assertRaises(TestCaseGenerationError):
            self.generator.generate(self.requirements)


if __name__ == "__main__":
    unittest.main()
