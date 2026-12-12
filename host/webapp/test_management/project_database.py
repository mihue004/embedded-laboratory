"""Shared project database resolution for test management."""

import re
from pathlib import Path

from flask import abort, current_app


def get_test_management_database(project_id):
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", project_id or ""):
        abort(404)

    root = Path(current_app.config["PROJECTS_ROOT"]).resolve()
    project = root / project_id

    if project.is_symlink() or not project.is_dir():
        abort(404)

    project = project.resolve()
    if project.parent != root or not (project / "project.yaml").is_file():
        abort(404)

    management_dir = project / "test_management"

    if management_dir.is_symlink():
        abort(400, "Ungültiger Test-Management-Verzeichnispfad.")

    management_dir.mkdir(parents=True, exist_ok=True)
    database = management_dir / "test_cases.db"

    if database.is_symlink():
        abort(400, "Die Test-Management-Datenbank darf kein Symlink sein.")

    return database