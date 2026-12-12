
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[2] / "core" / "orchestrator"),
)

from test_suite_generator import (
    TestSuiteGenerationError as SuiteGenerationError,
    TestSuiteGenerator as SuiteGenerator,
)


class TestTestSuiteGenerator(unittest.TestCase):

    def setUp(self):
        self.test_cases = [
            {
                "test_case_id": "TC-000001",
                "definition": {
                    "title": "GPIO-Ausgang prüfen",
                    "description": "Digitalen Ausgang prüfen.",
                    "objective": "GPIO-Funktion verifizieren.",
                    "preconditions": "ESP32 angeschlossen.",
                    "expected_result": "Ausgang funktioniert.",
                    "execution_type": "hardware",
                },
                "requirement_ids": ["REQ-001"],
                "steps": [
                    {
                        "description": "GPIO messen.",
                        "expected_result": "Signal erkannt.",
                        "parameters": {},
                    }
                ],
            },
            {
                "test_case_id": "TC-000002",
                "definition": {
                    "title": "GPIO-Eingang prüfen",
                    "description": "Digitalen Eingang prüfen.",
                    "objective": "Eingangsfunktion verifizieren.",
                    "preconditions": "ESP32 angeschlossen.",
                    "expected_result": "Eingang funktioniert.",
                    "execution_type": "hardware",
                },
                "requirement_ids": ["REQ-002"],
                "steps": [
                    {
                        "description": "Eingang prüfen.",
                        "expected_result": "Zustand erkannt.",
                        "parameters": {},
                    }
                ],
            },
            {
                "test_case_id": "TC-000003",
                "definition": {
                    "title": "Kommunikation prüfen",
                    "description": "Serielle Kommunikation prüfen.",
                    "objective": "UART verifizieren.",
                    "preconditions": "UART verfügbar.",
                    "expected_result": "Daten werden übertragen.",
                    "execution_type": "software",
                },
                "requirement_ids": ["REQ-003"],
                "steps": [
                    {
                        "description": "Nachricht senden.",
                        "expected_result": "Nachricht empfangen.",
                        "parameters": {},
                    }
                ],
            },
        ]

        self.valid_response = {
            "suites": [
                {
                    "title": "GPIO-Tests",
                    "description": "Prüfung der GPIO-Funktionen.",
                    "rationale": "Beide Tests betreffen GPIO.",
                    "test_case_ids": [
                        "TC-000001",
                        "TC-000002",
                    ],
                },
                {
                    "title": "Kommunikationstests",
                    "description": "Prüfung der UART-Kommunikation.",
                    "rationale": "Test betrifft die Kommunikation.",
                    "test_case_ids": ["TC-000003"],
                },
            ]
        }

        self.provider = Mock()
        self.generator = SuiteGenerator(self.provider)

    def test_successful_generation_of_multiple_suites(self):
        self.provider.generate.return_value = json.dumps(
            self.valid_response
        )

        result = self.generator.generate(self.test_cases)

        self.assertEqual(result["suites"], self.valid_response["suites"])
        self.assertEqual(result["unassigned_test_case_ids"], [])
        self.provider.generate.assert_called_once()

    def test_unassigned_test_cases_are_returned(self):
        response = {
            "suites": [
                {
                    "title": "GPIO-Tests",
                    "description": "GPIO prüfen.",
                    "rationale": "Gemeinsame Funktion.",
                    "test_case_ids": ["TC-000001"],
                }
            ]
        }
        self.provider.generate.return_value = json.dumps(response)

        result = self.generator.generate(self.test_cases)

        self.assertEqual(
            result["unassigned_test_case_ids"],
            ["TC-000002", "TC-000003"],
        )

    def test_empty_test_cases_are_rejected(self):
        with self.assertRaises(SuiteGenerationError):
            self.generator.generate([])

        self.provider.generate.assert_not_called()

    def test_invalid_json_is_rejected(self):
        self.provider.generate.return_value = "invalid JSON"

        with self.assertRaises(SuiteGenerationError):
            self.generator.generate(self.test_cases)

    def test_unknown_test_case_id_is_rejected(self):
        response = json.loads(json.dumps(self.valid_response))
        response["suites"][0]["test_case_ids"] = ["TC-UNKNOWN"]
        self.provider.generate.return_value = json.dumps(response)

        with self.assertRaises(SuiteGenerationError):
            self.generator.generate(self.test_cases)

    def test_duplicate_assignment_across_suites_is_rejected(self):
        response = json.loads(json.dumps(self.valid_response))
        response["suites"][1]["test_case_ids"] = ["TC-000001"]
        self.provider.generate.return_value = json.dumps(response)

        with self.assertRaises(SuiteGenerationError):
            self.generator.generate(self.test_cases)

    def test_duplicate_ids_inside_suite_are_rejected(self):
        response = json.loads(json.dumps(self.valid_response))
        response["suites"][0]["test_case_ids"] = [
            "TC-000001",
            "TC-000001",
        ]
        self.provider.generate.return_value = json.dumps(response)

        with self.assertRaises(SuiteGenerationError):
            self.generator.generate(self.test_cases)

    def test_empty_suite_is_rejected(self):
        response = json.loads(json.dumps(self.valid_response))
        response["suites"][0]["test_case_ids"] = []
        self.provider.generate.return_value = json.dumps(response)

        with self.assertRaises(SuiteGenerationError):
            self.generator.generate(self.test_cases)

    def test_duplicate_input_ids_are_rejected(self):
        duplicate_cases = self.test_cases + [self.test_cases[0]]

        with self.assertRaises(SuiteGenerationError):
            self.generator.generate(duplicate_cases)

        self.provider.generate.assert_not_called()

    def test_invalid_test_case_definition_is_rejected(self):
        invalid_cases = json.loads(json.dumps(self.test_cases))
        invalid_cases[0]["definition"] = None

        with self.assertRaises(SuiteGenerationError):
            self.generator.generate(invalid_cases)

        self.provider.generate.assert_not_called()

    def test_existing_suite_is_not_suggested_again(self):
        self.provider.generate.return_value = json.dumps(
            self.valid_response
        )

        existing_suites = [
            {
                "suite_id": "TS-000001",
                "title": "Bereits vorhandene GPIO Suite",
                "description": "Bestehende GPIO-Prüfung.",
                "test_case_ids": [
                    "TC-000002",
                    "TC-000001",
                ],
            }
        ]

        result = self.generator.generate(
            self.test_cases,
            existing_suites=existing_suites,
        )

        self.assertEqual(len(result["suites"]), 1)
        self.assertEqual(
            result["suites"][0]["title"],
            "Kommunikationstests",
        )
        self.assertEqual(
            result["unassigned_test_case_ids"],
            ["TC-000001", "TC-000002"],
        )

    def test_existing_suites_are_included_in_prompt(self):
        self.provider.generate.return_value = json.dumps(
            self.valid_response
        )

        existing_suites = [
            {
                "suite_id": "TS-000001",
                "title": "GPIO Suite",
                "description": "Existing GPIO suite.",
                "test_case_ids": ["TC-000001"],
            }
        ]

        self.generator.generate(
            self.test_cases,
            existing_suites=existing_suites,
        )

        prompt = self.provider.generate.call_args.args[0]

        self.assertIn("GPIO Suite", prompt)
        self.assertIn("TC-000001", prompt)
        self.assertIn("must not be suggested again", prompt)

    def test_empty_suggestions_are_valid(self):
        self.provider.generate.return_value = json.dumps({
            "suites": []
        })

        result = self.generator.generate(self.test_cases)

        self.assertEqual(result["suites"], [])
        self.assertEqual(
            result["unassigned_test_case_ids"],
            sorted(
                item["test_case_id"]
                for item in self.test_cases
            ),
        )

if __name__ == "__main__":
    unittest.main()
