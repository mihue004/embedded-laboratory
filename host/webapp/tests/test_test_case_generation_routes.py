
import json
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

from core.requirements.requirements_manager import RequirementsManager
from test_management.test_case_generation_routes import (
    test_case_generation_bp,
)


class TestTestCaseGenerationRoutes(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.projects_root = Path(self.temp_dir.name)

        self.project_path = self.projects_root / "test-project"
        self.project_path.mkdir()
        (self.project_path / "project.yaml").write_text(
            "id: test-project\n",
            encoding="utf-8",
        )

        requirements_dir = self.project_path / "requirements"
        requirements_dir.mkdir()

        self.requirements_manager = RequirementsManager(
            requirements_dir / "requirements.db"
        )
        self.requirements_manager.initialize_database()

        self.requirement = self.requirements_manager.create_requirement(
            title="GPIO 13 output",
            description="GPIO 13 must provide a digital signal.",
            rationale="Enable external signal measurement.",
            acceptance_criteria="A digital output is available.",
            priority="high",
            verification_method="test",
        )

        app = Flask(__name__)
        app.config["TESTING"] = True
        app.config["PROJECTS_ROOT"] = self.projects_root
        app.register_blueprint(
            test_case_generation_bp,
            url_prefix="/test-case-generation",
        )

        self.client = app.test_client()
        self.base_url = (
            "/test-case-generation/api/test-project"
        )

        self.suggestion = {
            "title": "GPIO 13 output verification",
            "description": "Check the digital output.",
            "objective": "Verify GPIO 13 output.",
            "preconditions": "ESP32 is connected.",
            "expected_result": "GPIO 13 provides a digital signal.",
            "execution_type": "hardware",
            "requirement_ids": [
                self.requirement["requirement_id"]
            ],
            "steps": [
                {
                    "description": "Measure GPIO 13.",
                    "expected_result": "Digital signal detected.",
                    "parameters": {
                        "signal": "GPIO13",
                        "measurement": "digital_level",
                    },
                }
            ],
        }

    def tearDown(self):
        self.temp_dir.cleanup()

    @patch(
        "test_management.test_case_generation_routes.TestCaseGenerator"
    )
    @patch(
        "test_management.test_case_generation_routes.LLMProviderManager"
    )
    def test_generate_suggestions(
        self,
        provider_manager,
        generator_class,
    ):
        generator_class.return_value.generate.return_value = {
            "test_cases": [self.suggestion]
        }

        response = self.client.post(
            f"{self.base_url}/generate",
            json={
                "requirement_ids": [
                    self.requirement["requirement_id"]
                ]
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json["test_cases"]), 1)

        # Generation must not create the Test Case database.
        self.assertFalse(
            (self.project_path / "test_management").exists()
        )

    def test_generation_rejects_unknown_requirement(self):
        response = self.client.post(
            f"{self.base_url}/generate",
            json={"requirement_ids": ["REQ-UNKNOWN"]},
        )

        self.assertEqual(response.status_code, 400)

    def test_generation_rejects_inactive_requirement(self):
        requirement_id = self.requirement["requirement_id"]
        self.requirements_manager.deactivate_requirement(
            requirement_id
        )

        response = self.client.post(
            f"{self.base_url}/generate",
            json={"requirement_ids": [requirement_id]},
        )

        self.assertEqual(response.status_code, 400)

    def test_accept_suggestion_creates_ai_test_case(self):
        response = self.client.post(
            f"{self.base_url}/accept",
            json={
                "selected_requirement_ids": [
                    self.requirement["requirement_id"]
                ],
                "suggestion": self.suggestion,
            },
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            response.json["test_case_id"],
            "TC-000001",
        )
        self.assertEqual(
            response.json["definition"]["created_by"],
            "ai",
        )
        self.assertEqual(
            response.json["requirement_ids"],
            [self.requirement["requirement_id"]],
        )
        self.assertEqual(
            response.json["steps"][0]["parameters"]["signal"],
            "GPIO13",
        )

    def test_accept_rejects_requirement_not_selected(self):
        suggestion = json.loads(json.dumps(self.suggestion))
        suggestion["requirement_ids"] = ["REQ-UNKNOWN"]

        response = self.client.post(
            f"{self.base_url}/accept",
            json={
                "selected_requirement_ids": [
                    self.requirement["requirement_id"]
                ],
                "suggestion": suggestion,
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(
            (self.project_path / "test_management").exists()
        )

    def test_accept_rejects_inactive_requirement(self):
        requirement_id = self.requirement["requirement_id"]
        self.requirements_manager.deactivate_requirement(
            requirement_id
        )

        response = self.client.post(
            f"{self.base_url}/accept",
            json={
                "selected_requirement_ids": [requirement_id],
                "suggestion": self.suggestion,
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(
            (self.project_path / "test_management").exists()
        )


if __name__ == "__main__":
    unittest.main()
