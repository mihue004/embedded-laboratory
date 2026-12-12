import sqlite3
import tempfile
import unittest
from pathlib import Path

from core.hardware_management.hardware_manager import HardwareError, HardwareManager


class TestHardwareSignalManagement(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.manager = HardwareManager(Path(self.temp_dir.name) / "hardware.db")
        self.manager.initialize_database()
        self.analysis = self.manager.create_analysis(
            scope_type="all",
            scope_snapshot={"suite_ids": ["TS-000001"]},
            input_fingerprint="input-hash",
            input_snapshot={"test_cases": ["TC-000001"]},
        )
        self.analysis_id = self.analysis["analysis_id"]

    def tearDown(self):
        self.temp_dir.cleanup()

    def create_bus(self, **overrides):
        data = {
            "analysis_id": self.analysis_id,
            "name": "SPI_0",
            "bus_type": "SPI",
            "attributes": {"mode": 0, "frequency_hz": 1000000},
        }
        data.update(overrides)
        return self.manager.create_bus(**data)

    def create_signal(self, **overrides):
        data = {
            "analysis_id": self.analysis_id,
            "name": "MOSI",
            "signal_type": "digital",
            "direction": "output",
            "dut_pin": "J1.1",
        }
        data.update(overrides)
        return self.manager.create_signal(**data)

    def test_bus_create_read_and_list(self):
        bus = self.create_bus()
        self.assertEqual(self.manager.get_bus(bus["bus_id"])["attributes"]["mode"], 0)
        self.assertEqual(len(self.manager.list_buses(self.analysis_id)), 1)

    def test_bus_requires_existing_analysis(self):
        with self.assertRaises(HardwareError):
            self.create_bus(analysis_id="HA-999999")

    def test_duplicate_bus_name_is_rejected(self):
        self.create_bus()
        with self.assertRaises(HardwareError):
            self.create_bus()

    def test_bus_attributes_must_be_object(self):
        with self.assertRaises(HardwareError):
            self.create_bus(attributes=["invalid"])

    def test_bus_is_immutable(self):
        bus = self.create_bus()
        for statement, params in [
            ("UPDATE hardware_buses SET name = ? WHERE bus_id = ?", ("X", bus["bus_id"])),
            ("DELETE FROM hardware_buses WHERE bus_id = ?", (bus["bus_id"],)),
        ]:
            with self.assertRaises(sqlite3.IntegrityError):
                with self.manager._connect() as connection:
                    connection.execute(statement, params)

    def test_signal_create_read_and_list(self):
        signal = self.create_signal(attributes={"pull": "up"})
        fetched = self.manager.get_signal(signal["signal_id"])
        self.assertEqual(fetched["attributes"], {"pull": "up"})
        self.assertEqual(len(self.manager.list_signals(self.analysis_id)), 1)

    def test_signal_can_be_assigned_to_bus(self):
        bus = self.create_bus()
        signal = self.create_signal(bus_id=bus["bus_id"])
        self.assertEqual(signal["bus_id"], bus["bus_id"])
        self.assertEqual(len(self.manager.get_bus(bus["bus_id"])["signals"]), 1)

    def test_signal_cannot_use_bus_from_another_analysis(self):
        other = self.manager.create_analysis(
            scope_type="all", scope_snapshot={},
            input_fingerprint="other", input_snapshot={},
        )
        bus = self.create_bus(analysis_id=other["analysis_id"])
        with self.assertRaises(HardwareError):
            self.create_signal(bus_id=bus["bus_id"])

    def test_database_trigger_rejects_cross_analysis_bus(self):
        other = self.manager.create_analysis(
            scope_type="all", scope_snapshot={},
            input_fingerprint="other", input_snapshot={},
        )
        bus = self.create_bus(analysis_id=other["analysis_id"])
        with self.assertRaises(sqlite3.IntegrityError):
            with self.manager._connect() as connection:
                connection.execute("""
                    INSERT INTO hardware_signals (
                        analysis_id, name, signal_type, direction, bus_id
                    ) VALUES (?, ?, ?, ?, ?)
                """, (self.analysis_id, "BAD", "digital", "input", bus["bus_id"]))

    def test_duplicate_signal_name_is_rejected(self):
        self.create_signal()
        with self.assertRaises(HardwareError):
            self.create_signal()

    def test_invalid_direction_and_voltage_are_rejected(self):
        with self.assertRaises(HardwareError):
            self.create_signal(direction="sideways")
        with self.assertRaises(HardwareError):
            self.create_signal(voltage_min=5.0, voltage_max=3.3)
        with self.assertRaises(HardwareError):
            self.create_signal(voltage_min=float("nan"))

    def test_multiple_sources_can_reference_one_signal(self):
        signal = self.create_signal()
        self.manager.add_signal_source(
            signal["signal_id"], test_case_id="TC-000001"
        )
        self.manager.add_signal_source(
            signal["signal_id"], test_case_id="TC-000002"
        )
        self.assertEqual(len(self.manager.get_signal(signal["signal_id"])["sources"]), 2)

    def test_source_can_link_requirement_case_and_suite(self):
        signal = self.create_signal()
        source = self.manager.add_signal_source(
            signal["signal_id"],
            suite_id="TS-000001",
            test_case_id="TC-000001",
            requirement_id="REQ-000001",
        )
        self.assertEqual(
            self.manager.get_signal_source(source["source_id"])["requirement_id"],
            "REQ-000001",
        )

    def test_duplicate_source_is_rejected(self):
        signal = self.create_signal()
        self.manager.add_signal_source(
            signal["signal_id"], requirement_id="REQ-000001"
        )
        with self.assertRaises(HardwareError):
            self.manager.add_signal_source(
                signal["signal_id"], requirement_id="REQ-000001"
            )

    def test_source_requires_reference_and_existing_signal(self):
        signal = self.create_signal()
        with self.assertRaises(HardwareError):
            self.manager.add_signal_source(signal["signal_id"])
        with self.assertRaises(HardwareError):
            self.manager.add_signal_source(999999, requirement_id="REQ-000001")

    def test_source_is_immutable(self):
        signal = self.create_signal()
        source = self.manager.add_signal_source(
            signal["signal_id"], requirement_id="REQ-000001"
        )
        for statement, params in [
            (
                "UPDATE hardware_signal_sources SET requirement_id = ? WHERE source_id = ?",
                ("REQ-000002", source["source_id"]),
            ),
            (
                "DELETE FROM hardware_signal_sources WHERE source_id = ?",
                (source["source_id"],),
            ),
        ]:
            with self.assertRaises(sqlite3.IntegrityError):
                with self.manager._connect() as connection:
                    connection.execute(statement, params)


if __name__ == "__main__":
    unittest.main()
