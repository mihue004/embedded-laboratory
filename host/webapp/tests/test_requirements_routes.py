
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from flask import Flask

ROOT = Path(__file__).resolve().parents[3]
WEBAPP_ROOT = ROOT / "host" / "webapp"

sys.path.insert(0, str(WEBAPP_ROOT))
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "core"))

from analysis.requirements_analysis_routes import requirements_analysis_bp
from core.requirements.requirements_manager import RequirementsManager


class TestRequirementsRoutes(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.projects_root = Path(self.temp_dir.name)

        self.project_path = self.projects_root / "test-project"
        self.project_path.mkdir()

        requirements_dir = self.project_path / "requirements"
        requirements_dir.mkdir()

        self.database_path = requirements_dir / "requirements.db"
        self.manager = RequirementsManager(self.database_path)
        self.manager.initialize_database()
        self.manager.create_requirement(
            title="USB serial initialization",
            description="Firmware initializes USB serial output.",
            rationale="Serial communication is required for diagnostics.",
            acceptance_criteria="USB serial output is available after startup.",
            priority="high",
            verification_method="test",
            verification_reference="HW-SERIAL-001",
        )

        app = Flask(__name__)
        app.config["TESTING"] = True
        app.config["PROJECTS_ROOT"] = self.projects_root
        app.register_blueprint(
            requirements_analysis_bp,
            url_prefix="/projects",
        )

        self.client = app.test_client()

    def tearDown(self):
        self.temp_dir.cleanup()

    @patch("analysis.requirements_analysis_routes.RequirementsAnalyzer")
    @patch("analysis.requirements_analysis_routes.LLMProviderManager")
    @patch("analysis.requirements_analysis_routes.LLMConfigStore")
    def test_analysis_success(
        self, mock_store, mock_manager, mock_analyzer
    ):
        expected = {
            "findings": [
                {
                    "requirement_id": "REQ-000001",
                    "severity": "warning",
                    "category": "testability",
                    "finding": "Expected output is unspecified.",
                    "suggestion": "Define the startup message.",
                }
            ]
        }

        mock_analyzer.return_value.analyze.return_value = expected

        response = self.client.post(
            "/projects/test-project/requirements-analysis"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["analysis"], expected)
        self.assertEqual(response.json["requirement_count"], 1)

        analyzer_input = (
            mock_analyzer.return_value.analyze.call_args.args[0]
        )
        self.assertEqual(analyzer_input[0]["id"], "REQ-000001")
        self.assertEqual(
            analyzer_input[0]["title"],
            "USB serial initialization",
        )

        mock_analyzer.return_value.analyze.assert_called_once()

    def test_invalid_project_id_is_rejected(self):
        response = self.client.post(
            "/projects/invalid%21project/requirements-analysis"
        )

        self.assertEqual(response.status_code, 400)

    def test_missing_project_is_rejected(self):
        response = self.client.post(
            "/projects/unknown-project/requirements-analysis"
        )

        self.assertEqual(response.status_code, 404)

    @patch("analysis.requirements_analysis_routes.LLMConfigStore")
    def test_empty_requirements_are_rejected(self, mock_store):
        empty_project = self.projects_root / "empty-project"
        requirements_dir = empty_project / "requirements"
        requirements_dir.mkdir(parents=True)

        manager = RequirementsManager(
            requirements_dir / "requirements.db"
        )
        manager.initialize_database()

        response = self.client.post(
            "/projects/empty-project/requirements-analysis"
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn(
            "No active requirements",
            response.json["error"],
        )
        mock_store.assert_not_called()

    def test_symlink_project_is_rejected(self):
        with tempfile.TemporaryDirectory() as external_dir:
            linked_project = self.projects_root / "linked-project"
            linked_project.symlink_to(external_dir)

            response = self.client.post(
                "/projects/linked-project/requirements-analysis"
            )

        self.assertEqual(response.status_code, 404)


if __name__ == "__main__":
    unittest.main()
