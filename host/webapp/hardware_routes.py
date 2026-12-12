"""API routes for hardware requirement analysis."""

import re
from pathlib import Path

from flask import Blueprint, current_app, jsonify, request

from core.requirements.requirements_manager import RequirementsManager
from core.test_management.test_suite_manager import TestSuiteManager
from host.webapp.test_management.project_database import (
    get_test_management_database,
)
from core.llm.provider_manager import LLMProviderManager
from core.llm.provider_client import LLMProviderError
from core.orchestrator.hardware_signal_analyzer import (
    HardwareSignalAnalyzer,
    HardwareSignalAnalysisError,
)
from host.webapp.settings.llm_config import LLMConfigError, LLMConfigStore

from core.hardware_management.hardware_manager import (
    HardwareManager,
    HardwareError,
)
from core.hardware_management.hardware_version_manager import (
    HardwareVersionManager,
)
from core.hardware_management.hardware_resource_planner import (
    HardwareResourcePlanner,
    HardwarePlanningError,
)
from core.hardware_management.hardware_configuration_builder import (
    HardwareConfigurationBuilder,
)
from settings.routes import device_manager, device_safety

from settings.routes import device_manager, device_safety

hardware_bp = Blueprint("hardware", __name__)


def _project_databases(project_id):
    """Resolve project databases without following project-controlled symlinks."""

    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", project_id or ""):
        return None, None, None, (jsonify(error="Ungültige Projekt-ID."), 400)

    # Reuse the existing project validation for test management.
    test_database = get_test_management_database(project_id)

    root = Path(current_app.config["PROJECTS_ROOT"]).resolve()
    project = root / project_id

    requirements_dir = project / "requirements"
    hardware_dir = project / "hardware_management"

    if requirements_dir.is_symlink() or hardware_dir.is_symlink():
        return None, None, None, (
            jsonify(error="Ungültiger Projekt-Datenbankpfad."),
            400,
        )

    requirements_dir.mkdir(parents=True, exist_ok=True)
    hardware_dir.mkdir(parents=True, exist_ok=True)

    requirements_database = requirements_dir / "requirements.db"
    hardware_database = hardware_dir / "hardware.db"

    if requirements_database.is_symlink() or hardware_database.is_symlink():
        return None, None, None, (
            jsonify(error="Datenbanken dürfen keine Symlinks sein."),
            400,
        )

    return (
        test_database,
        requirements_database,
        hardware_database,
        None,
    )

def _build_current_input_snapshot(
    project_id,
    scope_type,
    scope_snapshot,
    test_database,
    requirements_database,
):
    suites_manager = TestSuiteManager(test_database)
    suites_manager.initialize_database()

    requirements_manager = RequirementsManager(requirements_database)
    requirements_manager.initialize_database()

    active_suites = suites_manager.list_test_suites(
        include_inactive=False
    )

    if scope_type == "all":
        selected_suites = active_suites
    else:
        active_suite_map = {
            suite["suite_id"]: suite for suite in active_suites
        }
        suite_ids = scope_snapshot.get("suite_ids", [])

        if not suite_ids or any(
            suite_id not in active_suite_map for suite_id in suite_ids
        ):
            raise HardwareError(
                "Eine oder mehrere ursprünglich ausgewählte Test Suites "
                "fehlen oder sind inzwischen inaktiv."
            )

        selected_suites = [
            active_suite_map[suite_id] for suite_id in suite_ids
        ]

    requirement_map = {
        item["requirement_id"]: item
        for item in requirements_manager.list_requirements(
            include_inactive=False
        )
    }

    test_cases = {}
    suite_snapshots = []

    for suite in selected_suites:
        suite_snapshots.append({
            "suite_id": suite["suite_id"],
            "title": suite["title"],
            "description": suite["description"],
        })

        for suite_case in suite["test_cases"]:
            if suite_case["status"] != "active":
                continue

            test_case_id = suite_case["test_case_id"]

            if test_case_id not in test_cases:
                test_case = suites_manager.get_test_case(test_case_id)

                if test_case is None or test_case["status"] != "active":
                    continue

                active_requirement_ids = [
                    requirement_id
                    for requirement_id in test_case["requirement_ids"]
                    if requirement_id in requirement_map
                ]

                test_cases[test_case_id] = {
                    "test_case_id": test_case_id,
                    "version": test_case["current_version"],
                    "definition": test_case["definition"],
                    "steps": test_case["steps"],
                    "requirement_ids": active_requirement_ids,
                    "suite_ids": [],
                }

            if suite["suite_id"] not in test_cases[test_case_id]["suite_ids"]:
                test_cases[test_case_id]["suite_ids"].append(
                    suite["suite_id"]
                )

    used_requirement_ids = sorted({
        requirement_id
        for test_case in test_cases.values()
        for requirement_id in test_case["requirement_ids"]
    })

    return {
        "project_id": project_id,
        "scope_type": scope_type,
        "suites": suite_snapshots,
        "test_cases": sorted(
            test_cases.values(),
            key=lambda item: item["test_case_id"],
        ),
        "requirements": [
            requirement_map[requirement_id]
            for requirement_id in sorted(requirement_map)
        ],
    }

