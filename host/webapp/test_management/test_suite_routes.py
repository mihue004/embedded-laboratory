"""Web API for project test suite management."""

from flask import Blueprint, abort, jsonify, render_template, request

from core.test_management.test_case_manager import TestCaseError
from core.test_management.test_suite_manager import TestSuiteManager
from host.webapp.test_management.project_database import (
    get_test_management_database,
)

test_suites_bp = Blueprint("test_suites", __name__)


@test_suites_bp.get("/<project_id>")
def test_suites_page(project_id):
    _test_suite_manager(project_id)
    return render_template(
        "test_suites.html",
        project_id=project_id,
    )


def _test_suite_manager(project_id):
    database = get_test_management_database(project_id)

    manager = TestSuiteManager(database)
    manager.initialize_database()
    return manager


def _error_status(exc):
    message = str(exc)

    if message in {
        "Test Suite not found.",
        "Test Case not found.",
    }:
        return 404

    return 400


@test_suites_bp.get("/api/<project_id>")
def list_test_suites(project_id):
    manager = _test_suite_manager(project_id)

    include_inactive = request.args.get(
        "include_inactive", "true"
    ).lower()

    if include_inactive not in {"true", "false"}:
        return jsonify(error="Ungültiger Wert für include_inactive."), 400

    return jsonify({
        "project_id": project_id,
        "test_suites": manager.list_test_suites(
            include_inactive=include_inactive == "true"
        ),
    })


@test_suites_bp.post("/api/<project_id>")
def create_test_suite(project_id):
    manager = _test_suite_manager(project_id)
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify(error="Ungültige JSON-Daten."), 400

    try:
        suite = manager.create_test_suite(**data)
        return jsonify(suite), 201
    except TypeError:
        return jsonify(error="Unvollständige oder unbekannte Felder."), 400
    except TestCaseError as exc:
        return jsonify(error=str(exc)), 400


@test_suites_bp.get("/api/<project_id>/<suite_id>")
def get_test_suite(project_id, suite_id):
    manager = _test_suite_manager(project_id)
    suite = manager.get_test_suite(suite_id)

    if suite is None:
        abort(404)

    return jsonify(suite)


@test_suites_bp.post("/api/<project_id>/<suite_id>/update")
def update_test_suite(project_id, suite_id):
    manager = _test_suite_manager(project_id)
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify(error="Ungültige JSON-Daten."), 400

    try:
        suite = manager.update_test_suite(
            suite_id,
            data.get("changes"),
        )
        return jsonify(suite)
    except TestCaseError as exc:
        return jsonify(error=str(exc)), _error_status(exc)


@test_suites_bp.post("/api/<project_id>/<suite_id>/test-cases")
def add_test_case_to_suite(project_id, suite_id):
    manager = _test_suite_manager(project_id)
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify(error="Ungültige JSON-Daten."), 400

    if set(data) != {"test_case_id"}:
        return jsonify(error="Ungültige oder fehlende Felder."), 400

    try:
        suite = manager.add_test_case_to_suite(
            suite_id,
            data["test_case_id"],
        )
        return jsonify(suite)
    except TestCaseError as exc:
        return jsonify(error=str(exc)), _error_status(exc)


@test_suites_bp.post(
    "/api/<project_id>/<suite_id>/test-cases/remove"
)
def remove_test_case_from_suite(project_id, suite_id):
    manager = _test_suite_manager(project_id)
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify(error="Ungültige JSON-Daten."), 400

    if set(data) != {"test_case_id"}:
        return jsonify(error="Ungültige oder fehlende Felder."), 400

    try:
        suite = manager.remove_test_case_from_suite(
            suite_id,
            data["test_case_id"],
        )
        return jsonify(suite)
    except TestCaseError as exc:
        return jsonify(error=str(exc)), _error_status(exc)


@test_suites_bp.post("/api/<project_id>/<suite_id>/reorder")
def reorder_test_cases(project_id, suite_id):
    manager = _test_suite_manager(project_id)
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify(error="Ungültige JSON-Daten."), 400

    if set(data) != {"test_case_ids"}:
        return jsonify(error="Ungültige oder fehlende Felder."), 400

    try:
        suite = manager.reorder_test_cases(
            suite_id,
            data["test_case_ids"],
        )
        return jsonify(suite)
    except TestCaseError as exc:
        return jsonify(error=str(exc)), _error_status(exc)


@test_suites_bp.post("/api/<project_id>/<suite_id>/deactivate")
def deactivate_test_suite(project_id, suite_id):
    manager = _test_suite_manager(project_id)

    try:
        return jsonify(manager.deactivate_test_suite(suite_id))
    except TestCaseError as exc:
        return jsonify(error=str(exc)), _error_status(exc)


@test_suites_bp.post("/api/<project_id>/<suite_id>/reactivate")
def reactivate_test_suite(project_id, suite_id):
    manager = _test_suite_manager(project_id)

    try:
        return jsonify(manager.reactivate_test_suite(suite_id))
    except TestCaseError as exc:
        return jsonify(error=str(exc)), _error_status(exc)