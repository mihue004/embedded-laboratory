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
from test_management.test_suite_routes import test_suites_bp


class TestTestSuiteRoutes(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.projects_root = Path(self.temp_dir.name)

        self.project_path = self.projects_root / "test-project"
        self.project_path.mkdir()
        (self.project_path / "project.yaml").write_text(
            "id: test-project\n",
            encoding="utf-8",
        )

        app = Flask(
            __name__,
            template_folder=str(WEBAPP_ROOT / "templates"),
            static_folder=str(WEBAPP_ROOT / "static"),
        )
        app.config["TESTING"] = True
        app.config["PROJECTS_ROOT"] = self.projects_root

        # Benötigte Routen für die Navigation im Template.
        app.add_url_rule(
            "/",
            endpoint="index",
            view_func=lambda: "",
        )
        app.add_url_rule(
            "/projects/<project_id>",
            endpoint="project_detail",
            view_func=lambda project_id: "",
        )
        app.add_url_rule(
            "/settings",
            endpoint="settings.settings_page",
            view_func=lambda: "",
        )

        app.register_blueprint(
            test_cases_bp,
            url_prefix="/test-cases",
        )
        app.register_blueprint(
            test_suites_bp,
            url_prefix="/test-suites",
        )

        self.client = app.test_client()
        self.base_url = "/test-suites/api/test-project"
        self.test_case_url = "/test-cases/api/test-project"

    def tearDown(self):
        self.temp_dir.cleanup()

    def create_test_case(self, title="GPIO output test"):
        return self.client.post(
            self.test_case_url,
            json={
                "title": title,
                "description": "Check GPIO behavior.",
                "objective": "Verify GPIO output.",
                "preconditions": "",
                "expected_result": "GPIO output is correct.",
                "execution_type": "hardware",
            },
        )

    def create_suite(self, title="GPIO test suite"):
        return self.client.post(
            self.base_url,
            json={
                "title": title,
                "description": "GPIO related tests.",
            },
        )

    def add_test_case(self, suite_id, test_case_id):
        return self.client.post(
            f"{self.base_url}/{suite_id}/test-cases",
            json={"test_case_id": test_case_id},
        )

    def test_test_suites_page_is_rendered(self):
        response = self.client.get(
            "/test-suites/test-project"
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Test Suite Management", response.data)
        self.assertIn(b"Test Suites", response.data)

    def test_create_and_list_test_suite(self):
        response = self.create_suite()

    def test_create_and_list_test_suite(self):
        response = self.create_suite()

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json["suite_id"], "TS-000001")
        self.assertEqual(response.json["status"], "active")

        response = self.client.get(self.base_url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json["test_suites"]), 1)

    def test_sequential_suite_ids(self):
        first = self.create_suite("First suite")
        second = self.create_suite("Second suite")

        self.assertEqual(first.json["suite_id"], "TS-000001")
        self.assertEqual(second.json["suite_id"], "TS-000002")

    def test_create_suite_with_ai_source(self):
        response = self.client.post(
            self.base_url,
            json={
                "title": "Suggested suite",
                "created_by": "ai",
            },
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json["created_by"], "ai")

    def test_create_suite_rejects_invalid_data(self):
        for payload in (
            {},
            {"title": ""},
            {"title": "Invalid source", "created_by": "unknown"},
            {"title": "Invalid description", "description": 123},
        ):
            with self.subTest(payload=payload):
                response = self.client.post(
                    self.base_url,
                    json=payload,
                )
                self.assertEqual(response.status_code, 400)

    def test_get_test_suite(self):
        created = self.create_suite()
        suite_id = created.json["suite_id"]

        response = self.client.get(
            f"{self.base_url}/{suite_id}"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["title"], "GPIO test suite")
        self.assertEqual(response.json["test_cases"], [])

    def test_unknown_suite_is_rejected(self):
        response = self.client.get(
            f"{self.base_url}/TS-999999"
        )

        self.assertEqual(response.status_code, 404)

    def test_update_test_suite(self):
        created = self.create_suite()
        suite_id = created.json["suite_id"]

        response = self.client.post(
            f"{self.base_url}/{suite_id}/update",
            json={
                "changes": {
                    "title": "Updated GPIO suite",
                    "description": "Updated description.",
                }
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["title"], "Updated GPIO suite")
        self.assertEqual(response.json["description"], "Updated description.")

    def test_update_rejects_invalid_changes(self):
        created = self.create_suite()
        suite_id = created.json["suite_id"]

        for changes in (
            {},
            {"unknown": "value"},
            {"title": ""},
        ):
            with self.subTest(changes=changes):
                response = self.client.post(
                    f"{self.base_url}/{suite_id}/update",
                    json={"changes": changes},
                )
                self.assertEqual(response.status_code, 400)

    def test_add_and_remove_test_case(self):
        suite = self.create_suite().json
        test_case = self.create_test_case().json

        response = self.add_test_case(
            suite["suite_id"],
            test_case["test_case_id"],
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            len(response.json["test_cases"]),
            1,
        )

        response = self.client.post(
            f'{self.base_url}/{suite["suite_id"]}/test-cases/remove',
            json={"test_case_id": test_case["test_case_id"]},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["test_cases"], [])

    def test_inactive_test_case_can_be_assigned(self):
        suite = self.create_suite().json
        test_case = self.create_test_case().json
        test_case_id = test_case["test_case_id"]

        self.client.post(
            f"/test-cases/api/test-project/{test_case_id}/deactivate"
        )

        response = self.add_test_case(
            suite["suite_id"],
            test_case_id,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json["test_cases"][0]["status"],
            "inactive",
        )

    def test_duplicate_assignment_is_rejected(self):
        suite = self.create_suite().json
        test_case = self.create_test_case().json

        self.add_test_case(
            suite["suite_id"],
            test_case["test_case_id"],
        )

        response = self.add_test_case(
            suite["suite_id"],
            test_case["test_case_id"],
        )

        self.assertEqual(response.status_code, 400)

    def test_unknown_test_case_is_rejected(self):
        suite = self.create_suite().json

        response = self.add_test_case(
            suite["suite_id"],
            "TC-999999",
        )

        self.assertEqual(response.status_code, 404)

    def test_reorder_test_cases(self):
        suite = self.create_suite().json
        first = self.create_test_case("First test").json
        second = self.create_test_case("Second test").json
        third = self.create_test_case("Third test").json

        suite_id = suite["suite_id"]

        for test_case in (first, second, third):
            self.add_test_case(
                suite_id,
                test_case["test_case_id"],
            )

        response = self.client.post(
            f"{self.base_url}/{suite_id}/reorder",
            json={
                "test_case_ids": [
                    third["test_case_id"],
                    first["test_case_id"],
                    second["test_case_id"],
                ]
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [
                item["test_case_id"]
                for item in response.json["test_cases"]
            ],
            [
                third["test_case_id"],
                first["test_case_id"],
                second["test_case_id"],
            ],
        )

    def test_reorder_rejects_incomplete_list(self):
        suite = self.create_suite().json
        test_case = self.create_test_case().json

        self.add_test_case(
            suite["suite_id"],
            test_case["test_case_id"],
        )

        response = self.client.post(
            f'{self.base_url}/{suite["suite_id"]}/reorder',
            json={"test_case_ids": []},
        )

        self.assertEqual(response.status_code, 400)

    def test_deactivate_and_reactivate_suite(self):
        created = self.create_suite().json
        suite_id = created["suite_id"]

        response = self.client.post(
            f"{self.base_url}/{suite_id}/deactivate"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["status"], "inactive")

        response = self.client.get(
            self.base_url,
            query_string={"include_inactive": "false"},
        )

        self.assertEqual(response.json["test_suites"], [])

        response = self.client.post(
            f"{self.base_url}/{suite_id}/reactivate"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["status"], "active")

    def test_deactivation_preserves_test_case_assignments(self):
        suite = self.create_suite().json
        test_case = self.create_test_case().json
        suite_id = suite["suite_id"]

        self.add_test_case(
            suite_id,
            test_case["test_case_id"],
        )

        self.client.post(
            f"{self.base_url}/{suite_id}/deactivate"
        )

        response = self.client.get(
            f"{self.base_url}/{suite_id}"
        )

        self.assertEqual(len(response.json["test_cases"]), 1)

    def test_test_cases_and_suites_share_database(self):
        test_case = self.create_test_case()
        suite = self.create_suite()

        self.assertEqual(test_case.status_code, 201)
        self.assertEqual(suite.status_code, 201)

        database = (
            self.project_path
            / "test_management"
            / "test_cases.db"
        )

        self.assertTrue(database.is_file())

        suite_list = self.client.get(self.base_url)
        test_case_list = self.client.get(self.test_case_url)

        self.assertEqual(suite_list.status_code, 200)
        self.assertEqual(test_case_list.status_code, 200)

    def test_invalid_project_id_is_rejected(self):
        response = self.client.get(
            "/test-suites/api/invalid%21project"
        )

        self.assertEqual(response.status_code, 404)

    def test_missing_project_is_rejected(self):
        response = self.client.get(
            "/test-suites/api/unknown-project"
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

    def test_invalid_include_inactive_parameter_is_rejected(self):
        response = self.client.get(
            self.base_url,
            query_string={"include_inactive": "yes"},
        )

        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()