@hardware_bp.post("/api/<project_id>/analyses")
def create_hardware_analysis(project_id):
    """Create an immutable snapshot of selected test suites and requirements."""

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify(error="Ungültige JSON-Daten."), 400

    if set(data) - {"scope_type", "suite_ids"}:
        return jsonify(error="Unbekannte Eingabefelder."), 400

    scope_type = data.get("scope_type")
    suite_ids = data.get("suite_ids")

    if scope_type not in {"all", "selected"}:
        return jsonify(error="scope_type muss 'all' oder 'selected' sein."), 400

    if scope_type == "all":
        if suite_ids is not None:
            return jsonify(
                error="suite_ids sind bei scope_type='all' nicht erlaubt."
            ), 400
    else:
        if (
            not isinstance(suite_ids, list)
            or not suite_ids
            or any(
                not isinstance(item, str) or not item.strip()
                for item in suite_ids
            )
            or len(set(suite_ids)) != len(suite_ids)
        ):
            return jsonify(
                error="Für 'selected' ist eine eindeutige, nicht leere "
                      "Liste von Suite-IDs erforderlich."
            ), 400

    (
        test_database,
        requirements_database,
        hardware_database,
        error_response,
    ) = _project_databases(project_id)

    if error_response:
        return error_response

    suites_manager = TestSuiteManager(test_database)
    suites_manager.initialize_database()

    requirements_manager = RequirementsManager(requirements_database)
    requirements_manager.initialize_database()

    active_suites = suites_manager.list_test_suites(
        include_inactive=False
    )
    active_suite_map = {
        suite["suite_id"]: suite
        for suite in active_suites
    }

    if scope_type == "all":
        selected_suites = active_suites
    else:
        missing = [
            suite_id
            for suite_id in suite_ids
            if suite_id not in active_suite_map
        ]
        if missing:
            return jsonify(
                error="Eine oder mehrere Suites fehlen oder sind inaktiv.",
                suite_ids=missing,
            ), 404

        selected_suites = [
            active_suite_map[suite_id]
            for suite_id in suite_ids
        ]

    if not selected_suites:
        return jsonify(
            error="Keine aktiven Test Suites für die Analyse vorhanden."
        ), 400

    active_requirements = requirements_manager.list_requirements(
        include_inactive=False
    )
    requirement_map = {
        item["requirement_id"]: item
        for item in active_requirements
    }

    test_cases = {}
    suite_snapshots = []

    for suite in selected_suites:
        suite_snapshots.append({
            "suite_id": suite["suite_id"],
            "title": suite["title"],
            "description": suite["description"],
        })

        for suite_case in suite["test_cases"]:
            if suite_case["status"] != "active":
                continue

            test_case_id = suite_case["test_case_id"]

            if test_case_id not in test_cases:
                test_case = suites_manager.get_test_case(test_case_id)

                if test_case is None or test_case["status"] != "active":
                    continue

                active_requirement_ids = [
                    requirement_id
                    for requirement_id in test_case["requirement_ids"]
                    if requirement_id in requirement_map
                ]

                test_cases[test_case_id] = {
                    "test_case_id": test_case_id,
                    "version": test_case["current_version"],
                    "definition": test_case["definition"],
                    "steps": test_case["steps"],
                    "requirement_ids": active_requirement_ids,
                    "suite_ids": [],
                }

            if suite["suite_id"] not in test_cases[test_case_id]["suite_ids"]:
                test_cases[test_case_id]["suite_ids"].append(
                    suite["suite_id"]
                )

    requirement_snapshots = [
        requirement_map[requirement_id]
        for requirement_id in sorted(requirement_map)
    ]

    input_snapshot = {
        "project_id": project_id,
        "scope_type": scope_type,
        "suites": suite_snapshots,
        "test_cases": sorted(
            test_cases.values(),
            key=lambda item: item["test_case_id"],
        ),
        "requirements": requirement_snapshots,
    }

    scope_snapshot = {
        "suite_ids": [suite["suite_id"] for suite in selected_suites],
        "suite_titles": [suite["title"] for suite in selected_suites],
    }

    hardware_manager = HardwareManager(hardware_database)
    hardware_manager.initialize_database()

    fingerprint = HardwareVersionManager._analysis_fingerprint(
        scope_type,
        scope_snapshot,
        input_snapshot,
    )

    analysis = hardware_manager.create_analysis(
        scope_type=scope_type,
        scope_snapshot=scope_snapshot,
        input_fingerprint=fingerprint,
        input_snapshot=input_snapshot,
        created_by="manual",
    )

    return jsonify({
        "project_id": project_id,
        "analysis": analysis,
        "summary": {
            "suite_count": len(suite_snapshots),
            "test_case_count": len(test_cases),
            "requirement_count": len(requirement_snapshots),
        },
    }), 201

