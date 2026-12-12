"""Web API for project test case management."""

from flask import (
    Blueprint,
    abort,
    jsonify,
    render_template,
    request,
)

from core.test_management.test_case_manager import (
    TestCaseError,
    TestCaseManager,
)

from host.webapp.test_management.project_database import (
    get_test_management_database,
)

test_cases_bp = Blueprint("test_cases", __name__)

@test_cases_bp.get("/<project_id>")
def test_cases_page(project_id):
    _test_case_manager(project_id)
    return render_template(
        "test_cases.html",
        project_id=project_id,
    )

def _test_case_manager(project_id):
    database = get_test_management_database(project_id)

    manager = TestCaseManager(database)
    manager.initialize_database()
    return manager


@test_cases_bp.get("/api/<project_id>")
def list_test_cases(project_id):
    manager = _test_case_manager(project_id)

    include_inactive = request.args.get(
        "include_inactive", "true"
    ).lower()

    if include_inactive not in {"true", "false"}:
        return jsonify(error="Ungültiger Wert für include_inactive."), 400

    return jsonify({
        "project_id": project_id,
        "test_cases": manager.list_test_cases(
            include_inactive=include_inactive == "true"
        ),
    })


@test_cases_bp.post("/api/<project_id>")
def create_test_case(project_id):
    manager = _test_case_manager(project_id)
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify(error="Ungültige JSON-Daten."), 400

    try:
        test_case = manager.create_test_case(**data)
        return jsonify(test_case), 201
    except TypeError:
        return jsonify(error="Unvollständige oder unbekannte Felder."), 400
    except TestCaseError as exc:
        return jsonify(error=str(exc)), 400


@test_cases_bp.get("/api/<project_id>/<test_case_id>")
def get_test_case(project_id, test_case_id):
    manager = _test_case_manager(project_id)

    version_value = request.args.get("version")
    version = None

    if version_value is not None:
        try:
            version = int(version_value)
        except ValueError:
            return jsonify(error="Ungültige Versionsnummer."), 400

    test_case = manager.get_test_case(test_case_id, version=version)

    if test_case is None:
        abort(404)

    return jsonify(test_case)


@test_cases_bp.post("/api/<project_id>/<test_case_id>/update")
def update_test_case(project_id, test_case_id):
    manager = _test_case_manager(project_id)
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify(error="Ungültige JSON-Daten."), 400

    changes = data.get("changes", {})
    steps = data.get("steps")
    requirement_ids = data.get("requirement_ids")
    created_by = data.get("created_by", "manual")

    try:
        test_case = manager.update_test_case(
            test_case_id,
            changes,
            steps=steps,
            requirement_ids=requirement_ids,
            created_by=created_by,
        )
        return jsonify(test_case)
    except TestCaseError as exc:
        status = 404 if str(exc) == "Test Case not found." else 400
        return jsonify(error=str(exc)), status
    except TypeError:
        return jsonify(error="Ungültige oder unbekannte Felder."), 400


@test_cases_bp.post("/api/<project_id>/<test_case_id>/deactivate")
def deactivate_test_case(project_id, test_case_id):
    manager = _test_case_manager(project_id)

    try:
        return jsonify(manager.deactivate_test_case(test_case_id))
    except TestCaseError as exc:
        return jsonify(error=str(exc)), 400


@test_cases_bp.post("/api/<project_id>/<test_case_id>/reactivate")
def reactivate_test_case(project_id, test_case_id):
    manager = _test_case_manager(project_id)

    try:
        return jsonify(manager.reactivate_test_case(test_case_id))
    except TestCaseError as exc:
        return jsonify(error=str(exc)), 400


@test_cases_bp.get("/api/<project_id>/<test_case_id>/history")
def test_case_history(project_id, test_case_id):
    manager = _test_case_manager(project_id)

    if manager.get_test_case(test_case_id) is None:
        abort(404)

    return jsonify(manager.get_version_history(test_case_id))
