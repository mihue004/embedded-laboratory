import unittest

from core.orchestrator.hardware_signal_analyzer import (
    HardwareSignalAnalyzer,
    HardwareSignalAnalysisError,
)


class FakeProvider:
    def __init__(self, response):
        self.response = response

    def generate(self, prompt):
        self.prompt = prompt
        return self.response


def snapshot():
    return {
        "project_id": "test-project",
        "scope_type": "selected",
        "suites": [{"suite_id": "TS-000001"}],
        "test_cases": [{
            "test_case_id": "TC-000001",
            "suite_ids": ["TS-000001"],
            "requirement_ids": ["REQ-000001"],
        }],
        "requirements": [{"requirement_id": "REQ-000001"}],
    }


def proposal():
    return {
        "buses": [{
            "name": "SPI1",
            "bus_type": "spi",
            "attributes": {},
        }],
        "signals": [{
            "name": "MOSI",
            "description": "Datenleitung zum DUT",
            "dut_pin": "",
            "signal_type": "digital",
            "direction": "input",
            "voltage_min": None,
            "voltage_max": None,
            "bus_name": "SPI1",
            "attributes": {"bus_role": "mosi"},
            "sources": [{
                "suite_id": "TS-000001",
                "test_case_id": "TC-000001",
                "requirement_id": "REQ-000001",
            }],
        }],
        "findings": [],
    }


class TestHardwareSignalAnalyzer(unittest.TestCase):

    def analyze(self, data=None, source=None):
        provider = FakeProvider(proposal() if data is None else data)
        analyzer = HardwareSignalAnalyzer(provider)
        return analyzer.analyze(snapshot()), provider

    def test_valid_proposal_is_accepted(self):
        result, provider = self.analyze()

        self.assertEqual(len(result["buses"]), 1)
        self.assertEqual(len(result["signals"]), 1)
        self.assertEqual(result["signals"][0]["name"], "MOSI")
        self.assertIn("test-project", provider.prompt)

    def test_empty_hardware_proposal_is_valid(self):
        data = {
            "buses": [],
            "signals": [],
            "findings": [],
        }

        result, _ = self.analyze(data)

        self.assertEqual(result["signals"], [])
        self.assertEqual(result["buses"], [])

    def test_unknown_suite_reference_is_rejected(self):
        data = proposal()
        data["signals"][0]["sources"][0]["suite_id"] = "TS-999999"

        with self.assertRaises(HardwareSignalAnalysisError):
            self.analyze(data)

    def test_unknown_test_case_reference_is_rejected(self):
        data = proposal()
        data["signals"][0]["sources"][0]["test_case_id"] = "TC-999999"

        with self.assertRaises(HardwareSignalAnalysisError):
            self.analyze(data)

    def test_unlinked_requirement_reference_is_rejected(self):
        data = proposal()
        data["signals"][0]["sources"][0]["requirement_id"] = "REQ-999999"

        with self.assertRaises(HardwareSignalAnalysisError):
            self.analyze(data)

    def test_test_case_must_belong_to_referenced_suite(self):
        data = proposal()
        data["signals"][0]["sources"][0]["suite_id"] = "TS-OTHER"

        with self.assertRaises(HardwareSignalAnalysisError):
            self.analyze(data)

    def test_duplicate_signal_names_are_rejected(self):
        data = proposal()
        data["signals"].append(dict(data["signals"][0]))

        with self.assertRaises(HardwareSignalAnalysisError):
            self.analyze(data)

    def test_unknown_bus_is_rejected(self):
        data = proposal()
        data["signals"][0]["bus_name"] = "UNKNOWN"

        with self.assertRaises(HardwareSignalAnalysisError):
            self.analyze(data)

    def test_invalid_direction_is_rejected(self):
        data = proposal()
        data["signals"][0]["direction"] = "wrong"

        with self.assertRaises(HardwareSignalAnalysisError):
            self.analyze(data)

    def test_invalid_voltage_range_is_rejected(self):
        data = proposal()
        data["signals"][0]["voltage_min"] = 5
        data["signals"][0]["voltage_max"] = 3

        with self.assertRaises(HardwareSignalAnalysisError):
            self.analyze(data)

    def test_invalid_json_is_rejected(self):
        provider = FakeProvider("not-json")
        analyzer = HardwareSignalAnalyzer(provider)

        with self.assertRaises(HardwareSignalAnalysisError):
            analyzer.analyze(snapshot())


if __name__ == "__main__":
    unittest.main()
