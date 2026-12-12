
"""API routes for AI-assisted test case generation."""

import json
import re
from pathlib import Path

import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "core"))

from flask import Blueprint, current_app, jsonify, request

from llm.provider_manager import LLMProviderManager
from llm.provider_client import LLMProviderError
from core.orchestrator.test_case_generator import (
    TestCaseGenerator,
    TestCaseGenerationError,
)
from core.requirements.requirements_manager import (
    RequirementsError,
    RequirementsManager,
)
from core.test_management.test_case_manager import (
    TestCaseError,
    TestCaseManager,
)
from host.webapp.settings.llm_config import LLMConfigError, LLMConfigStore
from host.webapp.test_management.project_database import (
    get_test_management_database,
)


test_case_generation_bp = Blueprint(
    "test_case_generation",
    __name__,
)


def _requirements_manager(project_id):
    """Resolve the project's existing Requirements database safely."""
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", project_id or ""):
        return None, (jsonify(error="Ungültige Projekt-ID."), 400)

    root = Path(current_app.config["PROJECTS_ROOT"]).resolve()
    project = root / project_id

    if project.is_symlink() or not project.is_dir():
        return None, (jsonify(error="Projekt nicht gefunden."), 404)

    project = project.resolve()

    if project.parent != root or not (project / "project.yaml").is_file():
        return None, (jsonify(error="Projekt nicht gefunden."), 404)

    requirements_dir = project / "requirements"

    if requirements_dir.is_symlink():
        return None, (
            jsonify(error="Ungültiger Requirements-Verzeichnispfad."),
            400,
        )

    database = requirements_dir / "requirements.db"

    if database.is_symlink():
        return None, (
            jsonify(error="Die Requirements-Datenbank darf kein Symlink sein."),
            400,
        )

    if not database.is_file():
        return None, (
            jsonify(error="Requirements-Datenbank nicht gefunden."),
            404,
        )

    return RequirementsManager(database), None


def _selected_requirements(manager, requirement_ids):
    """Return selected active requirements or raise a generation error."""
    if (
        not isinstance(requirement_ids, list)
        or not requirement_ids
        or any(
            not isinstance(item, str) or not item.strip()
            for item in requirement_ids
        )
        or len(requirement_ids) != len(set(requirement_ids))
    ):
        raise TestCaseGenerationError(
            "Bitte gültige Requirements auswählen."
        )

    active_requirements = manager.list_requirements(
        include_inactive=False
    )
    active_by_id = {
        item["requirement_id"]: item
        for item in active_requirements
    }

    if any(item not in active_by_id for item in requirement_ids):
        raise TestCaseGenerationError(
            "Mindestens ein ausgewähltes Requirement ist unbekannt "
            "oder nicht mehr aktiv."
        )

    return [
        active_by_id[requirement_id]
        for requirement_id in requirement_ids
    ]


@test_case_generation_bp.post("/api/<project_id>/generate")
def generate_test_cases(project_id):
    """Generate suggestions without writing to the Test Case database."""
    manager, error = _requirements_manager(project_id)

    if error:
        return error

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify(error="Ungültige JSON-Daten."), 400

    try:
        requirements = _selected_requirements(
            manager,
            data.get("requirement_ids"),
        )

        generator_input = [
            {
                "id": item["requirement_id"],
                "title": item["title"],
                "description": item["description"],
                "rationale": item["rationale"],
                "acceptance_criteria": item["acceptance_criteria"],
                "priority": item["priority"],
                "verification_method": item["verification_method"],
                "verification_reference": item["verification_reference"],
            }
            for item in requirements
        ]

        provider_manager = LLMProviderManager(
            config_store=LLMConfigStore()
        )
        generator = TestCaseGenerator(provider_manager)
        result = generator.generate(generator_input)

        return jsonify({
            "project_id": project_id,
            "requirement_count": len(generator_input),
            "test_cases": result["test_cases"],
        })

    except (TestCaseGenerationError, RequirementsError) as exc:
        return jsonify(error=str(exc)), 400
    except LLMProviderError as exc:
        return jsonify(error=str(exc)), 502
    except LLMConfigError as exc:
        return jsonify(error=str(exc)), 500


@test_case_generation_bp.post("/api/<project_id>/accept")
def accept_test_case_suggestion(project_id):
    """Persist one explicitly accepted and revalidated AI suggestion."""
    manager, error = _requirements_manager(project_id)

    if error:
        return error

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify(error="Ungültige JSON-Daten."), 400

    try:
        selected = _selected_requirements(
            manager,
            data.get("selected_requirement_ids"),
        )

        selected_ids = {
            item["requirement_id"]
            for item in selected
        }

        suggestion = data.get("suggestion")

        if not isinstance(suggestion, dict):
            return jsonify(error="Ungültiger Test Case Vorschlag."), 400

        # Reuse the generator's complete validation for edited suggestions.
        validator = TestCaseGenerator(provider_manager=None)
        validated = validator._parse_response(
            json.dumps({"test_cases": [suggestion]}),
            selected_ids,
        )["test_cases"][0]

        # The Test Case database is only opened after explicit acceptance.
        database = get_test_management_database(project_id)
        test_case_manager = TestCaseManager(database)
        test_case_manager.initialize_database()

        test_case = test_case_manager.create_test_case(
            title=validated["title"],
            description=validated["description"],
            objective=validated["objective"],
            preconditions=validated["preconditions"],
            expected_result=validated["expected_result"],
            execution_type=validated["execution_type"],
            steps=validated["steps"],
            requirement_ids=validated["requirement_ids"],
            created_by="ai",
        )

        return jsonify(test_case), 201

    except TestCaseGenerationError as exc:
        return jsonify(error=str(exc)), 400
    except (TestCaseError, RequirementsError) as exc:
        return jsonify(error=str(exc)), 400
    except TypeError:
        return jsonify(error="Ungültige oder unvollständige Test Case Daten."), 400