@hardware_bp.post("/api/<project_id>/analyses/<analysis_id>/signal-analysis")
def analyze_hardware_signals(project_id, analysis_id):
    """Create a new immutable analysis version with AI-derived signals."""

    (
        test_database,
        requirements_database,
        hardware_database,
        error_response,
    ) = _project_databases(project_id)

    if error_response:
        return error_response

    manager = HardwareManager(hardware_database)
    manager.initialize_database()

    parent = manager.get_analysis(analysis_id)
    if parent is None:
        return jsonify(error="Hardware-Analyse nicht gefunden."), 404

    if parent["input_snapshot"].get("project_id") != project_id:
        return jsonify(error="Analyse gehört zu einem anderen Projekt."), 400

    if (
        parent["signals"]
        or parent["buses"]
        or parent["scope_snapshot"].get("signal_analysis_completed")
        or manager.has_derived_analysis(analysis_id)
    ):
        return jsonify(
            error="Für diese Analyse existiert bereits eine "
                  "Signal-Analyseversion."
        ), 409

    try:
        provider_manager = LLMProviderManager(
            config_store=LLMConfigStore()
        )
        analyzer = HardwareSignalAnalyzer(provider_manager)

        proposal = analyzer.analyze(parent["input_snapshot"])

        version_manager = HardwareVersionManager(manager)
        new_analysis = manager.create_analysis_with_signals(
            scope_type=parent["scope_type"],
            scope_snapshot=parent["scope_snapshot"],
            input_fingerprint=parent["input_fingerprint"],
            input_snapshot=parent["input_snapshot"],
            buses=proposal["buses"],
            signals=proposal["signals"],
            derived_from_analysis_id=analysis_id,
            created_by="ai",
        )

        return jsonify({
            "project_id": project_id,
            "parent_analysis_id": analysis_id,
            "analysis": new_analysis,
            "findings": proposal["findings"],
            "summary": {
                "bus_count": len(new_analysis["buses"]),
                "signal_count": len(new_analysis["signals"]),
            },
        }), 201

    except HardwareSignalAnalysisError as exc:
        return jsonify(error=str(exc)), 502
    except LLMProviderError as exc:
        return jsonify(error=str(exc)), 502
    except LLMConfigError as exc:
        return jsonify(error=str(exc)), 500
    except (ValueError, HardwareError) as exc:
        return jsonify(error=str(exc)), 400

