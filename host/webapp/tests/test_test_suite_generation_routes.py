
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

from core.test_management.test_case_manager import TestCaseManager
from core.test_management.test_suite_manager import TestSuiteManager
from test_management.test_suite_generation_routes import (
    test_suite_generation_bp,
)


class TestTestSuiteGenerationRoutes(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.projects_root = Path(self.temp_dir.name)

        self.project_path = self.projects_root / "test-project"
        self.project_path.mkdir()

        (self.project_path / "project.yaml").write_text(
            "id: test-project\n",
            encoding="utf-8",
        )

        database = self.project_path / "test_management" / "test_cases.db"
        database.parent.mkdir()

        self.manager = TestCaseManager(database)
        self.manager.initialize_database()

        self.test_cases = [
            self.create_test_case("GPIO output"),
            self.create_test_case("GPIO input"),
            self.create_test_case("UART communication"),
        ]

        app = Flask(__name__)
        app.config["TESTING"] = True
        app.config["PROJECTS_ROOT"] = self.projects_root

        app.register_blueprint(
            test_suite_generation_bp,
            url_prefix="/test-suite-generation",
        )

        self.client = app.test_client()
        self.base_url = (
            "/test-suite-generation/api/test-project"
        )

        self.suggestions = [
            {
                "title": "GPIO Tests",
                "description": "GPIO functionality.",
                "rationale": "Both tests concern GPIO.",
                "test_case_ids": [
                    self.test_cases[0]["test_case_id"],
                    self.test_cases[1]["test_case_id"],
                ],
            },
            {
                "title": "Communication Tests",
                "description": "UART functionality.",
                "rationale": "This test concerns communication.",
                "test_case_ids": [
                    self.test_cases[2]["test_case_id"],
                ],
            },
        ]

    def tearDown(self):
        self.temp_dir.cleanup()

    def create_test_case(self, title):
        return self.manager.create_test_case(
            title=title,
            description="Test description.",
            objective="Verify functionality.",
            preconditions="Device connected.",
            expected_result="Functionality works.",
            execution_type="hardware",
        )

    @patch(
        "test_management.test_suite_generation_routes.TestSuiteGenerator"
    )
    @patch(
        "test_management.test_suite_generation_routes.LLMProviderManager"
    )
    def test_generate_multiple_suite_suggestions(
        self,
        provider_manager,
        generator_class,
    ):
        generator_class.return_value.generate.return_value = {
            "suites": self.suggestions,
            "unassigned_test_case_ids": [],
        }

        response = self.client.post(
            f"{self.base_url}/generate",
            json={},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json["suites"]), 2)
        self.assertEqual(response.json["test_case_count"], 3)

        generator_class.return_value.generate.assert_called_once()

    @patch(
        "test_management.test_suite_generation_routes.TestSuiteGenerator"
    )
    @patch(
        "test_management.test_suite_generation_routes.LLMProviderManager"
    )
    def test_generate_passes_existing_suites_to_generator(
        self,
        provider_manager,
        generator_class,
    ):
        suite_manager = TestSuiteManager(
            self.project_path / "test_management" / "test_cases.db"
        )
        suite_manager.initialize_database()

        existing_suite = suite_manager.create_test_suite(
            title="Existing GPIO Suite",
            description="Already existing GPIO tests.",
        )

        expected_ids = [
            self.test_cases[0]["test_case_id"],
            self.test_cases[1]["test_case_id"],
        ]

        for test_case_id in expected_ids:
            suite_manager.add_test_case_to_suite(
                existing_suite["suite_id"],
                test_case_id,
            )

        generator_class.return_value.generate.return_value = {
            "suites": [],
            "unassigned_test_case_ids": [],
        }

        response = self.client.post(
            f"{self.base_url}/generate",
            json={},
        )

        self.assertEqual(response.status_code, 200)

        generator_class.return_value.generate.assert_called_once()

        call_args = (
            generator_class.return_value.generate.call_args
        )

        self.assertEqual(
            call_args.kwargs["existing_suites"],
            [
                {
                    "suite_id": existing_suite["suite_id"],
                    "title": "Existing GPIO Suite",
                    "description": "Already existing GPIO tests.",
                    "test_case_ids": expected_ids,
                }
            ],
        )

    def test_generate_rejects_invalid_request(self):
        response = self.client.post(
            f"{self.base_url}/generate",
            json={"unexpected": True},
        )

        self.assertEqual(response.status_code, 400)

    def test_accept_multiple_suites(self):
        response = self.client.post(
            f"{self.base_url}/accept",
            json={"suites": self.suggestions},
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json["created_count"], 2)

        suites = response.json["test_suites"]

        self.assertEqual(suites[0]["title"], "GPIO Tests")
        self.assertEqual(suites[0]["created_by"], "ai")
        self.assertEqual(
            [
                item["test_case_id"]
                for item in suites[0]["test_cases"]
            ],
            self.suggestions[0]["test_case_ids"],
        )

        self.assertEqual(suites[1]["title"], "Communication Tests")
        self.assertEqual(suites[1]["created_by"], "ai")

    def test_accept_rejects_unknown_test_case(self):
        suggestions = [
            {
                **self.suggestions[0],
                "test_case_ids": ["TC-999999"],
            }
        ]

        response = self.client.post(
            f"{self.base_url}/accept",
            json={"suites": suggestions},
        )

        self.assertEqual(response.status_code, 400)

        from core.test_management.test_suite_manager import TestSuiteManager
        suite_manager = TestSuiteManager(
            self.project_path / "test_management" / "test_cases.db"
        )

        self.assertEqual(
            suite_manager.list_test_suites(),
            [],
        )

    def test_accept_rejects_duplicate_assignment(self):
        suggestions = [
            self.suggestions[0],
            {
                **self.suggestions[1],
                "test_case_ids": [
                    self.test_cases[0]["test_case_id"]
                ],
            },
        ]

        response = self.client.post(
            f"{self.base_url}/accept",
            json={"suites": suggestions},
        )

        self.assertEqual(response.status_code, 400)

    def test_accept_rejects_inactive_test_case(self):
        test_case_id = self.test_cases[0]["test_case_id"]
        self.manager.deactivate_test_case(test_case_id)

        response = self.client.post(
            f"{self.base_url}/accept",
            json={"suites": self.suggestions},
        )

        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()
