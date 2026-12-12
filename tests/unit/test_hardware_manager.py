"""Tests for the SQLite-based hardware manager."""

import sqlite3
import tempfile
import unittest
from pathlib import Path

from core.hardware_management.hardware_manager import (
    HardwareError,
    HardwareManager,
)


class TestHardwareManager(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "hardware.db"
        self.manager = HardwareManager(self.database_path)
        self.manager.initialize_database()

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_database_initialization_is_idempotent(self):
        self.manager.initialize_database()

        self.assertTrue(self.database_path.is_file())
        self.assertEqual(
            self.manager.get_database_info()["schema_version"],
            1,
        )

    def test_initial_database_is_empty(self):
        self.assertEqual(
            self.manager.get_database_info(),
            {
                "schema_version": 1,
                "analysis_count": 0,
                "configuration_count": 0,
                "release_count": 0,
            },
        )

    def test_required_tables_exist(self):
        with sqlite3.connect(self.database_path) as connection:
            tables = {
                row[0]
                for row in connection.execute("""
                    SELECT name FROM sqlite_master
                    WHERE type = 'table'
                """)
            }

        expected = {
            "hardware_analyses",
            "hardware_buses",
            "hardware_signals",
            "hardware_signal_sources",
            "hardware_configurations",
            "hardware_device_configs",
            "hardware_pin_assignments",
            "hardware_connections",
            "hardware_releases",
            "metadata",
        }

        self.assertTrue(expected.issubset(tables))

    def test_database_enables_foreign_keys(self):
        with self.manager._connect() as connection:
            enabled = connection.execute(
                "PRAGMA foreign_keys"
            ).fetchone()[0]

        self.assertEqual(enabled, 1)

    def test_analysis_records_are_immutable(self):
        with self.manager._connect() as connection:
            connection.execute("""
                INSERT INTO hardware_analyses (
                    analysis_id, scope_type, scope_snapshot,
                    input_fingerprint, input_snapshot,
                    created_at, created_by
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                "HA-000001",
                "all",
                "{}",
                "fingerprint",
                "{}",
                self.manager._now(),
                "manual",
            ))

        with self.assertRaises(sqlite3.IntegrityError):
            with self.manager._connect() as connection:
                connection.execute("""
                    UPDATE hardware_analyses
                    SET input_fingerprint = ?
                    WHERE analysis_id = ?
                """, ("changed", "HA-000001"))

    def test_configuration_records_are_immutable(self):
        with self.manager._connect() as connection:
            connection.execute("""
                INSERT INTO hardware_analyses (
                    analysis_id, scope_type, scope_snapshot,
                    input_fingerprint, input_snapshot,
                    created_at, created_by
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                "HA-000001", "all", "{}", "fingerprint",
                "{}", self.manager._now(), "manual",
            ))
            connection.execute("""
                INSERT INTO hardware_configurations (
                    config_id, analysis_id, config_snapshot,
                    fingerprint, created_at, created_by
                ) VALUES (?, ?, ?, ?, ?, ?)
            """, (
                "HC-000001", "HA-000001", "{}",
                "fingerprint", self.manager._now(), "manual",
            ))

        with self.assertRaises(sqlite3.IntegrityError):
            with self.manager._connect() as connection:
                connection.execute("""
                    UPDATE hardware_configurations
                    SET fingerprint = ?
                    WHERE config_id = ?
                """, ("changed", "HC-000001"))

    def test_release_records_are_immutable(self):
        with self.manager._connect() as connection:
            connection.execute("""
                INSERT INTO hardware_analyses (
                    analysis_id, scope_type, scope_snapshot,
                    input_fingerprint, input_snapshot,
                    created_at, created_by
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                "HA-000001", "all", "{}", "fingerprint",
                "{}", self.manager._now(), "manual",
            ))
            connection.execute("""
                INSERT INTO hardware_configurations (
                    config_id, analysis_id, config_snapshot,
                    fingerprint, created_at, created_by
                ) VALUES (?, ?, ?, ?, ?, ?)
            """, (
                "HC-000001", "HA-000001", "{}",
                "fingerprint", self.manager._now(), "manual",
            ))
            connection.execute("""
                INSERT INTO hardware_releases (
                    release_id, analysis_id, config_id,
                    release_fingerprint, approved_at, approved_by
                ) VALUES (?, ?, ?, ?, ?, ?)
            """, (
                "HR-000001", "HA-000001", "HC-000001",
                "fingerprint", self.manager._now(), "user",
            ))

        with self.assertRaises(sqlite3.IntegrityError):
            with self.manager._connect() as connection:
                connection.execute("""
                    UPDATE hardware_releases
                    SET approved_by = ?
                    WHERE release_id = ?
                """, ("other", "HR-000001"))

    def test_duplicate_gpio_assignment_is_rejected(self):
        with self.manager._connect() as connection:
            connection.execute("""
                INSERT INTO hardware_analyses (
                    analysis_id, scope_type, scope_snapshot,
                    input_fingerprint, input_snapshot,
                    created_at, created_by
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                "HA-000001", "all", "{}", "fingerprint",
                "{}", self.manager._now(), "manual",
            ))
            connection.execute("""
                INSERT INTO hardware_signals (
                    analysis_id, name, signal_type, direction
                ) VALUES (?, ?, ?, ?)
            """, ("HA-000001", "RESET", "digital", "input"))
            connection.execute("""
                INSERT INTO hardware_signals (
                    analysis_id, name, signal_type, direction
                ) VALUES (?, ?, ?, ?)
            """, ("HA-000001", "ENABLE", "digital", "input"))
            connection.execute("""
                INSERT INTO hardware_configurations (
                    config_id, analysis_id, config_snapshot,
                    fingerprint, created_at, created_by
                ) VALUES (?, ?, ?, ?, ?, ?)
            """, (
                "HC-000001", "HA-000001", "{}",
                "fingerprint", self.manager._now(), "manual",
            ))
            signals = connection.execute(
                "SELECT signal_id FROM hardware_signals ORDER BY signal_id"
            ).fetchall()

            connection.execute("""
                INSERT INTO hardware_pin_assignments (
                    config_id, signal_id, device_id, gpio, function
                ) VALUES (?, ?, ?, ?, ?)
            """, (
                "HC-000001", signals[0]["signal_id"], "pico-1", 5, 1,
            ))

            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute("""
                    INSERT INTO hardware_pin_assignments (
                        config_id, signal_id, device_id, gpio, function
                    ) VALUES (?, ?, ?, ?, ?)
                """, (
                    "HC-000001", signals[1]["signal_id"], "pico-1", 5, 1,
                ))

    def test_duplicate_dut_signal_assignment_is_rejected(self):
        with self.manager._connect() as connection:
            connection.execute("""
                INSERT INTO hardware_analyses (
                    analysis_id, scope_type, scope_snapshot,
                    input_fingerprint, input_snapshot,
                    created_at, created_by
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                "HA-000001", "all", "{}", "fingerprint",
                "{}", self.manager._now(), "manual",
            ))
            connection.execute("""
                INSERT INTO hardware_signals (
                    analysis_id, name, signal_type, direction
                ) VALUES (?, ?, ?, ?)
            """, ("HA-000001", "RESET", "digital", "input"))
            connection.execute("""
                INSERT INTO hardware_configurations (
                    config_id, analysis_id, config_snapshot,
                    fingerprint, created_at, created_by
                ) VALUES (?, ?, ?, ?, ?, ?)
            """, (
                "HC-000001", "HA-000001", "{}",
                "fingerprint", self.manager._now(), "manual",
            ))
            signal_id = connection.execute(
                "SELECT signal_id FROM hardware_signals"
            ).fetchone()[0]

            connection.execute("""
                INSERT INTO hardware_pin_assignments (
                    config_id, signal_id, device_id, gpio, function
                ) VALUES (?, ?, ?, ?, ?)
            """, (
                "HC-000001", signal_id, "pico-1", 5, 1,
            ))

            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute("""
                    INSERT INTO hardware_pin_assignments (
                        config_id, signal_id, device_id, gpio, function
                    ) VALUES (?, ?, ?, ?, ?)
                """, (
                    "HC-000001", signal_id, "pico-2", 6, 1,
                ))

    def test_json_serialization_rejects_invalid_data(self):
        with self.assertRaises(HardwareError):
            self.manager._json({"invalid": object()})


if __name__ == "__main__":
    unittest.main()