@hardware_bp.post(
    "/api/<project_id>/analyses/<analysis_id>/resource-plan"
)
def create_hardware_resource_plan(project_id, analysis_id):
    """Create a resource plan using connected and verified Pico devices."""

    (
        test_database,
        requirements_database,
        hardware_database,
        error_response,
    ) = _project_databases(project_id)

    if error_response:
        return error_response

    manager = HardwareManager(hardware_database)
    manager.initialize_database()

    analysis = manager.get_analysis(analysis_id)

    if analysis is None:
        return jsonify(error="Hardware-Analyse nicht gefunden."), 404

    if analysis["input_snapshot"].get("project_id") != project_id:
        return jsonify(error="Analyse gehört zu einem anderen Projekt."), 400

    if not analysis["scope_snapshot"].get("signal_analysis_completed"):
        return jsonify(
            error="Für diese Analyse wurde noch keine Signal-Analyse erstellt."
        ), 409

    try:
        overview = device_manager.get_device_overview()

        connected_devices = [
            {
                "device_id": device["device_id"],
                "connected": True,
            }
            for device in overview.get("devices", [])
            if device.get("connected") and device.get("assignable", True)
        ]

        planner = HardwareResourcePlanner()
        plan = planner.plan(
            analysis_id,
            manager.list_signals(analysis_id),
            manager.list_buses(analysis_id),
            connected_devices,
        )

        used_device_ids = sorted({
            assignment["device_id"]
            for assignment in plan["assignments"]
        })

        verified_devices = {}

        for device_id in used_device_ids:
            verified_devices[device_id] = (
                device_safety.connect_and_verify(device_id)
            )

        return jsonify({
            "project_id": project_id,
            "analysis_id": analysis_id,
            "plan": plan,
            "verified_devices": verified_devices,
        }), 200

    except HardwarePlanningError as exc:
        return jsonify(error=str(exc)), 409
    except (RuntimeError, TimeoutError, OSError, ValueError) as exc:
        return jsonify(
            error=f"Hardware-Plan konnte nicht sicher erstellt werden: {exc}"
        ), 409

