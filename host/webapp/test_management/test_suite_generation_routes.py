
"""API routes for AI-assisted test suite generation."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "core"))

from flask import Blueprint, current_app, jsonify, request

from llm.provider_manager import LLMProviderManager
from llm.provider_client import LLMProviderError

from core.orchestrator.test_suite_generator import (
    TestSuiteGenerator,
    TestSuiteGenerationError,
)
from core.test_management.test_case_manager import (
    TestCaseError,
    TestCaseManager,
)
from core.test_management.test_suite_manager import TestSuiteManager

from host.webapp.settings.llm_config import (
    LLMConfigError,
    LLMConfigStore,
)
from host.webapp.test_management.project_database import (
    get_test_management_database,
)


test_suite_generation_bp = Blueprint(
    "test_suite_generation",
    __name__,
)


def _managers(project_id):
    database = get_test_management_database(project_id)

    test_case_manager = TestCaseManager(database)
    test_case_manager.initialize_database()

    test_suite_manager = TestSuiteManager(database)
    test_suite_manager.initialize_database()

    return test_case_manager, test_suite_manager


@test_suite_generation_bp.post("/api/<project_id>/generate")
def generate_test_suites(project_id):
    """Generate suite suggestions without persisting them."""
    data = request.get_json(silent=True)

    if not isinstance(data, dict) or data:
        return jsonify(error="Ungültige JSON-Daten."), 400

    try:
        test_case_manager, test_suite_manager = _managers(project_id)

        test_cases = test_case_manager.list_test_cases(
            include_inactive=False
        )

        active_ids = {
            item["test_case_id"]
            for item in test_cases
        }

        existing_suites = []

        for suite in test_suite_manager.list_test_suites(
            include_inactive=False
        ):
            suite_case_ids = [
                item["test_case_id"]
                for item in suite.get("test_cases", [])
                if item["test_case_id"] in active_ids
            ]

            if suite_case_ids:
                existing_suites.append({
                    "suite_id": suite["suite_id"],
                    "title": suite["title"],
                    "description": suite["description"],
                    "test_case_ids": suite_case_ids,
                })

        provider_manager = LLMProviderManager(
            config_store=LLMConfigStore()
        )

        generator = TestSuiteGenerator(provider_manager)
        result = generator.generate(
            test_cases,
            existing_suites=existing_suites,
        )

        return jsonify({
            "project_id": project_id,
            "test_case_count": len(test_cases),
            "suites": result["suites"],
            "unassigned_test_case_ids": (
                result["unassigned_test_case_ids"]
            ),
        })

    except TestSuiteGenerationError as exc:
        return jsonify(error=str(exc)), 400
    except LLMProviderError as exc:
        return jsonify(error=str(exc)), 502
    except LLMConfigError as exc:
        return jsonify(error=str(exc)), 500


@test_suite_generation_bp.post("/api/<project_id>/accept")
def accept_test_suite_suggestions(project_id):
    """Persist explicitly selected and revalidated suite suggestions."""
    data = request.get_json(silent=True)

    if not isinstance(data, dict) or set(data) != {"suites"}:
        return jsonify(error="Ungültige oder fehlende Felder."), 400

    try:
        test_case_manager, test_suite_manager = _managers(project_id)

        active_test_cases = test_case_manager.list_test_cases(
            include_inactive=False
        )

        active_ids = {
            item["test_case_id"]
            for item in active_test_cases
        }

        # Reuse the generator's validation for edited suggestions.
        validator = TestSuiteGenerator(provider_manager=None)

        validated = validator._parse_response(
            json.dumps({"suites": data["suites"]}),
            active_ids,
        )

        # All IDs are checked before the first database write.
        for suite in validated["suites"]:
            for test_case_id in suite["test_case_ids"]:
                if test_case_id not in active_ids:
                    return jsonify(
                        error=(
                            "Mindestens ein Test Case ist unbekannt "
                            "oder nicht mehr aktiv."
                        )
                    ), 400

        created_suites = []

        for suggestion in validated["suites"]:
            suite = test_suite_manager.create_test_suite(
                title=suggestion["title"],
                description=suggestion["description"],
                created_by="ai",
            )

            for test_case_id in suggestion["test_case_ids"]:
                suite = test_suite_manager.add_test_case_to_suite(
                    suite["suite_id"],
                    test_case_id,
                )

            created_suites.append(suite)

        return jsonify({
            "project_id": project_id,
            "created_count": len(created_suites),
            "test_suites": created_suites,
        }), 201

    except TestSuiteGenerationError as exc:
        return jsonify(error=str(exc)), 400
    except TestCaseError as exc:
        return jsonify(error=str(exc)), 400
    except TypeError:
        return jsonify(error="Ungültige Suite-Daten."), 400
