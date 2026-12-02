
"""API routes for AI-based requirement analysis."""

import re

from flask import Blueprint, current_app, jsonify

from core.llm.provider_manager import LLMProviderManager
from core.llm.provider_client import LLMProviderError
from core.orchestrator.requirements_analyzer import (
    RequirementsAnalyzer,
    RequirementsAnalysisError,
)
from core.requirements.requirements_manager import (
    RequirementsError,
    RequirementsManager,
)
from host.webapp.settings.llm_config import LLMConfigError, LLMConfigStore


requirements_analysis_bp = Blueprint(
    "requirements_analysis",
    __name__,
)


@requirements_analysis_bp.post("/<project_id>/requirements-analysis")
def analyze_requirements(project_id):
    """Analyze active project requirements using the configured LLM."""

    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", project_id):
        return jsonify({"error": "Invalid project ID."}), 400

    projects_root = current_app.config["PROJECTS_ROOT"]
    project_path = projects_root / project_id

    if not project_path.is_dir() or project_path.is_symlink():
        return jsonify({"error": "Project not found."}), 404

    database_path = project_path / "requirements" / "requirements.db"

    if not database_path.is_file():
        return jsonify({"error": "Requirements database not found."}), 404

    try:
        manager = RequirementsManager(database_path)
        requirements = manager.list_requirements(include_inactive=False)

        if not requirements:
            return jsonify({
                "error": "No active requirements available for analysis."
            }), 400

        analyzer_input = [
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

    except (OSError, RequirementsError) as exc:
        return jsonify({"error": str(exc)}), 400

    try:
        provider_manager = LLMProviderManager(
            config_store=LLMConfigStore()
        )
        analyzer = RequirementsAnalyzer(provider_manager)

        result = analyzer.analyze(analyzer_input)

        return jsonify({
            "project_id": project_id,
            "requirement_count": len(analyzer_input),
            "analysis": result,
        })

    except RequirementsAnalysisError as exc:
        return jsonify({"error": str(exc)}), 502
    except LLMProviderError as exc:
        return jsonify({"error": str(exc)}), 502
    except LLMConfigError as exc:
        return jsonify({"error": str(exc)}), 500