@hardware_bp.post(
    "/api/<project_id>/analyses/<analysis_id>/configurations"
)
def create_hardware_configuration(project_id, analysis_id):
    """Build and persist a validated hardware configuration draft."""

    (
        test_database,
        requirements_database,
        hardware_database,
        error_response,
    ) = _project_databases(project_id)

    if error_response:
        return error_response

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify(error="Ungültige JSON-Daten."), 400

    if set(data) != {"assignments", "connections"}:
        return jsonify(
            error="Erwartet werden assignments und connections."
        ), 400

    assignments_input = data["assignments"]
    connections = data["connections"]

    if not isinstance(assignments_input, list):
        return jsonify(error="assignments muss eine Liste sein."), 400

    if not isinstance(connections, list):
        return jsonify(error="connections muss eine Liste sein."), 400

    manager = HardwareManager(hardware_database)
    manager.initialize_database()

    analysis = manager.get_analysis(analysis_id)

    if analysis is None:
        return jsonify(error="Hardware-Analyse nicht gefunden."), 404

    if analysis["input_snapshot"].get("project_id") != project_id:
        return jsonify(error="Analyse gehört zu einem anderen Projekt."), 400

    if not analysis["scope_snapshot"].get("signal_analysis_completed"):
        return jsonify(
            error="Für diese Analyse fehlt die Signal-Analyse."
        ), 409

    try:
        # Nur aktuell verbundene und zuweisbare Geräte berücksichtigen.
        overview = device_manager.get_device_overview()

        connected_devices = [
            {
                "device_id": device["device_id"],
                "connected": True,
            }
            for device in overview.get("devices", [])
            if device.get("connected") and device.get("assignable", True)
        ]

        # Ressourcenplan serverseitig neu berechnen.
        planner = HardwareResourcePlanner()
        plan = planner.plan(
            analysis_id,
            manager.list_signals(analysis_id),
            manager.list_buses(analysis_id),
            connected_devices,
        )

        planned_assignments = {
            item["signal_id"]: item
            for item in plan["assignments"]
        }

        # Der Client darf nur Signal-ID und GPIO bestimmen.
        physical_assignments = []
        seen_signals = set()

        for item in assignments_input:
            if (
                not isinstance(item, dict)
                or set(item) != {"signal_id", "gpio"}
            ):
                return jsonify(
                    error="Jede Zuordnung benötigt signal_id und gpio."
                ), 400

            signal_id = item["signal_id"]
            gpio = item["gpio"]

            if (
                isinstance(signal_id, bool)
                or not isinstance(signal_id, int)
                or isinstance(gpio, bool)
                or not isinstance(gpio, int)
            ):
                return jsonify(
                    error="signal_id und gpio müssen Ganzzahlen sein."
                ), 400

            if signal_id in seen_signals:
                return jsonify(
                    error="Ein Signal darf nur einmal zugeordnet werden."
                ), 400

            seen_signals.add(signal_id)

            planned = planned_assignments.get(signal_id)

            if planned is None:
                return jsonify(
                    error=f"Signal {signal_id} ist nicht im Ressourcenplan."
                ), 400

            assignment = dict(planned)
            assignment["gpio"] = gpio
            physical_assignments.append(assignment)

        # Builder prüft GPIO-Kompatibilität und physische Verbindungen.
        current_device_configs = {}

        for device in plan["devices"]:
            device_id = device["device_id"]
            current_device_configs[device_id] = (
                device_safety.read_configuration(device_id)
            )

        builder = HardwareConfigurationBuilder()
        result = builder.build(
            analysis,
            plan,
            physical_assignments,
            connections,
            current_device_configs=current_device_configs,
        )

        # Alle tatsächlich verwendeten Picos live verifizieren.
        used_device_ids = sorted({
            item["device_id"]
            for item in result["device_configs"]
        })

        verified_devices = {}

        for device_id in used_device_ids:
            verified_devices[device_id] = (
                device_safety.connect_and_verify(device_id)
            )

        # Erst nach erfolgreicher Validierung und Firmwareprüfung speichern.
        version_manager = HardwareVersionManager(manager)

        configuration = version_manager.create_configuration(
            analysis_id=analysis_id,
            config_snapshot=result["config_snapshot"],
            device_configs=result["device_configs"],
            pin_assignments=result["pin_assignments"],
            connections=result["connections"],
            created_by="manual",
        )

        return jsonify({
            "project_id": project_id,
            "analysis_id": analysis_id,
            "configuration": configuration,
            "verified_devices": verified_devices,
        }), 201

    except HardwarePlanningError as exc:
        return jsonify(error=str(exc)), 409
    except (HardwareError, ValueError) as exc:
        return jsonify(error=str(exc)), 400
    except (RuntimeError, TimeoutError, OSError) as exc:
        return jsonify(
            error=f"Hardware konnte nicht sicher geprüft werden: {exc}"
        ), 409

@hardware_bp.route(
    "/api/<project_id>/configurations/latest",
    methods=["GET"],
)
def get_latest_hardware_configuration(project_id):
    """Return the latest persisted hardware configuration for a project."""

    (
        test_database,
        requirements_database,
        hardware_database,
        error_response,
    ) = _project_databases(project_id)

    if error_response:
        return error_response

    manager = HardwareManager(hardware_database)
    manager.initialize_database()

    result = manager.get_latest_configuration_for_project(project_id)

    if result is None:
        return jsonify(error="Keine gespeicherte Hardware-Konfiguration."), 404

    return jsonify({
        "project_id": project_id,
        **result,
    }), 200


