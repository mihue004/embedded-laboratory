import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from core.hardware_management.hardware_manager import (
    HardwareError,
    HardwareManager,
)
from core.hardware_management.hardware_version_manager import (
    HardwareVersionManager,
)


class TestHardwareVersionManager(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.manager = HardwareManager(
            Path(self.temp_dir.name) / "hardware.db"
        )
        self.manager.initialize_database()
        self.versions = HardwareVersionManager(self.manager)

        self.scope = {"suite_ids": ["TS-000001"]}
        self.inputs = {"test_cases": ["TC-000001"]}
        self.config_snapshot = {
            "devices": ["pico-1"],
            "assignments": [{"signal_id": 1, "device_id": "pico-1", "gpio": 2}],
        }

    def tearDown(self):
        self.temp_dir.cleanup()

    def create_analysis(self):
        return self.versions.create_analysis(
            "all",
            self.scope,
            self.inputs,
        )

    def test_fingerprint_is_deterministic(self):
        first = self.versions.fingerprint({"a": 1, "b": 2})
        second = self.versions.fingerprint({"b": 2, "a": 1})
        self.assertEqual(first, second)

    def test_fingerprint_changes_when_data_changes(self):
        first = self.versions.fingerprint({"value": 1})
        second = self.versions.fingerprint({"value": 2})
        self.assertNotEqual(first, second)

    def test_invalid_fingerprint_data_is_rejected(self):
        with self.assertRaises(HardwareError):
            self.versions.fingerprint({"value": float("nan")})

    def test_create_analysis_calculates_fingerprint(self):
        analysis = self.create_analysis()

        self.assertTrue(analysis["input_fingerprint"])
        self.assertTrue(
            self.versions.is_analysis_current(
                analysis["analysis_id"],
                self.inputs,
            )
        )

    def test_derived_analysis_remains_current_with_scope_metadata(self):
        parent = self.create_analysis()

        derived = self.manager.create_analysis_with_signals(
            scope_type=parent["scope_type"],
            scope_snapshot=parent["scope_snapshot"],
            input_fingerprint=parent["input_fingerprint"],
            input_snapshot=parent["input_snapshot"],
            buses=[],
            signals=[],
            derived_from_analysis_id=parent["analysis_id"],
        )

        self.assertTrue(
            self.versions.is_analysis_current(
                derived["analysis_id"],
                self.inputs,
            )
        )
        self.assertFalse(
            self.versions.is_analysis_current(
                derived["analysis_id"],
                {"test_cases": ["TC-CHANGED"]},
            )
        )

    def test_changed_input_invalidates_analysis(self):
        analysis = self.create_analysis()

        self.assertFalse(
            self.versions.is_analysis_current(
                analysis["analysis_id"],
                {"test_cases": ["TC-000002"]},
            )
        )

    def test_changed_scope_invalidates_analysis(self):
        analysis = self.create_analysis()

        self.assertFalse(
            self.versions.is_analysis_current(
                analysis["analysis_id"],
                self.inputs,
                scope_snapshot={"suite_ids": ["TS-000002"]},
            )
        )

    def test_create_configuration_calculates_fingerprint(self):
        analysis = self.create_analysis()
        config = self.versions.create_configuration(
            analysis["analysis_id"],
            self.config_snapshot,
        )

        self.assertTrue(config["fingerprint"])
        self.assertTrue(
            self.versions.is_configuration_current(
                config["config_id"],
                self.config_snapshot,
            )
        )

    def test_changed_configuration_invalidates_version(self):
        analysis = self.create_analysis()
        config = self.versions.create_configuration(
            analysis["analysis_id"],
            self.config_snapshot,
        )

        self.assertFalse(
            self.versions.is_configuration_current(
                config["config_id"],
                {"devices": ["pico-2"]},
            )
        )

    def test_release_requires_current_analysis(self):
        analysis = self.create_analysis()
        config = self.versions.create_configuration(
            analysis["analysis_id"],
            self.config_snapshot,
        )

        with self.assertRaisesRegex(HardwareError, "outdated"):
            self.versions.approve_release(
                analysis["analysis_id"],
                config["config_id"],
                {},
                [],
                {"test_cases": ["TC-CHANGED"]},
                self.config_snapshot,
                "test-user",
            )

    def test_release_requires_matching_configuration_snapshot(self):
        analysis = self.create_analysis()
        config = self.versions.create_configuration(
            analysis["analysis_id"],
            self.config_snapshot,
        )

        with self.assertRaisesRegex(HardwareError, "outdated"):
            self.versions.approve_release(
                analysis["analysis_id"],
                config["config_id"],
                {},
                [],
                self.inputs,
                {"devices": ["pico-2"]},
                "test-user",
            )

    def test_release_rejects_configuration_from_other_analysis(self):
        first = self.create_analysis()
        second = self.versions.create_analysis(
            "all",
            self.scope,
            {"test_cases": ["TC-000002"]},
        )
        config = self.versions.create_configuration(
            first["analysis_id"],
            self.config_snapshot,
        )

        with self.assertRaisesRegex(HardwareError, "does not belong"):
            self.versions.approve_release(
                second["analysis_id"],
                config["config_id"],
                {},
                [],
                {"test_cases": ["TC-000002"]},
                self.config_snapshot,
                "test-user",
            )

    def test_release_validation_failure_prevents_approval(self):
        analysis = self.create_analysis()
        config = self.versions.create_configuration(
            analysis["analysis_id"],
            self.config_snapshot,
        )

        with self.assertRaises(HardwareError):
            self.versions.approve_release(
                analysis["analysis_id"],
                config["config_id"],
                {},
                [],
                self.inputs,
                self.config_snapshot,
                "test-user",
            )

    def test_missing_release_is_not_current(self):
        result = self.versions.check_release_current(
            "HR-999999",
            self.inputs,
            self.config_snapshot,
        )

        self.assertFalse(result["valid"])
        self.assertEqual(result["reason"], "release_not_found")

    def test_release_rejects_missing_device_configuration(self):
        analysis = self.create_analysis()
        config = self.versions.create_configuration(
            analysis["analysis_id"],
            self.config_snapshot,
        )

        with self.assertRaisesRegex(
            HardwareError, "No live Pico device configurations"
        ):
            self.versions.approve_release(
                analysis["analysis_id"],
                config["config_id"],
                {},
                [],
                self.inputs,
                self.config_snapshot,
                "test-user",
            )

    def test_release_rejects_missing_physical_connection(self):
        analysis = self.create_analysis()
        signal = self.manager.create_signal(
            analysis_id=analysis["analysis_id"],
            name="test-signal",
            signal_type="digital",
            direction="input",
        )

        device_configs = [{
            "device_id": "pico-1",
            "device_config": {"config_version": 5},
            "firmware_version": "0.1.0",
            "config_version": 5,
        }]
        assignments = [{
            "signal_id": signal["signal_id"],
            "device_id": "pico-1",
            "gpio": 2,
            "function": 1,
            "function_name": "gpio_input",
            "peripheral_instance": None,
            "bus_id": None,
        }]

        config = self.versions.create_configuration(
            analysis["analysis_id"],
            self.config_snapshot,
            device_configs=device_configs,
            pin_assignments=assignments,
            connections=[],
        )

        with self.assertRaisesRegex(
            HardwareError, "physical DUT connection"
        ):
            self.versions.approve_release(
                analysis["analysis_id"],
                config["config_id"],
                {},
                assignments,
                self.inputs,
                self.config_snapshot,
                "test-user",
            )

    def test_release_rejects_assignments_different_from_persisted(self):
        analysis = self.create_analysis()
        signal = self.manager.create_signal(
            analysis_id=analysis["analysis_id"],
            name="test-signal",
            signal_type="digital",
            direction="input",
        )

        device_configs = [{
            "device_id": "pico-1",
            "device_config": {"config_version": 5},
            "firmware_version": "0.1.0",
            "config_version": 5,
        }]
        stored_assignments = [{
            "signal_id": signal["signal_id"],
            "device_id": "pico-1",
            "gpio": 2,
            "function": 1,
            "function_name": "gpio_input",
            "peripheral_instance": None,
            "bus_id": None,
        }]
        connections = [{
            "signal_id": signal["signal_id"],
            "device_id": "pico-1",
            "gpio": 2,
            "dut_pin": "DUT-1",
        }]

        config = self.versions.create_configuration(
            analysis["analysis_id"],
            self.config_snapshot,
            device_configs=device_configs,
            pin_assignments=stored_assignments,
            connections=connections,
        )

        supplied_assignments = [
            {**stored_assignments[0], "gpio": 3}
        ]

        with self.assertRaisesRegex(
            HardwareError, "differ from persisted"
        ):
            self.versions.approve_release(
                analysis["analysis_id"],
                config["config_id"],
                {},
                supplied_assignments,
                self.inputs,
                self.config_snapshot,
                "test-user",
            )


    def create_ready_release(self, live_configuration=None):
        analysis = self.create_analysis()

        signal = self.manager.create_signal(
            analysis_id=analysis["analysis_id"],
            name="test-signal",
            signal_type="digital",
            direction="input",
        )

        device_configuration = {"config_version": 5}

        device_configs = [{
            "device_id": "pico-1",
            "device_config": device_configuration,
            "firmware_version": "0.1.0",
            "config_version": 5,
        }]

        assignments = [{
            "signal_id": signal["signal_id"],
            "device_id": "pico-1",
            "gpio": 2,
            "function": 1,
            "function_name": "gpio_input",
            "peripheral_instance": None,
            "bus_id": None,
        }]

        connections = [{
            "signal_id": signal["signal_id"],
            "device_id": "pico-1",
            "gpio": 2,
            "dut_pin": "DUT-1",
        }]

        validator = Mock()
        validator.validate.return_value = {"valid": True}

        device_safety = Mock()
        device_safety.EXPECTED_FIRMWARE = "0.1.0"
        device_safety.EXPECTED_CONFIG = 5
        device_safety.read_configuration.return_value = (
            live_configuration
            if live_configuration is not None
            else device_configuration
        )

        versions = HardwareVersionManager(
            self.manager,
            validator=validator,
            device_safety=device_safety,
        )

        config_snapshot = {
            **self.config_snapshot,
            "current_device_configs": {
                "pico-1": device_configuration,
            },
        }

        config = versions.create_configuration(
            analysis["analysis_id"],
            config_snapshot,
            device_configs=device_configs,
            pin_assignments=assignments,
            connections=connections,
        )

        plan = {
            "devices": [{"device_id": "pico-1"}],
            "assignments": assignments,
        }

        return (
            versions,
            analysis,
            config,
            plan,
            assignments,
            device_safety,
        )

    def test_complete_live_configuration_can_be_released(self):
        (
            versions,
            analysis,
            config,
            plan,
            assignments,
            device_safety,
        ) = self.create_ready_release()

        release = versions.approve_release(
            analysis["analysis_id"],
            config["config_id"],
            plan,
            assignments,
            self.inputs,
            config["config_snapshot"],
            "test-user",
        )

        self.assertTrue(release["release_id"].startswith("HR-"))
        device_safety.read_configuration.assert_called_once_with("pico-1")

    def test_release_rejects_live_configuration_mismatch(self):
        (
            versions,
            analysis,
            config,
            plan,
            assignments,
            device_safety,
        ) = self.create_ready_release(
            live_configuration={"config_version": 4}
        )

        with self.assertRaisesRegex(
            HardwareError, "Live configuration mismatch"
        ):
            versions.approve_release(
                analysis["analysis_id"],
                config["config_id"],
                plan,
                assignments,
                self.inputs,
                config["config_snapshot"],
                "test-user",
            )

    def test_live_configuration_drift_invalidates_release(self):
        (
            versions,
            analysis,
            config,
            plan,
            assignments,
            device_safety,
        ) = self.create_ready_release()

        release = versions.approve_release(
            analysis["analysis_id"],
            config["config_id"],
            plan,
            assignments,
            self.inputs,
            config["config_snapshot"],
            "test-user",
        )

        device_safety.read_configuration.return_value = {
            "config_version": 4
        }

        result = versions.check_release_current(
            release["release_id"],
            self.inputs,
            config["config_snapshot"],
        )

        self.assertFalse(result["valid"])
        self.assertEqual(
            result["reason"],
            "live_device_verification_failed",
        )


    def test_configuration_fingerprint_is_independent_of_record_order(self):
        analysis = self.create_analysis()

        first_signal = self.manager.create_signal(
            analysis_id=analysis["analysis_id"],
            name="signal-1",
            signal_type="digital",
            direction="input",
        )
        second_signal = self.manager.create_signal(
            analysis_id=analysis["analysis_id"],
            name="signal-2",
            signal_type="digital",
            direction="input",
        )

        devices = [
            {
                "device_id": "pico-1",
                "device_config": {"config_version": 5},
                "firmware_version": "0.1.0",
                "config_version": 5,
            },
            {
                "device_id": "pico-2",
                "device_config": {"config_version": 5},
                "firmware_version": "0.1.0",
                "config_version": 5,
            },
        ]

        assignments = [
            {
                "signal_id": first_signal["signal_id"],
                "device_id": "pico-1",
                "gpio": 2,
                "function": 1,
            },
            {
                "signal_id": second_signal["signal_id"],
                "device_id": "pico-2",
                "gpio": 3,
                "function": 1,
            },
        ]

        connections = [
            {
                "signal_id": first_signal["signal_id"],
                "device_id": "pico-1",
                "gpio": 2,
                "dut_pin": "DUT-1",
            },
            {
                "signal_id": second_signal["signal_id"],
                "device_id": "pico-2",
                "gpio": 3,
                "dut_pin": "DUT-2",
            },
        ]

        first = self.versions.create_configuration(
            analysis["analysis_id"],
            self.config_snapshot,
            device_configs=devices,
            pin_assignments=assignments,
            connections=connections,
        )

        second = self.versions.create_configuration(
            analysis["analysis_id"],
            self.config_snapshot,
            device_configs=list(reversed(devices)),
            pin_assignments=list(reversed(assignments)),
            connections=list(reversed(connections)),
        )

        self.assertEqual(first["fingerprint"], second["fingerprint"])

    def test_configuration_fingerprint_includes_all_child_records(self):
        analysis = self.create_analysis()
        signal = self.manager.create_signal(
            analysis_id=analysis["analysis_id"],
            name="test-signal",
            signal_type="digital",
            direction="input",
        )

        device_configs = [{
            "device_id": "pico-1",
            "device_config": {"config_version": 5},
            "firmware_version": "0.1.0",
            "config_version": 5,
        }]

        assignments = [{
            "signal_id": signal["signal_id"],
            "device_id": "pico-1",
            "gpio": 2,
            "function": 1,
        }]

        connections = [{
            "signal_id": signal["signal_id"],
            "device_id": "pico-1",
            "gpio": 2,
            "dut_pin": "DUT-1",
        }]

        baseline = self.versions.create_configuration(
            analysis["analysis_id"],
            self.config_snapshot,
            device_configs=device_configs,
            pin_assignments=assignments,
            connections=connections,
        )

        changed_device = [{
            **device_configs[0],
            "device_config": {"config_version": 5, "pins": [2]},
        }]
        changed_assignment = [{
            **assignments[0],
            "function": 2,
        }]
        changed_connection = [{
            **connections[0],
            "dut_pin": "DUT-2",
        }]

        variants = [
            {
                "device_configs": changed_device,
                "pin_assignments": assignments,
                "connections": connections,
            },
            {
                "device_configs": device_configs,
                "pin_assignments": changed_assignment,
                "connections": connections,
            },
            {
                "device_configs": device_configs,
                "pin_assignments": assignments,
                "connections": changed_connection,
            },
        ]

        for variant in variants:
            with self.subTest(variant=variant):
                config = self.versions.create_configuration(
                    analysis["analysis_id"],
                    self.config_snapshot,
                    **variant,
                )
                self.assertNotEqual(
                    baseline["fingerprint"],
                    config["fingerprint"],
                )


if __name__ == "__main__":
    unittest.main()
