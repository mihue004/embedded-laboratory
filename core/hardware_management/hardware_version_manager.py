"""Versioning, fingerprinting and approval of hardware configurations."""

import hashlib
import json

from .hardware_manager import HardwareError
from .hardware_validator import HardwareValidator


class HardwareVersionManager:
    """Coordinate immutable hardware analyses, configurations and releases."""

    VERSION = 1

    def __init__(self, hardware_manager, validator=None, device_safety=None):
        self.manager = hardware_manager
        self.validator = validator or HardwareValidator()
        self.device_safety = device_safety

    @staticmethod
    def fingerprint(data):
        """Return a deterministic SHA-256 fingerprint for JSON-compatible data."""
        try:
            serialized = json.dumps(
                data,
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
                allow_nan=False,
            )
        except (TypeError, ValueError) as exc:
            raise HardwareError(
                "Fingerprint data must be valid JSON data."
            ) from exc

        return hashlib.sha256(serialized.encode("utf-8")).hexdigest()

    @classmethod
    def _analysis_fingerprint(cls, scope_type, scope_snapshot, input_snapshot):
        return cls.fingerprint({
            "version": cls.VERSION,
            "scope_type": scope_type,
            "scope_snapshot": scope_snapshot,
            "input_snapshot": input_snapshot,
        })

    @classmethod
    def _configuration_fingerprint(
        cls,
        analysis_id,
        config_snapshot,
        device_configs=None,
        pin_assignments=None,
        connections=None,
    ):
        return cls.fingerprint({
            "version": cls.VERSION,
            "analysis_id": analysis_id,
            "config_snapshot": config_snapshot,
            "device_configs": device_configs or [],
            "pin_assignments": pin_assignments or [],
            "connections": connections or [],
        })

    @classmethod
    def _release_fingerprint(cls, analysis, configuration):
        return cls.fingerprint({
            "version": cls.VERSION,
            "analysis_id": analysis["analysis_id"],
            "analysis_fingerprint": analysis["input_fingerprint"],
            "config_id": configuration["config_id"],
            "config_fingerprint": configuration["fingerprint"],
        })

    @staticmethod
    def _configuration_records(configuration):
        """Return persisted child records without database-generated IDs."""
        devices = [
            {
                "device_id": item["device_id"],
                "device_config": item["device_config"],
                "firmware_version": item["firmware_version"],
                "config_version": item["config_version"],
            }
            for item in configuration["device_configs"]
        ]

        assignments = []
        for item in configuration["pin_assignments"]:
            assignment = {
                "signal_id": item["signal_id"],
                "device_id": item["device_id"],
                "gpio": item["gpio"],
                "function": item["function"],
                "peripheral_instance": item["peripheral_instance"],
            }
            assignment.update(item["assignment_config"])
            assignments.append(assignment)

        connections = [
            {
                "signal_id": item["signal_id"],
                "device_id": item["device_id"],
                "gpio": item["gpio"],
                "dut_pin": item["dut_pin"],
                "connection_type": item["connection_type"],
                "notes": item["notes"],
            }
            for item in configuration["connections"]
        ]

        devices.sort(key=lambda item: item["device_id"])
        assignments.sort(key=lambda item: item["signal_id"])
        connections.sort(key=lambda item: item["signal_id"])

        return devices, assignments, connections

    @staticmethod
    def _normalize_assignments(assignments):
        """Normalize assignment dictionaries for an exact comparison."""
        normalized = []
        for item in assignments:
            if not isinstance(item, dict):
                raise HardwareError("Invalid pin assignment.")
            normalized.append(dict(item))

        normalized.sort(key=lambda item: item.get("signal_id", -1))
        return normalized

    @staticmethod
    def _validate_connections(assignments, connections):
        """Require one matching physical DUT connection per assignment."""
        if len(assignments) != len(connections):
            raise HardwareError(
                "Every assigned signal requires a physical DUT connection."
            )

        assignment_map = {
            item["signal_id"]: item for item in assignments
        }
        seen_dut_pins = set()

        for connection in connections:
            signal_id = connection["signal_id"]
            assignment = assignment_map.get(signal_id)

            if assignment is None:
                raise HardwareError(
                    "Physical connection has no matching pin assignment."
                )

            if (
                connection["device_id"] != assignment["device_id"]
                or connection["gpio"] != assignment["gpio"]
            ):
                raise HardwareError(
                    "Physical connection differs from its pin assignment."
                )

            dut_pin = connection["dut_pin"].strip().casefold()
            if not dut_pin:
                raise HardwareError("A DUT pin connection is required.")
            if dut_pin in seen_dut_pins:
                raise HardwareError("A DUT pin is assigned more than once.")

            seen_dut_pins.add(dut_pin)

    def create_analysis(
        self,
        scope_type,
        scope_snapshot,
        input_snapshot,
        created_by="manual",
    ):
        """Create an analysis with a manager-generated input fingerprint."""
        fingerprint = self._analysis_fingerprint(
            scope_type,
            scope_snapshot,
            input_snapshot,
        )
        return self.manager.create_analysis(
            scope_type=scope_type,
            scope_snapshot=scope_snapshot,
            input_fingerprint=fingerprint,
            input_snapshot=input_snapshot,
            created_by=created_by,
        )

    def is_analysis_current(
        self,
        analysis_id,
        current_input_snapshot,
        scope_type=None,
        scope_snapshot=None,
    ):
        """Check whether the current inputs still match an immutable analysis."""
        analysis = self.manager.get_analysis(analysis_id)
        if analysis is None:
            return False

        effective_scope_type = (
            analysis["scope_type"] if scope_type is None else scope_type
        )
        effective_scope_snapshot = (
            analysis["scope_snapshot"]
            if scope_snapshot is None
            else scope_snapshot
        )

        effective_scope_snapshot = {
            key: value
            for key, value in effective_scope_snapshot.items()
            if key not in {
                "derived_from_analysis_id",
                "signal_analysis_completed",
            }
        }

        current_fingerprint = self._analysis_fingerprint(
            effective_scope_type,
            effective_scope_snapshot,
            current_input_snapshot,
        )
        return current_fingerprint == analysis["input_fingerprint"]


    def create_configuration(
        self,
        analysis_id,
        config_snapshot,
        parent_config_id=None,
        created_by="manual",
        device_configs=None,
        pin_assignments=None,
        connections=None,
    ):
        """Create an immutable configuration and fingerprint normalized records."""
        device_configs = device_configs or []
        pin_assignments = pin_assignments or []
        connections = connections or []

        # Normalize exactly as HardwareManager persists the records.
        normalized_devices = []
        for item in device_configs:
            normalized_devices.append({
                "device_id": item["device_id"].strip(),
                "device_config": item["device_config"],
                "firmware_version": item["firmware_version"].strip(),
                "config_version": item["config_version"],
            })
        normalized_devices.sort(key=lambda item: item["device_id"])

        normalized_assignments = []
        core_fields = {
            "signal_id", "device_id", "gpio", "function",
            "peripheral_instance",
        }
        for item in pin_assignments:
            assignment = {
                "signal_id": item["signal_id"],
                "device_id": item["device_id"].strip(),
                "gpio": item["gpio"],
                "function": item["function"],
                "peripheral_instance": item.get("peripheral_instance"),
            }
            assignment.update({
                key: value
                for key, value in item.items()
                if key not in core_fields
            })
            normalized_assignments.append(assignment)

        normalized_assignments.sort(key=lambda item: item["signal_id"])

        normalized_connections = []
        for item in connections:
            normalized_connections.append({
                "signal_id": item["signal_id"],
                "device_id": item["device_id"].strip(),
                "gpio": item["gpio"],
                "dut_pin": item["dut_pin"].strip(),
                "connection_type": item.get(
                    "connection_type", "direct"
                ).strip(),
                "notes": item.get("notes", ""),
            })
        normalized_connections.sort(
            key=lambda item: item["signal_id"]
        )

        fingerprint = self._configuration_fingerprint(
            analysis_id,
            config_snapshot,
            normalized_devices,
            normalized_assignments,
            normalized_connections,
        )

        return self.manager.create_configuration(
            analysis_id=analysis_id,
            config_snapshot=config_snapshot,
            fingerprint=fingerprint,
            parent_config_id=parent_config_id,
            created_by=created_by,
            device_configs=normalized_devices,
            pin_assignments=normalized_assignments,
            connections=normalized_connections,
        )

    def is_configuration_current(self, config_id, current_config_snapshot):
        """Check the snapshot and all persisted configuration records."""
        configuration = self.manager.get_configuration(config_id)
        if configuration is None:
            return False

        devices, assignments, connections = self._configuration_records(
            configuration
        )

        current_fingerprint = self._configuration_fingerprint(
            configuration["analysis_id"],
            current_config_snapshot,
            devices,
            assignments,
            connections,
        )

        return current_fingerprint == configuration["fingerprint"]

    def _verify_live_devices(self, plan, configuration):
        """Verify that live devices still match the original draft state."""
        if self.device_safety is None:
            raise HardwareError(
                "Live device safety verification is not configured."
            )

        planned_devices = {
            item["device_id"]
            for item in plan.get("devices", [])
        }

        stored_configs = {
            item["device_id"]: item["device_config"]
            for item in configuration["device_configs"]
        }

        device_metadata = {
            item["device_id"]: item
            for item in configuration["device_configs"]
        }

        original_configs = (
            configuration.get("config_snapshot", {})
            .get("current_device_configs", {})
        )

        if planned_devices != set(stored_configs):
            raise HardwareError(
                "Stored Pico configurations do not match the resource plan."
            )

        if planned_devices != set(original_configs):
            raise HardwareError(
                "Original live Pico configurations are missing or incomplete."
            )

        for device_id in planned_devices:
            metadata = device_metadata[device_id]

            if (
                metadata["firmware_version"]
                != self.device_safety.EXPECTED_FIRMWARE
                or metadata["config_version"]
                != self.device_safety.EXPECTED_CONFIG
            ):
                raise HardwareError(
                    f"Stored firmware metadata is incompatible for {device_id}."
                )

        for device_id in sorted(planned_devices):
            try:
                actual = self.device_safety.read_configuration(device_id)
            except Exception as exc:
                raise HardwareError(
                    f"Live verification failed for {device_id}: {exc}"
                ) from exc

            expected = original_configs[device_id]

            if actual != expected:
                raise HardwareError(
                    f"Live configuration mismatch for {device_id}."
                )

    def apply_configuration_to_devices(self, config_id):
        """Apply a stored configuration and verify every device by readback."""
        if self.device_safety is None:
            raise HardwareError(
                "Live device safety verification is not configured."
            )

        configuration = self.manager.get_configuration(config_id)
        if configuration is None:
            raise HardwareError("Hardware configuration not found.")

        config_snapshot = configuration.get("config_snapshot")
        if not isinstance(config_snapshot, dict):
            raise HardwareError("Invalid configuration snapshot.")

        plan = config_snapshot.get("plan")
        if not isinstance(plan, dict):
            raise HardwareError("Stored resource plan is missing.")

        planned_devices = {
            item["device_id"]
            for item in plan.get("devices", [])
        }
        stored_configs = {
            item["device_id"]: item
            for item in configuration["device_configs"]
        }

        if not planned_devices or planned_devices != set(stored_configs):
            raise HardwareError(
                "Stored device configurations do not match the resource plan."
            )

        # Alle Geräte prüfen, bevor irgendeine Konfiguration übertragen wird.
        original_configs = config_snapshot.get(
            "current_device_configs", {}
        )

        if planned_devices != set(original_configs):
            raise HardwareError(
                "Original live Pico configurations are missing or incomplete."
            )

        for device_id in sorted(planned_devices):
            metadata = stored_configs[device_id]

            if (
                metadata["firmware_version"]
                != self.device_safety.EXPECTED_FIRMWARE
                or metadata["config_version"]
                != self.device_safety.EXPECTED_CONFIG
            ):
                raise HardwareError(
                    f"Incompatible stored firmware metadata: {device_id}."
                )

            try:
                self.device_safety.connect_and_verify(device_id)

                actual = self.device_safety.read_configuration(device_id)

            except Exception as exc:
                raise HardwareError(
                    f"Preflight failed for {device_id}: {exc}"
                ) from exc

            original = original_configs[device_id]
            desired = metadata["device_config"]

            if actual != original and actual != desired:
                raise HardwareError(
                    f"Live configuration mismatch for {device_id}. "
                    "The device changed since the configuration was created."
                )

        applied_devices = []

        for device_id in sorted(planned_devices):
            desired = stored_configs[device_id]["device_config"]

            try:
                self.device_safety.apply_configuration(
                    device_id,
                    desired,
                )
                applied_devices.append(device_id)

            except Exception as exc:
                applied = ", ".join(applied_devices) or "keines"
                raise HardwareError(
                    f"Configuration transfer failed for {device_id}: {exc}. "
                    f"Bereits erfolgreich angewendet: {applied}. "
                    "Der Gerätezustand kann teilweise verändert sein. "
                    "Keine Hardwarefreigabe erteilen."
                ) from exc

        return {
            "config_id": config_id,
            "applied_devices": applied_devices,
            "verified": True,
        }

    def approve_release(
        self,
        analysis_id,
        config_id,
        plan,
        assignments,
        current_input_snapshot,
        current_config_snapshot,
        approved_by,
    ):
        """Validate and explicitly approve one exact analysis/configuration pair."""
        analysis = self.manager.get_analysis(analysis_id)
        if analysis is None:
            raise HardwareError("Hardware analysis not found.")

        configuration = self.manager.get_configuration(config_id)
        if configuration is None:
            raise HardwareError("Hardware configuration not found.")

        if configuration["analysis_id"] != analysis_id:
            raise HardwareError(
                "Configuration does not belong to this analysis."
            )

        if not self.is_analysis_current(
            analysis_id, current_input_snapshot
        ):
            raise HardwareError(
                "Hardware analysis is outdated. A new analysis is required."
            )

        if not self.is_configuration_current(
            config_id, current_config_snapshot
        ):
            raise HardwareError("Hardware configuration is outdated.")

        if current_config_snapshot != configuration["config_snapshot"]:
            raise HardwareError(
                "Current configuration differs from the stored snapshot."
            )

        devices, stored_assignments, connections = (
            self._configuration_records(configuration)
        )

        supplied_assignments = self._normalize_assignments(assignments)
        if supplied_assignments != stored_assignments:
            raise HardwareError(
                "Provided assignments differ from persisted assignments."
            )

        if not devices:
            raise HardwareError(
                "No live Pico device configurations are stored."
            )

        self._validate_connections(stored_assignments, connections)

        validation = self.validator.validate(plan, stored_assignments)
        if not validation["valid"]:
            raise HardwareError({
                "message": "Hardware configuration validation failed.",
                "validation": validation,
            })

        self._verify_live_devices(plan, configuration)

        release_fingerprint = self._release_fingerprint(
            analysis, configuration
        )

        return self.manager.create_release(
            analysis_id=analysis_id,
            config_id=config_id,
            release_fingerprint=release_fingerprint,
            approved_by=approved_by,
        )

    def check_release_current(
        self,
        release_id,
        current_input_snapshot,
        current_config_snapshot,
    ):
        """Check whether a release still matches current analysis and config inputs."""
        release = self.manager.get_release(release_id)
        if release is None:
            return {
                "valid": False,
                "reason": "release_not_found",
            }

        analysis = self.manager.get_analysis(release["analysis_id"])
        configuration = self.manager.get_configuration(release["config_id"])

        if analysis is None or configuration is None:
            return {
                "valid": False,
                "reason": "version_data_missing",
            }

        if not self.is_analysis_current(
            analysis["analysis_id"],
            current_input_snapshot,
        ):
            return {
                "valid": False,
                "reason": "analysis_outdated",
            }

        if not self.is_configuration_current(
            configuration["config_id"],
            current_config_snapshot,
        ):
            return {
                "valid": False,
                "reason": "configuration_outdated",
            }

        if current_config_snapshot != configuration["config_snapshot"]:
            return {
                "valid": False,
                "reason": "configuration_snapshot_mismatch",
            }

        expected_fingerprint = self._release_fingerprint(
            analysis,
            configuration,
        )
        if expected_fingerprint != release["release_fingerprint"]:
            return {
                "valid": False,
                "reason": "release_fingerprint_mismatch",
            }

        try:
            if self.device_safety is None:
                raise HardwareError(
                    "Live device safety verification is not configured."
                )

            devices, assignments, connections = (
                self._configuration_records(configuration)
            )
            self._validate_connections(assignments, connections)

            if not devices:
                raise HardwareError("No Pico configurations are stored.")

            original_configs = (
                configuration.get("config_snapshot", {})
                .get("current_device_configs", {})
            )

            if set(original_configs) != {
                item["device_id"] for item in devices
            }:
                raise HardwareError(
                    "Original live Pico configurations are missing or incomplete."
                )

            for item in devices:
                device_id = item["device_id"]
                actual = self.device_safety.read_configuration(device_id)

                original = original_configs[device_id]
                desired = item["device_config"]

                if actual != original and actual != desired:
                    raise HardwareError(
                        f"Live configuration mismatch for {device_id}."
                    )

        except Exception as exc:
            return {
                "valid": False,
                "reason": "live_device_verification_failed",
                "details": str(exc),
            }

        return {
            "valid": True,
            "reason": None,
            "release_id": release_id,
            "analysis_id": analysis["analysis_id"],
            "config_id": configuration["config_id"],
        }
