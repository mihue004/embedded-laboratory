import json
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[2] / "core" / "orchestrator"),
)

from requirements_analyzer import (
    RequirementsAnalysisError,
    RequirementsAnalyzer,
)


class TestRequirementsAnalyzer(unittest.TestCase):

    def setUp(self):
        self.requirements = [
            {
                "id": "REQ-SYS-001",
                "title": "Initialize USB serial output",
                "description": "Firmware shall initialize USB serial output.",
                "rationale": "Ensure communication with the host.",
                "acceptance_criteria": "USB serial output is initialized at startup.",
                "priority": "medium",
                "verification_method": "test",
                "verification_reference": "HW-SERIAL-001",
            }
        ]

        self.valid_response = {
            "requirements": [
                {
                    "requirement_id": "REQ-SYS-001",
                    "assessment": "The requirement is understandable.",
                    "known_information": [
                        "USB serial output must be initialized."
                    ],
                    "missing_information": [
                        "Expected output format."
                    ],
                    "questions": [
                        "What startup message should be emitted?"
                    ],
                }
            ],
            "findings": [
                {
                    "requirement_id": "REQ-SYS-001",
                    "severity": "warning",
                    "category": "testability",
                    "finding": "The expected output format is unspecified.",
                    "suggestion": "Define the expected startup message.",
                }
            ],
            "proposed_changes": [
                {
                    "requirement_id": "REQ-SYS-001",
                    "field": "acceptance_criteria",
                    "current_value": "USB serial output is initialized at startup.",
                    "proposed_value": "USB serial output is initialized and available to the host after startup.",
                    "reason": "Makes the expected result more precise.",
                }
            ],
        }

        self.provider = Mock()
        self.analyzer = RequirementsAnalyzer(self.provider)

    def test_successful_analysis(self):
        self.provider.generate.return_value = json.dumps(
            self.valid_response
        )

        result = self.analyzer.analyze(self.requirements)

        self.assertEqual(result, self.valid_response)
        self.provider.generate.assert_called_once()

    def test_empty_requirements_are_rejected(self):
        with self.assertRaises(RequirementsAnalysisError):
            self.analyzer.analyze([])

        self.provider.generate.assert_not_called()

    def test_invalid_json_is_rejected(self):
        self.provider.generate.return_value = "not valid JSON"

        with self.assertRaises(RequirementsAnalysisError):
            self.analyzer.analyze(self.requirements)

    def test_unknown_requirement_id_is_rejected(self):
        response = self.valid_response.copy()
        response["findings"] = [
            {
                **self.valid_response["findings"][0],
                "requirement_id": "REQ-UNKNOWN",
            }
        ]
        self.provider.generate.return_value = json.dumps(response)

        with self.assertRaises(RequirementsAnalysisError):
            self.analyzer.analyze(self.requirements)

    def test_invalid_severity_is_rejected(self):
        response = self.valid_response.copy()
        response["findings"] = [
            {
                **self.valid_response["findings"][0],
                "severity": "critical",
            }
        ]
        self.provider.generate.return_value = json.dumps(response)

        with self.assertRaises(RequirementsAnalysisError):
            self.analyzer.analyze(self.requirements)

    def test_invalid_category_is_rejected(self):
        response = self.valid_response.copy()
        response["findings"] = [
            {
                **self.valid_response["findings"][0],
                "category": "unknown",
            }
        ]
        self.provider.generate.return_value = json.dumps(response)

        with self.assertRaises(RequirementsAnalysisError):
            self.analyzer.analyze(self.requirements)

    def test_missing_finding_text_is_rejected(self):
        response = self.valid_response.copy()
        response["findings"] = [
            {
                **self.valid_response["findings"][0],
                "finding": "",
            }
        ]
        self.provider.generate.return_value = json.dumps(response)

        with self.assertRaises(RequirementsAnalysisError):
            self.analyzer.analyze(self.requirements)

    def test_provider_error_is_wrapped(self):
        self.provider.generate.side_effect = RuntimeError("Provider failed")

        with self.assertRaises(RequirementsAnalysisError):
            self.analyzer.analyze(self.requirements)

    def test_proposed_change_with_unknown_field_is_rejected(self):
        response = json.loads(json.dumps(self.valid_response))
        response["proposed_changes"][0]["field"] = "unknown_field"
        self.provider.generate.return_value = json.dumps(response)

        with self.assertRaises(RequirementsAnalysisError):
            self.analyzer.analyze(self.requirements)

    def test_proposed_change_with_wrong_current_value_is_rejected(self):
        response = json.loads(json.dumps(self.valid_response))
        response["proposed_changes"][0]["current_value"] = "Wrong value"
        self.provider.generate.return_value = json.dumps(response)

        with self.assertRaises(RequirementsAnalysisError):
            self.analyzer.analyze(self.requirements)

    def test_proposed_change_with_invalid_priority_is_rejected(self):
        response = json.loads(json.dumps(self.valid_response))
        response["proposed_changes"][0]["field"] = "priority"
        response["proposed_changes"][0]["current_value"] = "medium"
        response["proposed_changes"][0]["proposed_value"] = "urgent"
        self.provider.generate.return_value = json.dumps(response)

        with self.assertRaises(RequirementsAnalysisError):
            self.analyzer.analyze(self.requirements)

    def test_proposed_change_with_invalid_verification_method_is_rejected(self):
        response = json.loads(json.dumps(self.valid_response))
        response["proposed_changes"][0]["field"] = "verification_method"
        response["proposed_changes"][0]["current_value"] = "test"
        response["proposed_changes"][0]["proposed_value"] = "simulation"
        self.provider.generate.return_value = json.dumps(response)

        with self.assertRaises(RequirementsAnalysisError):
            self.analyzer.analyze(self.requirements)

    def test_duplicate_proposed_change_is_rejected(self):
        response = json.loads(json.dumps(self.valid_response))
        response["proposed_changes"].append(
            response["proposed_changes"][0].copy()
        )
        self.provider.generate.return_value = json.dumps(response)

        with self.assertRaises(RequirementsAnalysisError):
            self.analyzer.analyze(self.requirements)


if __name__ == "__main__":
    unittest.main()