@hardware_bp.post(
    "/api/<project_id>/configurations/<config_id>/apply"
)
def apply_hardware_configuration(project_id, config_id):
    """Apply a stored configuration to its verified Pico devices."""

    (
        test_database,
        requirements_database,
        hardware_database,
        error_response,
    ) = _project_databases(project_id)

    if error_response:
        return error_response

    data = request.get_json(silent=True)

    if not isinstance(data, dict) or data.get("confirm") is not True:
        return jsonify(
            error="Die Übernahme muss ausdrücklich bestätigt werden."
        ), 400

    manager = HardwareManager(hardware_database)
    manager.initialize_database()

    configuration = manager.get_configuration(config_id)

    if configuration is None:
        return jsonify(error="Hardware-Konfiguration nicht gefunden."), 404

    analysis = manager.get_analysis(configuration["analysis_id"])

    if (
        analysis is None
        or analysis["input_snapshot"].get("project_id") != project_id
    ):
        return jsonify(
            error="Konfiguration gehört nicht zu diesem Projekt."
        ), 400

    try:
        version_manager = HardwareVersionManager(
            manager,
            device_safety=device_safety,
        )

        result = version_manager.apply_configuration_to_devices(config_id)

        return jsonify({
            "project_id": project_id,
            **result,
        }), 200

    except HardwareError as exc:
        return jsonify(error=str(exc)), 409

@hardware_bp.post(
    "/api/<project_id>/configurations/<config_id>/approve"
)
def approve_hardware_configuration(project_id, config_id):
    """Validate current inputs and explicitly approve a hardware release."""

    (
        test_database,
        requirements_database,
        hardware_database,
        error_response,
    ) = _project_databases(project_id)

    if error_response:
        return error_response

    manager = HardwareManager(hardware_database)
    manager.initialize_database()

    configuration = manager.get_configuration(config_id)

    if configuration is None:
        return jsonify(error="Hardware-Konfiguration nicht gefunden."), 404

    analysis = manager.get_analysis(configuration["analysis_id"])

    if (
        analysis is None
        or analysis["input_snapshot"].get("project_id") != project_id
    ):
        return jsonify(
            error="Konfiguration gehört nicht zu diesem Projekt."
        ), 400

    try:
        current_input_snapshot = _build_current_input_snapshot(
            project_id,
            analysis["scope_type"],
            analysis["scope_snapshot"],
            test_database,
            requirements_database,
        )

        overview = device_manager.get_device_overview()

        connected_devices = [
            {
                "device_id": device["device_id"],
                "connected": True,
            }
            for device in overview.get("devices", [])
            if device.get("connected") and device.get("assignable", True)
        ]

        plan = HardwareResourcePlanner().plan(
            analysis["analysis_id"],
            manager.list_signals(analysis["analysis_id"]),
            manager.list_buses(analysis["analysis_id"]),
            connected_devices,
        )

        version_manager = HardwareVersionManager(
            manager,
            device_safety=device_safety,
        )

        devices, assignments, connections = (
            version_manager._configuration_records(configuration)
        )

        rebuilt = HardwareConfigurationBuilder().build(
            analysis,
            plan,
            assignments,
            connections,
            current_device_configs=(
                configuration["config_snapshot"].get(
                    "current_device_configs", {}
                )
            ),
        )

        if rebuilt["config_snapshot"] != configuration["config_snapshot"]:
            return jsonify(
                error="Die gespeicherte Konfiguration stimmt nicht mehr "
                      "mit dem aktuellen Ressourcenplan überein."
            ), 409

        rebuilt_records = (
            rebuilt["device_configs"],
            rebuilt["pin_assignments"],
            rebuilt["connections"],
        )

        stored_records = (devices, assignments, connections)

        if rebuilt_records != stored_records:
            return jsonify(
                error="Die gespeicherten Geräte-, Pin- oder "
                      "Verbindungsdaten stimmen nicht mehr überein."
            ), 409

        release = version_manager.approve_release(
            analysis_id=analysis["analysis_id"],
            config_id=config_id,
            plan=plan,
            assignments=assignments,
            current_input_snapshot=current_input_snapshot,
            current_config_snapshot=rebuilt["config_snapshot"],
            approved_by="manual",
        )

        return jsonify({
            "project_id": project_id,
            "release": release,
        }), 201

    except HardwarePlanningError as exc:
        return jsonify(error=str(exc)), 409
    except (HardwareError, ValueError) as exc:
        return jsonify(error=str(exc)), 409
    except (RuntimeError, TimeoutError, OSError) as exc:
        return jsonify(
            error=f"Freigabe konnte nicht sicher geprüft werden: {exc}"
        ), 409