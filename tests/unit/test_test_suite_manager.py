"""Tests for the SQLite-based test suite manager."""

import tempfile
import unittest
from pathlib import Path

from core.test_management.test_case_manager import TestCaseError
from core.test_management.test_suite_manager import TestSuiteManager


class TestTestSuiteManager(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "test_management.db"
        self.manager = TestSuiteManager(self.database_path)
        self.manager.initialize_database()

    def tearDown(self):
        self.temp_dir.cleanup()

    def create_test_case(self, title="GPIO output test"):
        return self.manager.create_test_case(
            title=title,
            description="Check GPIO output.",
            objective="Verify GPIO behavior.",
            preconditions="Device is connected.",
            expected_result="Output matches expected level.",
            execution_type="hardware",
        )

    def test_create_test_suite_assigns_id_and_initial_values(self):
        result = self.manager.create_test_suite(
            title="GPIO output tests",
            description="Tests for GPIO output behavior.",
        )

        self.assertEqual(result["suite_id"], "TS-000001")
        self.assertEqual(result["title"], "GPIO output tests")
        self.assertEqual(
            result["description"],
            "Tests for GPIO output behavior.",
        )
        self.assertEqual(result["status"], "active")
        self.assertEqual(result["created_by"], "manual")
        self.assertEqual(result["test_cases"], [])

    def test_test_suite_ids_are_sequential(self):
        first = self.manager.create_test_suite(title="First suite")
        second = self.manager.create_test_suite(title="Second suite")

        self.assertEqual(first["suite_id"], "TS-000001")
        self.assertEqual(second["suite_id"], "TS-000002")

    def test_create_test_suite_with_ai_source(self):
        result = self.manager.create_test_suite(
            title="Suggested suite",
            created_by="ai",
        )

        self.assertEqual(result["created_by"], "ai")

    def test_get_test_suite_returns_existing_suite(self):
        created = self.manager.create_test_suite(title="GPIO tests")

        result = self.manager.get_test_suite(created["suite_id"])

        self.assertEqual(result["suite_id"], created["suite_id"])
        self.assertEqual(result["title"], "GPIO tests")

    def test_get_nonexistent_test_suite_returns_none(self):
        self.assertIsNone(
            self.manager.get_test_suite("TS-999999")
        )

    def test_list_test_suites_returns_all_suites(self):
        self.manager.create_test_suite(title="First suite")
        self.manager.create_test_suite(title="Second suite")

        result = self.manager.list_test_suites()

        self.assertEqual(len(result), 2)
        self.assertEqual(
            [suite["suite_id"] for suite in result],
            ["TS-000001", "TS-000002"],
        )

    def test_empty_title_is_rejected(self):
        with self.assertRaises(TestCaseError):
            self.manager.create_test_suite(title=" ")

    def test_non_string_title_is_rejected(self):
        with self.assertRaises(TestCaseError):
            self.manager.create_test_suite(title=None)

    def test_non_string_description_is_rejected(self):
        with self.assertRaises(TestCaseError):
            self.manager.create_test_suite(
                title="GPIO tests",
                description=None,
            )

    def test_invalid_creation_source_is_rejected(self):
        with self.assertRaises(TestCaseError):
            self.manager.create_test_suite(
                title="GPIO tests",
                created_by="unknown",
            )

    def test_update_test_suite_changes_title_and_description(self):
        created = self.manager.create_test_suite(
            title="Original title",
            description="Original description",
        )

        updated = self.manager.update_test_suite(
            created["suite_id"],
            {
                "title": "Updated title",
                "description": "Updated description",
            },
        )

        self.assertEqual(updated["title"], "Updated title")
        self.assertEqual(updated["description"], "Updated description")
        self.assertEqual(updated["suite_id"], created["suite_id"])

    def test_update_test_suite_strips_whitespace(self):
        created = self.manager.create_test_suite(title="Original")

        updated = self.manager.update_test_suite(
            created["suite_id"],
            {
                "title": "  Updated  ",
                "description": "  Description  ",
            },
        )

        self.assertEqual(updated["title"], "Updated")
        self.assertEqual(updated["description"], "Description")

    def test_update_test_suite_rejects_empty_changes(self):
        created = self.manager.create_test_suite(title="Original")

        with self.assertRaises(TestCaseError):
            self.manager.update_test_suite(created["suite_id"], {})

    def test_update_test_suite_rejects_empty_title(self):
        created = self.manager.create_test_suite(title="Original")

        with self.assertRaises(TestCaseError):
            self.manager.update_test_suite(
                created["suite_id"],
                {"title": " "},
            )

    def test_update_test_suite_rejects_non_string_description(self):
        created = self.manager.create_test_suite(title="Original")

        with self.assertRaises(TestCaseError):
            self.manager.update_test_suite(
                created["suite_id"],
                {"description": None},
            )

    def test_update_test_suite_rejects_unsupported_fields(self):
        created = self.manager.create_test_suite(title="Original")

        with self.assertRaises(TestCaseError):
            self.manager.update_test_suite(
                created["suite_id"],
                {"status": "inactive"},
            )

    def test_update_nonexistent_test_suite_is_rejected(self):
        with self.assertRaises(TestCaseError):
            self.manager.update_test_suite(
                "TS-999999",
                {"title": "Updated"},
            )

    def test_add_test_case_to_suite(self):
        suite = self.manager.create_test_suite(title="GPIO tests")
        test_case = self.create_test_case()

        result = self.manager.add_test_case_to_suite(
            suite["suite_id"],
            test_case["test_case_id"],
        )

        self.assertEqual(len(result["test_cases"]), 1)
        self.assertEqual(
            result["test_cases"][0]["test_case_id"],
            test_case["test_case_id"],
        )
        self.assertEqual(result["test_cases"][0]["position"], 1)

    def test_test_case_can_belong_to_multiple_suites(self):
        first_suite = self.manager.create_test_suite(title="Suite 1")
        second_suite = self.manager.create_test_suite(title="Suite 2")
        test_case = self.create_test_case()

        self.manager.add_test_case_to_suite(
            first_suite["suite_id"],
            test_case["test_case_id"],
        )
        self.manager.add_test_case_to_suite(
            second_suite["suite_id"],
            test_case["test_case_id"],
        )

        self.assertEqual(
            len(self.manager.get_test_suite(first_suite["suite_id"])["test_cases"]),
            1,
        )
        self.assertEqual(
            len(self.manager.get_test_suite(second_suite["suite_id"])["test_cases"]),
            1,
        )

    def test_inactive_test_case_can_be_added_to_suite(self):
        suite = self.manager.create_test_suite(title="GPIO tests")
        test_case = self.create_test_case()

        self.manager.deactivate_test_case(test_case["test_case_id"])

        result = self.manager.add_test_case_to_suite(
            suite["suite_id"],
            test_case["test_case_id"],
        )

        self.assertEqual(len(result["test_cases"]), 1)
        self.assertEqual(result["test_cases"][0]["status"], "inactive")

    def test_duplicate_assignment_is_rejected(self):
        suite = self.manager.create_test_suite(title="GPIO tests")
        test_case = self.create_test_case()

        self.manager.add_test_case_to_suite(
            suite["suite_id"],
            test_case["test_case_id"],
        )

        with self.assertRaises(TestCaseError):
            self.manager.add_test_case_to_suite(
                suite["suite_id"],
                test_case["test_case_id"],
            )

    def test_assignment_to_nonexistent_suite_is_rejected(self):
        test_case = self.create_test_case()

        with self.assertRaises(TestCaseError):
            self.manager.add_test_case_to_suite(
                "TS-999999",
                test_case["test_case_id"],
            )

    def test_assignment_of_nonexistent_test_case_is_rejected(self):
        suite = self.manager.create_test_suite(title="GPIO tests")

        with self.assertRaises(TestCaseError):
            self.manager.add_test_case_to_suite(
                suite["suite_id"],
                "TC-999999",
            )

    def test_remove_test_case_from_suite(self):
        suite = self.manager.create_test_suite(title="GPIO tests")
        test_case = self.create_test_case()

        self.manager.add_test_case_to_suite(
            suite["suite_id"],
            test_case["test_case_id"],
        )

        result = self.manager.remove_test_case_from_suite(
            suite["suite_id"],
            test_case["test_case_id"],
        )

        self.assertEqual(result["test_cases"], [])
        self.assertIsNotNone(
            self.manager.get_test_case(test_case["test_case_id"])
        )

    def test_remove_nonexistent_assignment_is_rejected(self):
        suite = self.manager.create_test_suite(title="GPIO tests")

        with self.assertRaises(TestCaseError):
            self.manager.remove_test_case_from_suite(
                suite["suite_id"],
                "TC-999999",
            )

    def test_reorder_test_cases_changes_order(self):
        suite = self.manager.create_test_suite(title="GPIO tests")
        test_cases = [
            self.create_test_case("Test A"),
            self.create_test_case("Test B"),
            self.create_test_case("Test C"),
        ]

        for test_case in test_cases:
            self.manager.add_test_case_to_suite(
                suite["suite_id"],
                test_case["test_case_id"],
            )

        reordered_ids = [
            test_cases[2]["test_case_id"],
            test_cases[0]["test_case_id"],
            test_cases[1]["test_case_id"],
        ]

        result = self.manager.reorder_test_cases(
            suite["suite_id"],
            reordered_ids,
        )

        self.assertEqual(
            [item["test_case_id"] for item in result["test_cases"]],
            reordered_ids,
        )
        self.assertEqual(
            [item["position"] for item in result["test_cases"]],
            [1, 2, 3],
        )

    def test_reorder_test_cases_rejects_incomplete_list(self):
        suite = self.manager.create_test_suite(title="GPIO tests")
        first = self.create_test_case("Test A")
        second = self.create_test_case("Test B")

        for test_case in (first, second):
            self.manager.add_test_case_to_suite(
                suite["suite_id"],
                test_case["test_case_id"],
            )

        with self.assertRaises(TestCaseError):
            self.manager.reorder_test_cases(
                suite["suite_id"],
                [first["test_case_id"]],
            )

    def test_reorder_test_cases_rejects_duplicate_ids(self):
        suite = self.manager.create_test_suite(title="GPIO tests")
        test_case = self.create_test_case()

        self.manager.add_test_case_to_suite(
            suite["suite_id"],
            test_case["test_case_id"],
        )

        with self.assertRaises(TestCaseError):
            self.manager.reorder_test_cases(
                suite["suite_id"],
                [test_case["test_case_id"], test_case["test_case_id"]],
            )

    def test_reorder_test_cases_rejects_invalid_input(self):
        suite = self.manager.create_test_suite(title="GPIO tests")

        with self.assertRaises(TestCaseError):
            self.manager.reorder_test_cases(suite["suite_id"], "TC-000001")

        with self.assertRaises(TestCaseError):
            self.manager.reorder_test_cases(suite["suite_id"], [None])

    def test_reorder_test_cases_rejects_nonexistent_suite(self):
        with self.assertRaises(TestCaseError):
            self.manager.reorder_test_cases("TS-999999", [])

    def test_reorder_empty_suite_accepts_empty_list(self):
        suite = self.manager.create_test_suite(title="Empty suite")

        result = self.manager.reorder_test_cases(
            suite["suite_id"],
            [],
        )

        self.assertEqual(result["test_cases"], [])

    def test_deactivate_test_suite(self):
        suite = self.manager.create_test_suite(title="GPIO tests")

        result = self.manager.deactivate_test_suite(suite["suite_id"])

        self.assertEqual(result["status"], "inactive")

    def test_reactivate_test_suite(self):
        suite = self.manager.create_test_suite(title="GPIO tests")
        self.manager.deactivate_test_suite(suite["suite_id"])

        result = self.manager.reactivate_test_suite(suite["suite_id"])

        self.assertEqual(result["status"], "active")

    def test_invalid_test_suite_status_changes_are_rejected(self):
        suite = self.manager.create_test_suite(title="GPIO tests")

        with self.assertRaises(TestCaseError):
            self.manager.deactivate_test_suite("TS-999999")

        self.manager.deactivate_test_suite(suite["suite_id"])

        with self.assertRaises(TestCaseError):
            self.manager.deactivate_test_suite(suite["suite_id"])

        with self.assertRaises(TestCaseError):
            self.manager.reactivate_test_suite("TS-999999")

        self.manager.reactivate_test_suite(suite["suite_id"])

        with self.assertRaises(TestCaseError):
            self.manager.reactivate_test_suite(suite["suite_id"])

    def test_deactivating_suite_preserves_test_case_assignments(self):
        suite = self.manager.create_test_suite(title="GPIO tests")
        test_case = self.create_test_case()

        self.manager.add_test_case_to_suite(
            suite["suite_id"],
            test_case["test_case_id"],
        )

        result = self.manager.deactivate_test_suite(suite["suite_id"])

        self.assertEqual(result["status"], "inactive")
        self.assertEqual(len(result["test_cases"]), 1)
        self.assertEqual(
            result["test_cases"][0]["test_case_id"],
            test_case["test_case_id"],
        )

    def test_remove_test_case_compacts_positions(self):
        suite = self.manager.create_test_suite(title="GPIO tests")
        test_cases = [
            self.create_test_case("Test A"),
            self.create_test_case("Test B"),
            self.create_test_case("Test C"),
        ]

        for test_case in test_cases:
            self.manager.add_test_case_to_suite(
                suite["suite_id"],
                test_case["test_case_id"],
            )

        result = self.manager.remove_test_case_from_suite(
            suite["suite_id"],
            test_cases[1]["test_case_id"],
        )

        self.assertEqual(
            [
                item["test_case_id"]
                for item in result["test_cases"]
            ],
            [
                test_cases[0]["test_case_id"],
                test_cases[2]["test_case_id"],
            ],
        )
        self.assertEqual(
            [item["position"] for item in result["test_cases"]],
            [1, 2],
        )

if __name__ == "__main__":
    unittest.main()
