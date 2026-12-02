"""Web API and page for project requirements."""

import re
from pathlib import Path

from flask import (
    Blueprint, abort, current_app, jsonify, render_template, request
)

from core.requirements.requirements_manager import (
    RequirementsError,
    RequirementsManager,
)

requirements_bp = Blueprint("requirements", __name__)


def _project_manager(project_id):
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", project_id or ""):
        abort(404)

    root = Path(current_app.config["PROJECTS_ROOT"]).resolve()
    project = root / project_id

    if project.is_symlink() or not project.is_dir():
        abort(404)

    project = project.resolve()
    if project.parent != root or not (project / "project.yaml").is_file():
        abort(404)

    requirements_dir = project / "requirements"
    if requirements_dir.is_symlink():
        abort(400, "Ungültiger Requirements-Verzeichnispfad.")

    requirements_dir.mkdir(parents=True, exist_ok=True)
    database = requirements_dir / "requirements.db"

    if database.is_symlink():
        abort(400, "Die Requirements-Datenbank darf kein Symlink sein.")

    manager = RequirementsManager(database)
    manager.initialize_database()
    return manager


@requirements_bp.get("/<project_id>")
def requirements_page(project_id):
    _project_manager(project_id)

    return render_template(
        "requirements.html",
        project_id=project_id,
    )


@requirements_bp.get("/api/<project_id>")
def list_requirements(project_id):
    manager = _project_manager(project_id)
    return jsonify({
        "project_id": project_id,
        "requirements": manager.list_requirements(),
    })


@requirements_bp.post("/api/<project_id>")
def create_requirement(project_id):
    manager = _project_manager(project_id)
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify(error="Ungültige JSON-Daten."), 400

    try:
        requirement = manager.create_requirement(**data)
        return jsonify(requirement), 201
    except TypeError:
        return jsonify(error="Unvollständige oder unbekannte Felder."), 400
    except RequirementsError as exc:
        return jsonify(error=str(exc)), 400


@requirements_bp.post("/api/<project_id>/<requirement_id>/update")
def update_requirement(project_id, requirement_id):
    manager = _project_manager(project_id)
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify(error="Ungültige JSON-Daten."), 400

    try:
        return jsonify(manager.update_requirement(requirement_id, data))
    except RequirementsError as exc:
        return jsonify(error=str(exc)), 400


@requirements_bp.post("/api/<project_id>/<requirement_id>/deactivate")
def deactivate_requirement(project_id, requirement_id):
    manager = _project_manager(project_id)

    try:
        return jsonify(manager.deactivate_requirement(requirement_id))
    except RequirementsError as exc:
        return jsonify(error=str(exc)), 400


@requirements_bp.post("/api/<project_id>/<requirement_id>/reactivate")
def reactivate_requirement(project_id, requirement_id):
    manager = _project_manager(project_id)

    try:
        return jsonify(manager.reactivate_requirement(requirement_id))
    except RequirementsError as exc:
        return jsonify(error=str(exc)), 400


@requirements_bp.get("/api/<project_id>/<requirement_id>/history")
def requirement_history(project_id, requirement_id):
    manager = _project_manager(project_id)
    return jsonify(manager.get_history(requirement_id))
