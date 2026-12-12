"""SQLite-based hardware management for Embedded Lab."""

import json
import math
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


class HardwareError(Exception):
    """Raised when a hardware management operation is invalid."""


class HardwareManager:

    SCHEMA_VERSION = 1

    def __init__(self, database_path):
        self.database_path = Path(database_path).expanduser().resolve()

    @contextmanager
    def _connect(self):
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.database_path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")

        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    @staticmethod
    def _now():
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    @staticmethod
    def _json(value):
        try:
            return json.dumps(value, ensure_ascii=False, sort_keys=True)
        except (TypeError, ValueError) as exc:
            raise HardwareError("Invalid JSON data.") from exc

    @staticmethod
    def _snapshot(row):
        return {key: row[key] for key in row.keys()}

    def initialize_database(self):
        """Create the hardware database without overwriting existing data."""
        with self._connect() as connection:
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS metadata (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                -- Hardware requirement analyses

                CREATE TABLE IF NOT EXISTS hardware_analyses (
                    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                    analysis_id TEXT UNIQUE,
                    scope_type TEXT NOT NULL
                        CHECK(scope_type IN ('all', 'selected')),
                    scope_snapshot TEXT NOT NULL,
                    input_fingerprint TEXT NOT NULL,
                    input_snapshot TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'draft'
                        CHECK(status IN ('draft', 'superseded')),
                    created_at TEXT NOT NULL,
                    created_by TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS hardware_buses (
                    bus_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    analysis_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    bus_type TEXT NOT NULL,
                    attributes TEXT NOT NULL DEFAULT '{}',
                    FOREIGN KEY(analysis_id)
                        REFERENCES hardware_analyses(analysis_id),
                    UNIQUE(analysis_id, name)
                );

                CREATE TABLE IF NOT EXISTS hardware_signals (
                    signal_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    analysis_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    dut_pin TEXT NOT NULL DEFAULT '',
                    signal_type TEXT NOT NULL,
                    direction TEXT NOT NULL,
                    voltage_min REAL,
                    voltage_max REAL,
                    bus_id INTEGER,
                    attributes TEXT NOT NULL DEFAULT '{}',
                    FOREIGN KEY(analysis_id)
                        REFERENCES hardware_analyses(analysis_id),
                    FOREIGN KEY(bus_id)
                        REFERENCES hardware_buses(bus_id),
                    UNIQUE(analysis_id, name)
                );

                CREATE TABLE IF NOT EXISTS hardware_signal_sources (
                    source_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    signal_id INTEGER NOT NULL,
                    suite_id TEXT NOT NULL DEFAULT '',
                    test_case_id TEXT NOT NULL DEFAULT '',
                    requirement_id TEXT NOT NULL DEFAULT '',
                    FOREIGN KEY(signal_id)
                        REFERENCES hardware_signals(signal_id)
                );


                CREATE UNIQUE INDEX IF NOT EXISTS unique_hardware_signal_source
                ON hardware_signal_sources (
                    signal_id, suite_id, test_case_id, requirement_id
                );

                CREATE TRIGGER IF NOT EXISTS validate_signal_bus_analysis
                BEFORE INSERT ON hardware_signals
                WHEN NEW.bus_id IS NOT NULL
                  AND NOT EXISTS (
                    SELECT 1 FROM hardware_buses
                    WHERE bus_id = NEW.bus_id
                      AND analysis_id = NEW.analysis_id
                  )
                BEGIN
                    SELECT RAISE(ABORT, 'Signal bus belongs to another analysis');
                END;

                CREATE TRIGGER IF NOT EXISTS prevent_bus_update
                BEFORE UPDATE ON hardware_buses
                BEGIN
                    SELECT RAISE(ABORT, 'Hardware buses are immutable');
                END;

                CREATE TRIGGER IF NOT EXISTS prevent_bus_delete
                BEFORE DELETE ON hardware_buses
                BEGIN
                    SELECT RAISE(ABORT, 'Hardware buses cannot be deleted');
                END;

                CREATE TRIGGER IF NOT EXISTS validate_signal_source_insert
                BEFORE INSERT ON hardware_signal_sources
                WHEN trim(NEW.suite_id) = ''
                 AND trim(NEW.test_case_id) = ''
                 AND trim(NEW.requirement_id) = ''
                BEGIN
                    SELECT RAISE(ABORT, 'A signal source reference is required');
                END;

                CREATE TRIGGER IF NOT EXISTS prevent_signal_source_update
                BEFORE UPDATE ON hardware_signal_sources
                BEGIN
                    SELECT RAISE(ABORT, 'Hardware signal sources are immutable');
                END;

                CREATE TRIGGER IF NOT EXISTS prevent_signal_source_delete
                BEFORE DELETE ON hardware_signal_sources
                BEGIN
                    SELECT RAISE(ABORT, 'Hardware signal sources cannot be deleted');
                END;

                -- Hardware configuration versions

                CREATE TABLE IF NOT EXISTS hardware_configurations (
                    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                    config_id TEXT UNIQUE,
                    analysis_id TEXT NOT NULL,
                    parent_config_id TEXT,
                    config_snapshot TEXT NOT NULL DEFAULT '{}',
                    fingerprint TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'draft'
                        CHECK(status IN ('draft', 'released', 'superseded')),
                    created_at TEXT NOT NULL,
                    created_by TEXT NOT NULL,
                    FOREIGN KEY(analysis_id)
                        REFERENCES hardware_analyses(analysis_id),
                    FOREIGN KEY(parent_config_id)
                        REFERENCES hardware_configurations(config_id)
                );

                CREATE TABLE IF NOT EXISTS hardware_device_configs (
                    config_id TEXT NOT NULL,
                    device_id TEXT NOT NULL,
                    device_config TEXT NOT NULL,
                    firmware_version TEXT NOT NULL DEFAULT '',
                    config_version INTEGER,
                    PRIMARY KEY(config_id, device_id),
                    FOREIGN KEY(config_id)
                        REFERENCES hardware_configurations(config_id)
                );

                CREATE TABLE IF NOT EXISTS hardware_pin_assignments (
                    assignment_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    config_id TEXT NOT NULL,
                    signal_id INTEGER NOT NULL,
                    device_id TEXT NOT NULL,
                    gpio INTEGER NOT NULL,
                    function INTEGER NOT NULL,
                    peripheral_instance INTEGER,
                    assignment_config TEXT NOT NULL DEFAULT '{}',
                    FOREIGN KEY(config_id)
                        REFERENCES hardware_configurations(config_id),
                    FOREIGN KEY(signal_id)
                        REFERENCES hardware_signals(signal_id),
                    UNIQUE(config_id, signal_id),
                    UNIQUE(config_id, device_id, gpio)
                );

                CREATE TABLE IF NOT EXISTS hardware_connections (
                    connection_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    config_id TEXT NOT NULL,
                    signal_id INTEGER NOT NULL,
                    device_id TEXT NOT NULL,
                    gpio INTEGER NOT NULL,
                    dut_pin TEXT NOT NULL,
                    connection_type TEXT NOT NULL DEFAULT 'direct',
                    notes TEXT NOT NULL DEFAULT '',
                    FOREIGN KEY(config_id)
                        REFERENCES hardware_configurations(config_id),
                    FOREIGN KEY(signal_id)
                        REFERENCES hardware_signals(signal_id),
                    UNIQUE(config_id, signal_id),
                    UNIQUE(config_id, device_id, gpio)
                );

                CREATE UNIQUE INDEX IF NOT EXISTS unique_config_dut_pin
                ON hardware_connections (
                    config_id,
                    dut_pin COLLATE NOCASE
                );

                -- Immutable approved hardware releases

                CREATE TABLE IF NOT EXISTS hardware_releases (
                    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                    release_id TEXT UNIQUE,
                    analysis_id TEXT NOT NULL,
                    config_id TEXT NOT NULL,
                    release_fingerprint TEXT NOT NULL,
                    approved_at TEXT NOT NULL,
                    approved_by TEXT NOT NULL,
                    FOREIGN KEY(analysis_id)
                        REFERENCES hardware_analyses(analysis_id),
                    FOREIGN KEY(config_id)
                        REFERENCES hardware_configurations(config_id),
                    UNIQUE(analysis_id, config_id)
                );

                CREATE TRIGGER IF NOT EXISTS prevent_analysis_update
                BEFORE UPDATE ON hardware_analyses
                BEGIN
                    SELECT RAISE(ABORT, 'Hardware analyses are immutable');
                END;

                CREATE TRIGGER IF NOT EXISTS prevent_analysis_delete
                BEFORE DELETE ON hardware_analyses
                BEGIN
                    SELECT RAISE(ABORT, 'Hardware analyses cannot be deleted');
                END;

                CREATE TRIGGER IF NOT EXISTS prevent_signal_update
                BEFORE UPDATE ON hardware_signals
                BEGIN
                    SELECT RAISE(ABORT, 'Hardware signals are immutable');
                END;

                CREATE TRIGGER IF NOT EXISTS prevent_signal_delete
                BEFORE DELETE ON hardware_signals
                BEGIN
                    SELECT RAISE(ABORT, 'Hardware signals cannot be deleted');
                END;

                CREATE TRIGGER IF NOT EXISTS prevent_configuration_update
                BEFORE UPDATE ON hardware_configurations
                BEGIN
                    SELECT RAISE(ABORT, 'Hardware configurations are immutable');
                END;

                CREATE TRIGGER IF NOT EXISTS prevent_configuration_delete
                BEFORE DELETE ON hardware_configurations
                BEGIN
                    SELECT RAISE(ABORT, 'Hardware configurations cannot be deleted');
                END;

                CREATE TRIGGER IF NOT EXISTS prevent_release_update
                BEFORE UPDATE ON hardware_releases
                BEGIN
                    SELECT RAISE(ABORT, 'Hardware releases are immutable');
                END;

                CREATE TRIGGER IF NOT EXISTS prevent_release_delete
                BEFORE DELETE ON hardware_releases
                BEGIN
                    SELECT RAISE(ABORT, 'Hardware releases cannot be deleted');
                END;

                CREATE TRIGGER IF NOT EXISTS prevent_device_config_update
                BEFORE UPDATE ON hardware_device_configs
                BEGIN
                    SELECT RAISE(ABORT, 'Device configurations are immutable');
                END;

                CREATE TRIGGER IF NOT EXISTS prevent_device_config_delete
                BEFORE DELETE ON hardware_device_configs
                BEGIN
                    SELECT RAISE(ABORT, 'Device configurations cannot be deleted');
                END;

                CREATE TRIGGER IF NOT EXISTS validate_connection_dut_pin
                BEFORE INSERT ON hardware_connections
                WHEN trim(NEW.dut_pin) = ''
                BEGIN
                    SELECT RAISE(ABORT, 'DUT pin reference is required');
                END;

                CREATE TRIGGER IF NOT EXISTS prevent_assignment_update
                BEFORE UPDATE ON hardware_pin_assignments
                BEGIN
                    SELECT RAISE(ABORT, 'Pin assignments are immutable');
                END;

                CREATE TRIGGER IF NOT EXISTS prevent_assignment_delete
                BEFORE DELETE ON hardware_pin_assignments
                BEGIN
                    SELECT RAISE(ABORT, 'Pin assignments cannot be deleted');
                END;

                CREATE TRIGGER IF NOT EXISTS prevent_connection_update
                BEFORE UPDATE ON hardware_connections
                BEGIN
                    SELECT RAISE(ABORT, 'Hardware connections are immutable');
                END;

                CREATE TRIGGER IF NOT EXISTS prevent_connection_delete
                BEFORE DELETE ON hardware_connections
                BEGIN
                    SELECT RAISE(ABORT, 'Hardware connections cannot be deleted');
                END;


                -- A configuration may only inherit from the same analysis.
                CREATE TRIGGER IF NOT EXISTS validate_configuration_parent_analysis
                BEFORE INSERT ON hardware_configurations
                WHEN NEW.parent_config_id IS NOT NULL
                  AND NOT EXISTS (
                    SELECT 1
                    FROM hardware_configurations parent
                    WHERE parent.config_id = NEW.parent_config_id
                      AND parent.analysis_id = NEW.analysis_id
                  )
                BEGIN
                    SELECT RAISE(
                        ABORT,
                        'Parent configuration belongs to another analysis'
                    );
                END;

                -- A pin assignment may only use a signal from its analysis.
                CREATE TRIGGER IF NOT EXISTS validate_pin_assignment_analysis
                BEFORE INSERT ON hardware_pin_assignments
                WHEN NOT EXISTS (
                    SELECT 1
                    FROM hardware_configurations config
                    JOIN hardware_signals signal
                      ON signal.signal_id = NEW.signal_id
                    WHERE config.config_id = NEW.config_id
                      AND config.analysis_id = signal.analysis_id
                )
                BEGIN
                    SELECT RAISE(
                        ABORT,
                        'Pin assignment signal belongs to another analysis'
                    );
                END;

                -- A physical connection must match an existing pin assignment.
                CREATE TRIGGER IF NOT EXISTS validate_connection_assignment
                BEFORE INSERT ON hardware_connections
                WHEN NOT EXISTS (
                    SELECT 1
                    FROM hardware_pin_assignments assignment
                    JOIN hardware_configurations config
                      ON config.config_id = assignment.config_id
                    JOIN hardware_signals signal
                      ON signal.signal_id = assignment.signal_id
                    WHERE assignment.config_id = NEW.config_id
                      AND assignment.signal_id = NEW.signal_id
                      AND assignment.device_id = NEW.device_id
                      AND assignment.gpio = NEW.gpio
                      AND config.analysis_id = signal.analysis_id
                )
                BEGIN
                    SELECT RAISE(
                        ABORT,
                        'Connection does not match a valid pin assignment'
                    );
                END;

                -- A release must combine a configuration and its own analysis.
                CREATE TRIGGER IF NOT EXISTS validate_release_analysis
                BEFORE INSERT ON hardware_releases
                WHEN NOT EXISTS (
                    SELECT 1
                    FROM hardware_configurations config
                    WHERE config.config_id = NEW.config_id
                      AND config.analysis_id = NEW.analysis_id
                )
                BEGIN
                    SELECT RAISE(
                        ABORT,
                        'Release configuration belongs to another analysis'
                    );
                END;
            """)

            row = connection.execute(
                "SELECT value FROM metadata WHERE key = ?",
                ("schema_version",),
            ).fetchone()

            if row is None:
                connection.execute(
                    "INSERT INTO metadata(key, value) VALUES (?, ?)",
                    ("schema_version", str(self.SCHEMA_VERSION)),
                )
            else:
                try:
                    stored_version = int(row["value"])
                except (TypeError, ValueError) as exc:
                    raise HardwareError(
                        "Invalid hardware database schema version."
                    ) from exc

                if stored_version > self.SCHEMA_VERSION:
                    raise HardwareError(
                        "Hardware database schema is newer than supported."
                    )

                if stored_version != self.SCHEMA_VERSION:
                    raise HardwareError(
                        "Hardware database migration is not supported."
                    )

    def get_database_info(self):
        """Return basic database information."""
        with self._connect() as connection:
            version = connection.execute(
                "SELECT value FROM metadata WHERE key = ?",
                ("schema_version",),
            ).fetchone()

            return {
                "schema_version": int(version["value"]),
                "analysis_count": connection.execute(
                    "SELECT COUNT(*) FROM hardware_analyses"
                ).fetchone()[0],
                "configuration_count": connection.execute(
                    "SELECT COUNT(*) FROM hardware_configurations"
                ).fetchone()[0],
                "release_count": connection.execute(
                    "SELECT COUNT(*) FROM hardware_releases"
                ).fetchone()[0],
            }

    @staticmethod
    def _next_id(connection, table, prefix):
        """Allocate a sequential ID while holding an immediate write lock."""
        allowed = {
            "hardware_analyses": "HA",
            "hardware_configurations": "HC",
            "hardware_releases": "HR",
        }
        if table not in allowed or prefix != allowed[table]:
            raise HardwareError("Invalid ID sequence.")

        sequence = connection.execute(
            f"SELECT COALESCE(MAX(sequence), 0) + 1 FROM {table}"
        ).fetchone()[0]

        return sequence, f"{prefix}-{sequence:06d}"

    def create_analysis(
        self,
        scope_type,
        scope_snapshot,
        input_fingerprint,
        input_snapshot,
        created_by="manual",
    ):
        """Create an immutable hardware requirements analysis."""
        if scope_type not in {"all", "selected"}:
            raise HardwareError("Invalid analysis scope.")

        if not isinstance(scope_snapshot, (dict, list)):
            raise HardwareError("Scope snapshot must be an object or list.")

        if scope_type == "selected" and not scope_snapshot:
            raise HardwareError("Selected analysis scope cannot be empty.")

        if not isinstance(input_snapshot, dict):
            raise HardwareError("Input snapshot must be an object.")

        if not isinstance(input_fingerprint, str) or not input_fingerprint.strip():
            raise HardwareError("Input fingerprint is required.")

        if created_by not in {"manual", "ai"}:
            raise HardwareError("Invalid creation source.")

        scope_json = self._json(scope_snapshot)
        input_json = self._json(input_snapshot)
        now = self._now()

        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            sequence, analysis_id = self._next_id(
                connection, "hardware_analyses", "HA"
            )
            connection.execute("""
                INSERT INTO hardware_analyses (
                    sequence, analysis_id, scope_type, scope_snapshot,
                    input_fingerprint, input_snapshot, status,
                    created_at, created_by
                ) VALUES (?, ?, ?, ?, ?, ?, 'draft', ?, ?)
            """, (
                sequence, analysis_id, scope_type, scope_json,
                input_fingerprint.strip(), input_json, now, created_by,
            ))

        return self.get_analysis(analysis_id)

    def create_analysis_with_signals(
        self,
        scope_type,
        scope_snapshot,
        input_fingerprint,
        input_snapshot,
        buses,
        signals,
        derived_from_analysis_id,
        created_by="ai",
    ):
        """Atomically create a new analysis version and its signal model."""

        if scope_type not in {"all", "selected"}:
            raise HardwareError("Invalid analysis scope.")
        if not isinstance(scope_snapshot, dict):
            raise HardwareError("Scope snapshot must be an object.")
        if not isinstance(input_snapshot, dict):
            raise HardwareError("Input snapshot must be an object.")
        if not isinstance(input_fingerprint, str) or not input_fingerprint.strip():
            raise HardwareError("Input fingerprint is required.")
        if created_by not in {"manual", "ai"}:
            raise HardwareError("Invalid creation source.")
        if not isinstance(buses, list) or not isinstance(signals, list):
            raise HardwareError("Buses and signals must be lists.")
        if not isinstance(derived_from_analysis_id, str) or not derived_from_analysis_id.strip():
            raise HardwareError("Parent analysis ID is required.")

        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")

            parent = connection.execute("""
                SELECT scope_type, scope_snapshot,
                       input_fingerprint, input_snapshot
                FROM hardware_analyses
                WHERE analysis_id = ?
            """, (derived_from_analysis_id,)).fetchone()

            if parent is None:
                raise HardwareError("Parent analysis not found.")

            parent_scope = json.loads(parent["scope_snapshot"])
            parent_input = json.loads(parent["input_snapshot"])

            if parent_scope.get("signal_analysis_completed"):
                raise HardwareError("Parent analysis was already analyzed.")

            if (
                parent["scope_type"] != scope_type
                or parent_scope != scope_snapshot
                or parent["input_fingerprint"] != input_fingerprint
                or parent_input != input_snapshot
            ):
                raise HardwareError(
                    "Analysis version does not match its parent snapshot."
                )

            # Auch eine Analyse ohne Signale darf nur einmal abgeleitet werden.
            existing_children = connection.execute("""
                SELECT scope_snapshot
                FROM hardware_analyses
            """).fetchall()

            for child in existing_children:
                child_scope = json.loads(child["scope_snapshot"])
                if child_scope.get("derived_from_analysis_id") == derived_from_analysis_id:
                    raise HardwareError(
                        "A derived analysis version already exists."
                    )

            new_scope = {
                **parent_scope,
                "derived_from_analysis_id": derived_from_analysis_id,
                "signal_analysis_completed": True,
            }

            sequence, analysis_id = self._next_id(
                connection, "hardware_analyses", "HA"
            )

            connection.execute("""
                INSERT INTO hardware_analyses (
                    sequence, analysis_id, scope_type, scope_snapshot,
                    input_fingerprint, input_snapshot, status,
                    created_at, created_by
                ) VALUES (?, ?, ?, ?, ?, ?, 'draft', ?, ?)
            """, (
                sequence,
                analysis_id,
                scope_type,
                self._json(new_scope),
                input_fingerprint,
                self._json(input_snapshot),
                self._now(),
                created_by,
            ))

            bus_ids = {}

            for bus in buses:
                cursor = connection.execute("""
                    INSERT INTO hardware_buses (
                        analysis_id, name, bus_type, attributes
                    ) VALUES (?, ?, ?, ?)
                """, (
                    analysis_id,
                    bus["name"],
                    bus["bus_type"],
                    self._json(bus["attributes"]),
                ))
                bus_ids[bus["name"].casefold()] = cursor.lastrowid

            for signal in signals:
                bus_name = signal["bus_name"]
                bus_id = bus_ids.get(bus_name.casefold()) if bus_name else None

                cursor = connection.execute("""
                    INSERT INTO hardware_signals (
                        analysis_id, name, description, dut_pin,
                        signal_type, direction, voltage_min, voltage_max,
                        bus_id, attributes
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    analysis_id,
                    signal["name"],
                    signal["description"],
                    signal["dut_pin"],
                    signal["signal_type"],
                    signal["direction"],
                    signal["voltage_min"],
                    signal["voltage_max"],
                    bus_id,
                    self._json(signal["attributes"]),
                ))
                signal_id = cursor.lastrowid

                for source in signal["sources"]:
                    connection.execute("""
                        INSERT INTO hardware_signal_sources (
                            signal_id, suite_id, test_case_id, requirement_id
                        ) VALUES (?, ?, ?, ?)
                    """, (
                        signal_id,
                        source["suite_id"],
                        source["test_case_id"],
                        source["requirement_id"],
                    ))

            existing_model = connection.execute("""
                SELECT
                    EXISTS(
                        SELECT 1 FROM hardware_buses
                        WHERE analysis_id = ?
                    ) OR EXISTS(
                        SELECT 1 FROM hardware_signals
                        WHERE analysis_id = ?
                    )
            """, (
                derived_from_analysis_id,
                derived_from_analysis_id,
            )).fetchone()[0]

            if existing_model:
                raise HardwareError(
                    "Parent analysis already contains a hardware model."
                )

        return self.get_analysis(analysis_id)

    def has_derived_analysis(self, analysis_id):
        """Check whether an analysis already has a derived version."""
        with self._connect() as connection:
            rows = connection.execute("""
                SELECT scope_snapshot
                FROM hardware_analyses
            """).fetchall()

        return any(
            json.loads(row["scope_snapshot"]).get(
                "derived_from_analysis_id"
            ) == analysis_id
            for row in rows
        )

    def get_analysis(self, analysis_id):
        """Return an analysis and its logical buses and signals."""
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM hardware_analyses WHERE analysis_id = ?",
                (analysis_id,),
            ).fetchone()

            if row is None:
                return None

            result = self._snapshot(row)
            result["scope_snapshot"] = json.loads(result["scope_snapshot"])
            result["input_snapshot"] = json.loads(result["input_snapshot"])

            result["buses"] = [
                {
                    **self._snapshot(bus),
                    "attributes": json.loads(bus["attributes"]),
                }
                for bus in connection.execute("""
                    SELECT * FROM hardware_buses
                    WHERE analysis_id = ?
                    ORDER BY bus_id
                """, (analysis_id,)).fetchall()
            ]

            signal_ids = [
                signal["signal_id"]
                for signal in connection.execute("""
                    SELECT signal_id FROM hardware_signals
                    WHERE analysis_id = ?
                    ORDER BY signal_id
                """, (analysis_id,)).fetchall()
            ]

        result["signals"] = [
            self.get_signal(signal_id)
            for signal_id in signal_ids
        ]

        return result

    def create_configuration(
        self,
        analysis_id,
        config_snapshot,
        fingerprint,
        parent_config_id=None,
        created_by="manual",
        device_configs=None,
        pin_assignments=None,
        connections=None,
    ):
        """Create an immutable configuration and its child records atomically."""
        if not isinstance(config_snapshot, dict):
            raise HardwareError("Configuration snapshot must be an object.")
        if not isinstance(fingerprint, str) or not fingerprint.strip():
            raise HardwareError("Configuration fingerprint is required.")
        if created_by not in {"manual", "ai"}:
            raise HardwareError("Invalid creation source.")

        device_configs = device_configs or []
        pin_assignments = pin_assignments or []
        connections = connections or []

        if not all(isinstance(items, list) for items in (
            device_configs, pin_assignments, connections
        )):
            raise HardwareError("Configuration records must be lists.")

        def required_text(record, field):
            value = record.get(field)
            if not isinstance(value, str) or not value.strip():
                raise HardwareError(f"Missing or invalid field: {field}.")
            return value.strip()

        def required_int(record, field):
            value = record.get(field)
            if isinstance(value, bool) or not isinstance(value, int):
                raise HardwareError(f"Missing or invalid field: {field}.")
            return value

        normalized_devices = []
        seen_devices = set()

        for item in device_configs:
            if not isinstance(item, dict):
                raise HardwareError("Invalid device configuration.")
            device_id = required_text(item, "device_id")
            device_config = item.get("device_config")
            if not isinstance(device_config, dict):
                raise HardwareError("Device configuration must be an object.")
            firmware_version = required_text(item, "firmware_version")
            config_version = required_int(item, "config_version")
            if config_version <= 0 or device_id in seen_devices:
                raise HardwareError("Invalid or duplicate device configuration.")
            seen_devices.add(device_id)
            normalized_devices.append((
                device_id,
                self._json(device_config),
                firmware_version,
                config_version,
            ))

        normalized_assignments = []
        seen_signals = set()
        seen_gpio = set()

        for item in pin_assignments:
            if not isinstance(item, dict):
                raise HardwareError("Invalid pin assignment.")
            signal_id = required_int(item, "signal_id")
            device_id = required_text(item, "device_id")
            gpio = required_int(item, "gpio")
            function = required_int(item, "function")
            peripheral_instance = item.get("peripheral_instance")
            if peripheral_instance is not None and (
                isinstance(peripheral_instance, bool)
                or not isinstance(peripheral_instance, int)
            ):
                raise HardwareError("Invalid peripheral instance.")

            if signal_id in seen_signals or (device_id, gpio) in seen_gpio:
                raise HardwareError("Duplicate signal or Pico GPIO assignment.")

            seen_signals.add(signal_id)
            seen_gpio.add((device_id, gpio))

            assignment_config = {
                key: value
                for key, value in item.items()
                if key not in {
                    "signal_id", "device_id", "gpio", "function",
                    "peripheral_instance",
                }
            }

            normalized_assignments.append((
                signal_id,
                device_id,
                gpio,
                function,
                peripheral_instance,
                self._json(assignment_config),
            ))

        normalized_connections = []
        seen_connection_signals = set()
        seen_connection_gpio = set()
        seen_dut_pins = set()

        for item in connections:
            if not isinstance(item, dict):
                raise HardwareError("Invalid physical connection.")
            signal_id = required_int(item, "signal_id")
            device_id = required_text(item, "device_id")
            gpio = required_int(item, "gpio")
            dut_pin = required_text(item, "dut_pin")
            connection_type = item.get("connection_type", "direct")
            notes = item.get("notes", "")

            if not isinstance(connection_type, str) or not connection_type.strip():
                raise HardwareError("Invalid connection type.")
            if not isinstance(notes, str):
                raise HardwareError("Invalid connection notes.")

            if (
                signal_id in seen_connection_signals
                or (device_id, gpio) in seen_connection_gpio
                or dut_pin in seen_dut_pins
            ):
                raise HardwareError("Duplicate physical connection or DUT pin.")

            seen_connection_signals.add(signal_id)
            seen_connection_gpio.add((device_id, gpio))
            seen_dut_pins.add(dut_pin)

            normalized_connections.append((
                signal_id,
                device_id,
                gpio,
                dut_pin,
                connection_type.strip(),
                notes,
            ))

        now = self._now()
        snapshot_json = self._json(config_snapshot)

        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")

            if not connection.execute(
                "SELECT 1 FROM hardware_analyses WHERE analysis_id = ?",
                (analysis_id,),
            ).fetchone():
                raise HardwareError("Hardware analysis not found.")

            if parent_config_id is not None:
                parent = connection.execute(
                    """SELECT analysis_id FROM hardware_configurations
                    WHERE config_id = ?""",
                    (parent_config_id,),
                ).fetchone()
                if parent is None:
                    raise HardwareError("Parent configuration not found.")
                if parent["analysis_id"] != analysis_id:
                    raise HardwareError(
                        "Parent configuration belongs to another analysis."
                    )

            sequence, config_id = self._next_id(
                connection, "hardware_configurations", "HC"
            )
            connection.execute("""
                INSERT INTO hardware_configurations (
                    sequence, config_id, analysis_id, parent_config_id,
                    config_snapshot, fingerprint, status, created_at, created_by
                ) VALUES (?, ?, ?, ?, ?, ?, 'draft', ?, ?)
            """, (
                sequence, config_id, analysis_id, parent_config_id,
                snapshot_json, fingerprint.strip(), now, created_by,
            ))

            connection.executemany("""
                INSERT INTO hardware_device_configs (
                    config_id, device_id, device_config,
                    firmware_version, config_version
                ) VALUES (?, ?, ?, ?, ?)
            """, [
                (config_id, device_id, device_config, firmware, version)
                for device_id, device_config, firmware, version in normalized_devices
            ])

            connection.executemany("""
                INSERT INTO hardware_pin_assignments (
                    config_id, signal_id, device_id, gpio, function,
                    peripheral_instance, assignment_config
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """, [
                (
                    config_id, signal_id, device_id, gpio, function,
                    peripheral_instance, assignment_config,
                )
                for (
                    signal_id, device_id, gpio, function,
                    peripheral_instance, assignment_config,
                ) in normalized_assignments
            ])

            connection.executemany("""
                INSERT INTO hardware_connections (
                    config_id, signal_id, device_id, gpio,
                    dut_pin, connection_type, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """, [
                (
                    config_id, signal_id, device_id, gpio,
                    dut_pin, connection_type, notes,
                )
                for (
                    signal_id, device_id, gpio, dut_pin,
                    connection_type, notes,
                ) in normalized_connections
            ])

        return self.get_configuration(config_id)

    def get_configuration(self, config_id):
        """Return a configuration and all persisted assignments."""
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM hardware_configurations WHERE config_id = ?",
                (config_id,),
            ).fetchone()

            if row is None:
                return None

            result = self._snapshot(row)
            result["config_snapshot"] = json.loads(
                result["config_snapshot"]
            )

            result["device_configs"] = [
                {
                    **self._snapshot(item),
                    "device_config": json.loads(item["device_config"]),
                }
                for item in connection.execute("""
                    SELECT * FROM hardware_device_configs
                    WHERE config_id = ?
                    ORDER BY device_id
                """, (config_id,)).fetchall()
            ]

            result["pin_assignments"] = [
                {
                    **self._snapshot(item),
                    "assignment_config": json.loads(item["assignment_config"]),
                }
                for item in connection.execute(
                    """SELECT * FROM hardware_pin_assignments
                    WHERE config_id = ? ORDER BY assignment_id""",
                    (config_id,),
                ).fetchall()
            ]

            result["connections"] = [
                self._snapshot(item)
                for item in connection.execute("""
                    SELECT * FROM hardware_connections
                    WHERE config_id = ?
                    ORDER BY connection_id
                """, (config_id,)).fetchall()
            ]

            return result

    def get_latest_configuration_for_project(self, project_id):
        """Return the newest stored configuration belonging to a project."""
        with self._connect() as connection:
            rows = connection.execute("""
                SELECT
                    c.config_id,
                    a.input_snapshot
                FROM hardware_configurations AS c
                JOIN hardware_analyses AS a
                    ON a.analysis_id = c.analysis_id
                ORDER BY c.sequence DESC
            """).fetchall()

        for row in rows:
            input_snapshot = json.loads(row["input_snapshot"])

            if input_snapshot.get("project_id") != project_id:
                continue

            configuration = self.get_configuration(row["config_id"])
            analysis = self.get_analysis(configuration["analysis_id"])

            with self._connect() as connection:
                release_row = connection.execute("""
                    SELECT *
                    FROM hardware_releases
                    WHERE config_id = ?
                    ORDER BY sequence DESC
                    LIMIT 1
                """, (row["config_id"],)).fetchone()

            return {
                "configuration": configuration,
                "analysis": analysis,
                "release": (
                    self._snapshot(release_row)
                    if release_row else None
                ),
            }

        return None

    def get_latest_configuration_for_project(self, project_id):
        """Return the latest persisted configuration belonging to a project."""
        with self._connect() as connection:
            rows = connection.execute("""
                SELECT
                    c.config_id,
                    c.analysis_id,
                    a.input_snapshot
                FROM hardware_configurations AS c
                JOIN hardware_analyses AS a
                    ON a.analysis_id = c.analysis_id
                ORDER BY c.sequence DESC
            """).fetchall()

            matching = next(
                (
                    row for row in rows
                    if json.loads(row["input_snapshot"]).get(
                        "project_id"
                    ) == project_id
                ),
                None,
            )

            if matching is None:
                return None

            release_row = connection.execute("""
                SELECT *
                FROM hardware_releases
                WHERE config_id = ? AND analysis_id = ?
            """, (
                matching["config_id"],
                matching["analysis_id"],
            )).fetchone()

            release = (
                self._snapshot(release_row)
                if release_row else None
            )

        return {
            "configuration": self.get_configuration(
                matching["config_id"]
            ),
            "analysis": self.get_analysis(
                matching["analysis_id"]
            ),
            "release": release,
        }

    def create_release(
        self,
        analysis_id,
        config_id,
        release_fingerprint,
        approved_by,
    ):
        """Approve an exact analysis/configuration combination."""
        if not isinstance(release_fingerprint, str) or not release_fingerprint.strip():
            raise HardwareError("Release fingerprint is required.")

        if not isinstance(approved_by, str) or not approved_by.strip():
            raise HardwareError("Approving user is required.")

        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")

            configuration = connection.execute("""
                SELECT analysis_id
                FROM hardware_configurations
                WHERE config_id = ?
            """, (config_id,)).fetchone()

            if configuration is None:
                raise HardwareError("Hardware configuration not found.")

            if configuration["analysis_id"] != analysis_id:
                raise HardwareError(
                    "Configuration does not belong to this analysis."
                )

            sequence, release_id = self._next_id(
                connection, "hardware_releases", "HR"
            )

            try:
                connection.execute("""
                    INSERT INTO hardware_releases (
                        sequence, release_id, analysis_id, config_id,
                        release_fingerprint, approved_at, approved_by
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (
                    sequence,
                    release_id,
                    analysis_id,
                    config_id,
                    release_fingerprint.strip(),
                    self._now(),
                    approved_by.strip(),
                ))
            except sqlite3.IntegrityError as exc:
                raise HardwareError(
                    "This analysis/configuration combination is already released."
                ) from exc

        return self.get_release(release_id)

    def get_release(self, release_id):
        """Return an immutable hardware release."""
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM hardware_releases WHERE release_id = ?",
                (release_id,),
            ).fetchone()

            return self._snapshot(row) if row else None

    @staticmethod
    def _required_text(value, field_name):
        if not isinstance(value, str) or not value.strip():
            raise HardwareError(f"{field_name} is required.")
        return value.strip()

    @staticmethod
    def _optional_voltage(value, field_name):
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise HardwareError(f"{field_name} must be a number or None.")
        value = float(value)
        if not math.isfinite(value):
            raise HardwareError(f"{field_name} must be finite.")
        return value

    def create_bus(self, analysis_id, name, bus_type, attributes=None):
        """Create one logical bus within a hardware analysis."""
        name = self._required_text(name, "Bus name")
        bus_type = self._required_text(bus_type, "Bus type")
        attributes = {} if attributes is None else attributes

        if not isinstance(attributes, dict):
            raise HardwareError("Bus attributes must be an object.")

        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")

            if not connection.execute(
                "SELECT 1 FROM hardware_analyses WHERE analysis_id = ?",
                (analysis_id,),
            ).fetchone():
                raise HardwareError("Hardware analysis not found.")

            try:
                cursor = connection.execute("""
                    INSERT INTO hardware_buses (
                        analysis_id, name, bus_type, attributes
                    ) VALUES (?, ?, ?, ?)
                """, (analysis_id, name, bus_type, self._json(attributes)))
                bus_id = cursor.lastrowid
            except sqlite3.IntegrityError as exc:
                raise HardwareError(
                    "A bus with this name already exists in this analysis."
                ) from exc

        return self.get_bus(bus_id)

    def get_bus(self, bus_id):
        """Return a bus and its assigned signals."""
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM hardware_buses WHERE bus_id = ?",
                (bus_id,),
            ).fetchone()

            if row is None:
                return None

            result = self._snapshot(row)
            result["attributes"] = json.loads(result["attributes"])
            result["signals"] = [
                self._snapshot(signal)
                for signal in connection.execute("""
                    SELECT * FROM hardware_signals
                    WHERE bus_id = ?
                    ORDER BY signal_id
                """, (bus_id,)).fetchall()
            ]
            return result

    def list_buses(self, analysis_id):
        """List buses belonging to an analysis."""
        with self._connect() as connection:
            rows = connection.execute("""
                SELECT bus_id FROM hardware_buses
                WHERE analysis_id = ?
                ORDER BY bus_id
            """, (analysis_id,)).fetchall()

        return [self.get_bus(row["bus_id"]) for row in rows]

    def create_signal(
        self,
        analysis_id,
        name,
        signal_type,
        direction,
        description="",
        dut_pin="",
        voltage_min=None,
        voltage_max=None,
        bus_id=None,
        attributes=None,
    ):
        """Create one logical DUT signal."""
        name = self._required_text(name, "Signal name")
        signal_type = self._required_text(signal_type, "Signal type")
        direction = self._required_text(direction, "Signal direction")

        if direction not in {"input", "output", "bidirectional", "passive"}:
            raise HardwareError("Unsupported signal direction.")

        if not isinstance(description, str) or not isinstance(dut_pin, str):
            raise HardwareError("Signal description and DUT pin must be text.")

        voltage_min = self._optional_voltage(voltage_min, "Minimum voltage")
        voltage_max = self._optional_voltage(voltage_max, "Maximum voltage")

        if (
            voltage_min is not None
            and voltage_max is not None
            and voltage_min > voltage_max
        ):
            raise HardwareError("Minimum voltage cannot exceed maximum voltage.")

        attributes = {} if attributes is None else attributes
        if not isinstance(attributes, dict):
            raise HardwareError("Signal attributes must be an object.")

        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")

            if not connection.execute(
                "SELECT 1 FROM hardware_analyses WHERE analysis_id = ?",
                (analysis_id,),
            ).fetchone():
                raise HardwareError("Hardware analysis not found.")

            if bus_id is not None:
                bus = connection.execute("""
                    SELECT analysis_id FROM hardware_buses WHERE bus_id = ?
                """, (bus_id,)).fetchone()

                if bus is None:
                    raise HardwareError("Hardware bus not found.")

                if bus["analysis_id"] != analysis_id:
                    raise HardwareError(
                        "Hardware bus belongs to another analysis."
                    )

            try:
                cursor = connection.execute("""
                    INSERT INTO hardware_signals (
                        analysis_id, name, description, dut_pin,
                        signal_type, direction, voltage_min, voltage_max,
                        bus_id, attributes
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    analysis_id,
                    name,
                    description.strip(),
                    dut_pin.strip(),
                    signal_type,
                    direction,
                    voltage_min,
                    voltage_max,
                    bus_id,
                    self._json(attributes),
                ))
                signal_id = cursor.lastrowid
            except sqlite3.IntegrityError as exc:
                raise HardwareError(
                    "A signal with this name already exists in this analysis."
                ) from exc

        return self.get_signal(signal_id)

    def get_signal(self, signal_id):
        """Return a signal and all its source references."""
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM hardware_signals WHERE signal_id = ?",
                (signal_id,),
            ).fetchone()

            if row is None:
                return None

            result = self._snapshot(row)
            result["attributes"] = json.loads(result["attributes"])
            result["sources"] = [
                self._snapshot(source)
                for source in connection.execute("""
                    SELECT * FROM hardware_signal_sources
                    WHERE signal_id = ?
                    ORDER BY source_id
                """, (signal_id,)).fetchall()
            ]
            return result

    def list_signals(self, analysis_id):
        """List logical signals belonging to an analysis."""
        with self._connect() as connection:
            rows = connection.execute("""
                SELECT signal_id FROM hardware_signals
                WHERE analysis_id = ?
                ORDER BY signal_id
            """, (analysis_id,)).fetchall()

        return [self.get_signal(row["signal_id"]) for row in rows]

    def add_signal_source(
        self,
        signal_id,
        suite_id="",
        test_case_id="",
        requirement_id="",
    ):
        """Attach requirement, test case and/or suite references."""
        references = {
            "suite_id": suite_id,
            "test_case_id": test_case_id,
            "requirement_id": requirement_id,
        }

        for field_name, value in references.items():
            if not isinstance(value, str):
                raise HardwareError(f"{field_name} must be text.")
            references[field_name] = value.strip()

        if not any(references.values()):
            raise HardwareError(
                "At least one signal source reference is required."
            )

        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")

            if not connection.execute(
                "SELECT 1 FROM hardware_signals WHERE signal_id = ?",
                (signal_id,),
            ).fetchone():
                raise HardwareError("Hardware signal not found.")

            try:
                cursor = connection.execute("""
                    INSERT INTO hardware_signal_sources (
                        signal_id, suite_id, test_case_id, requirement_id
                    ) VALUES (?, ?, ?, ?)
                """, (
                    signal_id,
                    references["suite_id"],
                    references["test_case_id"],
                    references["requirement_id"],
                ))
                source_id = cursor.lastrowid
            except sqlite3.IntegrityError as exc:
                raise HardwareError(
                    "This source is already linked to the signal."
                ) from exc

        return self.get_signal_source(source_id)

    def get_signal_source(self, source_id):
        """Return one immutable signal source reference."""
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM hardware_signal_sources WHERE source_id = ?",
                (source_id,),
            ).fetchone()
            return self._snapshot(row) if row else None
