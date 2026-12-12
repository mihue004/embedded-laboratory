"""Lifecycle tests for hardware analyses, configurations and releases."""

import tempfile
import unittest
from pathlib import Path

from core.hardware_management.hardware_manager import (
    HardwareError,
    HardwareManager,
)


class TestHardwareManagerLifecycle(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.manager = HardwareManager(
            Path(self.temp_dir.name) / "hardware.db"
        )
        self.manager.initialize_database()

    def tearDown(self):
        self.temp_dir.cleanup()

    def create_analysis(self, **overrides):
        data = {
            "scope_type": "all",
            "scope_snapshot": {"suite_ids": ["TS-000001"]},
            "input_fingerprint": "input-hash-1",
            "input_snapshot": {"test_cases": ["TC-000001"]},
        }
        data.update(overrides)
        return self.manager.create_analysis(**data)

    def create_configuration(self, analysis_id, **overrides):
        data = {
            "analysis_id": analysis_id,
            "config_snapshot": {"devices": ["pico-1"]},
            "fingerprint": "config-hash-1",
        }
        data.update(overrides)
        return self.manager.create_configuration(**data)

    def test_create_analysis_assigns_sequential_id(self):
        first = self.create_analysis()
        second = self.create_analysis(
            input_fingerprint="input-hash-2"
        )

        self.assertEqual(first["analysis_id"], "HA-000001")
        self.assertEqual(second["analysis_id"], "HA-000002")
        self.assertEqual(first["status"], "draft")

    def test_analysis_snapshot_is_restored_as_json(self):
        created = self.create_analysis()

        result = self.manager.get_analysis(created["analysis_id"])

        self.assertEqual(
            result["scope_snapshot"],
            {"suite_ids": ["TS-000001"]},
        )
        self.assertEqual(
            result["input_snapshot"],
            {"test_cases": ["TC-000001"]},
        )

    def test_selected_scope_must_not_be_empty(self):
        with self.assertRaises(HardwareError):
            self.create_analysis(
                scope_type="selected",
                scope_snapshot=[],
            )

    def test_invalid_scope_is_rejected(self):
        with self.assertRaises(HardwareError):
            self.create_analysis(scope_type="unknown")

    def test_missing_analysis_returns_none(self):
        self.assertIsNone(self.manager.get_analysis("HA-999999"))

    def test_create_configuration_assigns_sequential_id(self):
        analysis = self.create_analysis()

        first = self.create_configuration(analysis["analysis_id"])
        second = self.create_configuration(
            analysis["analysis_id"],
            fingerprint="config-hash-2",
        )

        self.assertEqual(first["config_id"], "HC-000001")
        self.assertEqual(second["config_id"], "HC-000002")
        self.assertEqual(first["status"], "draft")

    def test_configuration_requires_existing_analysis(self):
        with self.assertRaises(HardwareError):
            self.create_configuration("HA-999999")

    def test_configuration_parent_must_exist(self):
        analysis = self.create_analysis()

        with self.assertRaises(HardwareError):
            self.create_configuration(
                analysis["analysis_id"],
                parent_config_id="HC-999999",
            )

    def test_configuration_snapshot_is_restored_as_json(self):
        analysis = self.create_analysis()
        created = self.create_configuration(analysis["analysis_id"])

        result = self.manager.get_configuration(created["config_id"])

        self.assertEqual(
            result["config_snapshot"],
            {"devices": ["pico-1"]},
        )
        self.assertEqual(result["pin_assignments"], [])
        self.assertEqual(result["connections"], [])

    def test_missing_configuration_returns_none(self):
        self.assertIsNone(
            self.manager.get_configuration("HC-999999")
        )

    def test_create_release_assigns_sequential_id(self):
        analysis = self.create_analysis()
        config = self.create_configuration(analysis["analysis_id"])

        release = self.manager.create_release(
            analysis["analysis_id"],
            config["config_id"],
            "release-hash-1",
            "test-user",
        )

        self.assertEqual(release["release_id"], "HR-000001")
        self.assertEqual(release["analysis_id"], analysis["analysis_id"])
        self.assertEqual(release["config_id"], config["config_id"])
        self.assertEqual(release["approved_by"], "test-user")

    def test_release_rejects_configuration_from_other_analysis(self):
        first = self.create_analysis()
        second = self.create_analysis(
            input_fingerprint="input-hash-2"
        )
        config = self.create_configuration(first["analysis_id"])

        with self.assertRaises(HardwareError):
            self.manager.create_release(
                second["analysis_id"],
                config["config_id"],
                "release-hash",
                "test-user",
            )

    def test_duplicate_release_is_rejected(self):
        analysis = self.create_analysis()
        config = self.create_configuration(analysis["analysis_id"])

        self.manager.create_release(
            analysis["analysis_id"],
            config["config_id"],
            "release-hash-1",
            "test-user",
        )

        with self.assertRaises(HardwareError):
            self.manager.create_release(
                analysis["analysis_id"],
                config["config_id"],
                "release-hash-2",
                "test-user",
            )

    def test_release_requires_approving_user(self):
        analysis = self.create_analysis()
        config = self.create_configuration(analysis["analysis_id"])

        with self.assertRaises(HardwareError):
            self.manager.create_release(
                analysis["analysis_id"],
                config["config_id"],
                "release-hash",
                " ",
            )

    def test_missing_release_returns_none(self):
        self.assertIsNone(self.manager.get_release("HR-999999"))


if __name__ == "__main__":
    unittest.main()
