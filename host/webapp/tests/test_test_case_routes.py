import sys
import tempfile
import unittest
from pathlib import Path

from flask import Flask

ROOT = Path(__file__).resolve().parents[3]
WEBAPP_ROOT = ROOT / "host" / "webapp"

sys.path.insert(0, str(WEBAPP_ROOT))
sys.path.insert(0, str(ROOT))

from test_management.test_case_routes import test_cases_bp


class TestTestCaseRoutes(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.projects_root = Path(self.temp_dir.name)

        self.project_path = self.projects_root / "test-project"
        self.project_path.mkdir()
        (self.project_path / "project.yaml").write_text(
            "id: test-project\n",
            encoding="utf-8",
        )

        app = Flask(__name__)
        app.config["TESTING"] = True
        app.config["PROJECTS_ROOT"] = self.projects_root
        app.register_blueprint(
            test_cases_bp,
            url_prefix="/test-cases",
        )

        self.client = app.test_client()
        self.base_url = "/test-cases/api/test-project"

    def tearDown(self):
        self.temp_dir.cleanup()

    def create_test_case(self):
        return self.client.post(
            self.base_url,
            json={
                "title": "USB serial initialization",
                "description": "Check USB serial startup.",
                "objective": "Verify serial communication.",
                "preconditions": "",
                "expected_result": "Serial output is available.",
                "execution_type": "software",
                "steps": [
                    {
                        "description": "Start the application.",
                        "expected_result": "Application starts.",
                        "parameters": {},
                    }
                ],
            },
        )

    def test_create_and_list_test_case(self):
        response = self.create_test_case()

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json["test_case_id"], "TC-000001")
        self.assertEqual(response.json["current_version"], 1)

        database = (
            self.project_path
            / "test_management"
            / "test_cases.db"
        )
        self.assertTrue(database.is_file())

        response = self.client.get(self.base_url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json["test_cases"]), 1)

    def test_get_test_case(self):
        created = self.create_test_case()
        test_case_id = created.json["test_case_id"]

        response = self.client.get(
            f"{self.base_url}/{test_case_id}"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json["definition"]["title"],
            "USB serial initialization",
        )
        self.assertEqual(len(response.json["steps"]), 1)

    def test_create_test_case_with_requirements(self):
        response = self.client.post(
            self.base_url,
            json={
                "title": "GPIO verification",
                "description": "Check GPIO behavior.",
                "objective": "Verify GPIO output.",
                "preconditions": "",
                "expected_result": "GPIO output is correct.",
                "execution_type": "hardware",
                "requirement_ids": [
                    "REQ-000001",
                    "REQ-000002",
                ],
            },
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            response.json["requirement_ids"],
            ["REQ-000001", "REQ-000002"],
        )

        test_case_id = response.json["test_case_id"]
        fetched = self.client.get(
            f"{self.base_url}/{test_case_id}"
        )

        self.assertEqual(fetched.status_code, 200)
        self.assertEqual(
            fetched.json["requirement_ids"],
            ["REQ-000001", "REQ-000002"],
        )

    def test_update_test_case_requirements(self):
        created = self.client.post(
            self.base_url,
            json={
                "title": "GPIO verification",
                "description": "Check GPIO behavior.",
                "objective": "Verify GPIO output.",
                "preconditions": "",
                "expected_result": "GPIO output is correct.",
                "execution_type": "hardware",
                "requirement_ids": ["REQ-000001"],
            },
        )

        test_case_id = created.json["test_case_id"]

        response = self.client.post(
            f"{self.base_url}/{test_case_id}/update",
            json={
                "changes": {},
                "requirement_ids": [
                    "REQ-000002",
                    "REQ-000003",
                ],
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json["requirement_ids"],
            ["REQ-000002", "REQ-000003"],
        )
        self.assertEqual(response.json["current_version"], 1)

    def test_update_creates_new_version(self):
        created = self.create_test_case()
        test_case_id = created.json["test_case_id"]

        response = self.client.post(
            f"{self.base_url}/{test_case_id}/update",
            json={
                "changes": {
                    "title": "USB serial startup check",
                }
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["current_version"], 2)
        self.assertEqual(
            response.json["definition"]["title"],
            "USB serial startup check",
        )

    def test_version_history_contains_steps(self):
        created = self.create_test_case()
        test_case_id = created.json["test_case_id"]

        response = self.client.get(
            f"{self.base_url}/{test_case_id}/history"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json), 1)
        self.assertEqual(len(response.json[0]["steps"]), 1)

    def test_deactivate_and_reactivate(self):
        created = self.create_test_case()
        test_case_id = created.json["test_case_id"]

        response = self.client.post(
            f"{self.base_url}/{test_case_id}/deactivate"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["status"], "inactive")
        self.assertEqual(response.json["current_version"], 1)

        response = self.client.get(
            self.base_url,
            query_string={"include_inactive": "false"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["test_cases"], [])

        response = self.client.post(
            f"{self.base_url}/{test_case_id}/reactivate"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["status"], "active")
        self.assertEqual(response.json["current_version"], 1)

    def test_invalid_project_id_is_rejected(self):
        response = self.client.get(
            "/test-cases/api/invalid%21project"
        )

        self.assertEqual(response.status_code, 404)

    def test_missing_project_is_rejected(self):
        response = self.client.get(
            "/test-cases/api/unknown-project"
        )

        self.assertEqual(response.status_code, 404)

    def test_project_without_project_file_is_rejected(self):
        project = self.projects_root / "incomplete-project"
        project.mkdir()

        response = self.client.get(
            "/test-cases/api/incomplete-project"
        )

        self.assertEqual(response.status_code, 404)

    def test_symlink_project_is_rejected(self):
        with tempfile.TemporaryDirectory() as external_dir:
            linked_project = self.projects_root / "linked-project"
            linked_project.symlink_to(external_dir)

            response = self.client.get(
                "/test-cases/api/linked-project"
            )

        self.assertEqual(response.status_code, 404)

    def test_symlink_management_directory_is_rejected(self):
        with tempfile.TemporaryDirectory() as external_dir:
            management_dir = self.project_path / "test_management"
            management_dir.symlink_to(external_dir)

            response = self.client.get(self.base_url)

        self.assertEqual(response.status_code, 400)

    def test_symlink_database_is_rejected(self):
        management_dir = self.project_path / "test_management"
        management_dir.mkdir()

        with tempfile.NamedTemporaryFile() as external_file:
            database = management_dir / "test_cases.db"
            database.symlink_to(external_file.name)

            response = self.client.get(self.base_url)

        self.assertEqual(response.status_code, 400)

    def test_invalid_json_is_rejected(self):
        response = self.client.post(
            self.base_url,
            data="invalid",
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 400)

    def test_unknown_test_case_is_rejected(self):
        response = self.client.get(
            f"{self.base_url}/TC-999999"
        )

        self.assertEqual(response.status_code, 404)

    def test_invalid_version_parameter_is_rejected(self):
        response = self.client.get(
            f"{self.base_url}/TC-000001",
            query_string={"version": "invalid"},
        )

        self.assertEqual(response.status_code, 400)

    def test_invalid_include_inactive_parameter_is_rejected(self):
        response = self.client.get(
            self.base_url,
            query_string={"include_inactive": "yes"},
        )

        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()
