"""Database integrity tests for hardware configurations and assignments."""

import sqlite3
import tempfile
import unittest
from pathlib import Path

from core.hardware_management.hardware_manager import (
    HardwareError,
    HardwareManager,
)


class TestHardwareIntegrity(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.manager = HardwareManager(
            Path(self.temp_dir.name) / "hardware.db"
        )
        self.manager.initialize_database()

    def tearDown(self):
        self.temp_dir.cleanup()

    def create_analysis(self, fingerprint):
        return self.manager.create_analysis(
            scope_type="all",
            scope_snapshot={"suite_ids": ["TS-000001"]},
            input_fingerprint=fingerprint,
            input_snapshot={"test_cases": ["TC-000001"]},
        )

    def create_configuration(self, analysis_id, parent_config_id=None):
        return self.manager.create_configuration(
            analysis_id=analysis_id,
            config_snapshot={"devices": ["pico-1"]},
            fingerprint="config-hash",
            parent_config_id=parent_config_id,
        )

    def create_signal(self, analysis_id, name="signal"):
        return self.manager.create_signal(
            analysis_id=analysis_id,
            name=name,
            signal_type="digital",
            direction="input",
        )

    def insert_assignment(
        self, config_id, signal_id, device_id="pico-1", gpio=2
    ):
        with self.manager._connect() as connection:
            connection.execute("""
                INSERT INTO hardware_pin_assignments (
                    config_id, signal_id, device_id, gpio, function
                ) VALUES (?, ?, ?, ?, ?)
            """, (config_id, signal_id, device_id, gpio, 1))

    def test_parent_configuration_must_belong_to_same_analysis(self):
        first = self.create_analysis("input-1")
        second = self.create_analysis("input-2")
        parent = self.create_configuration(second["analysis_id"])

        with self.assertRaises(HardwareError):
            self.create_configuration(
                first["analysis_id"],
                parent_config_id=parent["config_id"],
            )

    def test_database_rejects_cross_analysis_parent(self):
        first = self.create_analysis("input-1")
        second = self.create_analysis("input-2")
        parent = self.create_configuration(second["analysis_id"])

        with self.assertRaises(sqlite3.IntegrityError):
            with self.manager._connect() as connection:
                connection.execute("""
                    INSERT INTO hardware_configurations (
                        config_id, analysis_id, parent_config_id,
                        config_snapshot, fingerprint, created_at, created_by
                    ) VALUES (?, ?, ?, '{}', ?, ?, ?)
                """, (
                    "HC-TEST-1",
                    first["analysis_id"],
                    parent["config_id"],
                    "fingerprint",
                    "2026-01-01T00:00:00",
                    "manual",
                ))

    def test_pin_assignment_rejects_signal_from_other_analysis(self):
        first = self.create_analysis("input-1")
        second = self.create_analysis("input-2")
        config = self.create_configuration(first["analysis_id"])
        signal = self.create_signal(second["analysis_id"])

        with self.assertRaises(sqlite3.IntegrityError):
            self.insert_assignment(
                config["config_id"], signal["signal_id"]
            )

    def test_valid_pin_assignment_is_allowed(self):
        analysis = self.create_analysis("input-1")
        config = self.create_configuration(analysis["analysis_id"])
        signal = self.create_signal(analysis["analysis_id"])

        self.insert_assignment(
            config["config_id"], signal["signal_id"]
        )

        result = self.manager.get_configuration(config["config_id"])
        self.assertEqual(len(result["pin_assignments"]), 1)

    def test_connection_requires_matching_assignment(self):
        analysis = self.create_analysis("input-1")
        config = self.create_configuration(analysis["analysis_id"])
        signal = self.create_signal(analysis["analysis_id"])

        with self.assertRaises(sqlite3.IntegrityError):
            with self.manager._connect() as connection:
                connection.execute("""
                    INSERT INTO hardware_connections (
                        config_id, signal_id, device_id, gpio, dut_pin
                    ) VALUES (?, ?, ?, ?, ?)
                """, (
                    config["config_id"],
                    signal["signal_id"],
                    "pico-1",
                    2,
                    "DUT-1",
                ))

    def test_connection_must_match_device_and_gpio(self):
        analysis = self.create_analysis("input-1")
        config = self.create_configuration(analysis["analysis_id"])
        signal = self.create_signal(analysis["analysis_id"])

        self.insert_assignment(
            config["config_id"], signal["signal_id"],
            device_id="pico-1", gpio=2,
        )

        with self.assertRaises(sqlite3.IntegrityError):
            with self.manager._connect() as connection:
                connection.execute("""
                    INSERT INTO hardware_connections (
                        config_id, signal_id, device_id, gpio, dut_pin
                    ) VALUES (?, ?, ?, ?, ?)
                """, (
                    config["config_id"],
                    signal["signal_id"],
                    "pico-2",
                    3,
                    "DUT-1",
                ))

    def test_matching_connection_is_allowed(self):
        analysis = self.create_analysis("input-1")
        config = self.create_configuration(analysis["analysis_id"])
        signal = self.create_signal(analysis["analysis_id"])

        self.insert_assignment(
            config["config_id"], signal["signal_id"],
            device_id="pico-1", gpio=2,
        )

        with self.manager._connect() as connection:
            connection.execute("""
                INSERT INTO hardware_connections (
                    config_id, signal_id, device_id, gpio, dut_pin
                ) VALUES (?, ?, ?, ?, ?)
            """, (
                config["config_id"],
                signal["signal_id"],
                "pico-1",
                2,
                "DUT-1",
            ))

        result = self.manager.get_configuration(config["config_id"])
        self.assertEqual(len(result["connections"]), 1)

    def test_duplicate_dut_pin_is_rejected(self):
        analysis = self.create_analysis("input-1")
        config = self.create_configuration(analysis["analysis_id"])
        first = self.create_signal(analysis["analysis_id"], "signal-1")
        second = self.create_signal(analysis["analysis_id"], "signal-2")

        self.insert_assignment(config["config_id"], first["signal_id"], gpio=2)
        self.insert_assignment(config["config_id"], second["signal_id"], gpio=3)

        with self.manager._connect() as connection:
            connection.execute("""
                INSERT INTO hardware_connections (
                    config_id, signal_id, device_id, gpio, dut_pin
                ) VALUES (?, ?, ?, ?, ?)
            """, (config["config_id"], first["signal_id"], "pico-1", 2, "DUT-1"))

            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute("""
                    INSERT INTO hardware_connections (
                        config_id, signal_id, device_id, gpio, dut_pin
                    ) VALUES (?, ?, ?, ?, ?)
                """, (config["config_id"], second["signal_id"], "pico-1", 3, "dut-1"))

    def test_empty_dut_pin_is_rejected(self):
        analysis = self.create_analysis("input-1")
        config = self.create_configuration(analysis["analysis_id"])
        signal = self.create_signal(analysis["analysis_id"])

        self.insert_assignment(config["config_id"], signal["signal_id"])

        with self.assertRaises(sqlite3.IntegrityError):
            with self.manager._connect() as connection:
                connection.execute("""
                    INSERT INTO hardware_connections (
                        config_id, signal_id, device_id, gpio, dut_pin
                    ) VALUES (?, ?, ?, ?, ?)
                """, (config["config_id"], signal["signal_id"], "pico-1", 2, " "))

    def test_device_configuration_cannot_be_updated(self):
        analysis = self.create_analysis("input-1")
        config = self.create_configuration(analysis["analysis_id"])

        with self.manager._connect() as connection:
            connection.execute("""
                INSERT INTO hardware_device_configs (
                    config_id, device_id, device_config,
                    firmware_version, config_version
                ) VALUES (?, ?, ?, ?, ?)
            """, (config["config_id"], "pico-1", "{}", "0.1.0", 5))

            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute("""
                    UPDATE hardware_device_configs
                    SET firmware_version = ?
                    WHERE config_id = ? AND device_id = ?
                """, ("0.2.0", config["config_id"], "pico-1"))

    def test_device_configuration_cannot_be_deleted(self):
        analysis = self.create_analysis("input-1")
        config = self.create_configuration(analysis["analysis_id"])

        with self.manager._connect() as connection:
            connection.execute("""
                INSERT INTO hardware_device_configs (
                    config_id, device_id, device_config,
                    firmware_version, config_version
                ) VALUES (?, ?, ?, ?, ?)
            """, (config["config_id"], "pico-1", "{}", "0.1.0", 5))

            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute("""
                    DELETE FROM hardware_device_configs
                    WHERE config_id = ? AND device_id = ?
                """, (config["config_id"], "pico-1"))

    def test_release_database_rejects_cross_analysis_configuration(self):
        first = self.create_analysis("input-1")
        second = self.create_analysis("input-2")
        config = self.create_configuration(second["analysis_id"])

        with self.assertRaises(sqlite3.IntegrityError):
            with self.manager._connect() as connection:
                connection.execute("""
                    INSERT INTO hardware_releases (
                        release_id, analysis_id, config_id,
                        release_fingerprint, approved_at, approved_by
                    ) VALUES (?, ?, ?, ?, ?, ?)
                """, (
                    "HR-TEST-1",
                    first["analysis_id"],
                    config["config_id"],
                    "release-hash",
                    "2026-01-01T00:00:00",
                    "tester",
                ))


    def test_configuration_creation_rolls_back_all_records_on_connection_error(self):
        analysis = self.create_analysis("input-1")
        signal = self.create_signal(analysis["analysis_id"])

        with self.assertRaises(sqlite3.IntegrityError):
            self.manager.create_configuration(
                analysis_id=analysis["analysis_id"],
                config_snapshot={"devices": ["pico-1"]},
                fingerprint="rollback-test",
                device_configs=[{
                    "device_id": "pico-1",
                    "device_config": {"config_version": 5},
                    "firmware_version": "0.1.0",
                    "config_version": 5,
                }],
                pin_assignments=[{
                    "signal_id": signal["signal_id"],
                    "device_id": "pico-1",
                    "gpio": 2,
                    "function": 1,
                }],
                connections=[{
                    "signal_id": signal["signal_id"],
                    "device_id": "pico-1",
                    "gpio": 3,
                    "dut_pin": "DUT-1",
                }],
            )

        with self.manager._connect() as connection:
            count = connection.execute(
                "SELECT COUNT(*) FROM hardware_configurations"
            ).fetchone()[0]

        self.assertEqual(count, 0)

    def test_analysis_and_signals_are_rolled_back_together(self):
        parent = self.create_analysis("input-1")

        with self.assertRaises(KeyError):
            self.manager.create_analysis_with_signals(
                scope_type="all",
                scope_snapshot={"suite_ids": ["TS-000001"]},
                input_fingerprint="input-1",
                input_snapshot={"test_cases": ["TC-000001"]},
                buses=[{
                    "name": "SPI1",
                    "bus_type": "spi",
                    "attributes": {},
                }],
                signals=[{
                    "name": "MOSI",
                    "description": "",
                    "dut_pin": "",
                    "signal_type": "digital",
                    "direction": "input",
                    "voltage_min": None,
                    "voltage_max": None,
                    "bus_name": "SPI1",
                    "attributes": {},
                    "sources": [{}],
                }],
                derived_from_analysis_id=parent["analysis_id"],
            )

        with self.manager._connect() as connection:
            analyses = connection.execute(
                "SELECT COUNT(*) FROM hardware_analyses"
            ).fetchone()[0]
            buses = connection.execute(
                "SELECT COUNT(*) FROM hardware_buses"
            ).fetchone()[0]
            signals = connection.execute(
                "SELECT COUNT(*) FROM hardware_signals"
            ).fetchone()[0]

        self.assertEqual(analyses, 1)
        self.assertEqual(buses, 0)
        self.assertEqual(signals, 0)

    def create_derived_analysis(self, parent):
        return self.manager.create_analysis_with_signals(
            scope_type=parent["scope_type"],
            scope_snapshot=parent["scope_snapshot"],
            input_fingerprint=parent["input_fingerprint"],
            input_snapshot=parent["input_snapshot"],
            buses=[],
            signals=[],
            derived_from_analysis_id=parent["analysis_id"],
        )

    def test_empty_signal_analysis_can_only_be_created_once(self):
        parent = self.create_analysis("input-1")

        child = self.create_derived_analysis(parent)

        self.assertEqual(
            child["scope_snapshot"]["derived_from_analysis_id"],
            parent["analysis_id"],
        )
        self.assertTrue(
            child["scope_snapshot"]["signal_analysis_completed"]
        )
        self.assertEqual(child["signals"], [])
        self.assertEqual(child["buses"], [])

        with self.assertRaises(HardwareError):
            self.create_derived_analysis(parent)

        self.assertTrue(
            self.manager.has_derived_analysis(parent["analysis_id"])
        )

    def test_derived_analysis_must_use_parent_snapshot(self):
        parent = self.create_analysis("input-1")

        with self.assertRaises(HardwareError):
            self.manager.create_analysis_with_signals(
                scope_type=parent["scope_type"],
                scope_snapshot=parent["scope_snapshot"],
                input_fingerprint="different-fingerprint",
                input_snapshot=parent["input_snapshot"],
                buses=[],
                signals=[],
                derived_from_analysis_id=parent["analysis_id"],
            )

        self.assertFalse(
            self.manager.has_derived_analysis(parent["analysis_id"])
        )

if __name__ == "__main__":
    unittest.main()
