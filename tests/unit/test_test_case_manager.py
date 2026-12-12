"""Tests for the SQLite-based test case manager."""

import sqlite3
import tempfile
import unittest
from pathlib import Path

from core.test_management.test_case_manager import (
    TestCaseError,
    TestCaseManager,
)


class TestTestCaseManager(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "test_management.db"
        self.manager = TestCaseManager(self.database_path)
        self.manager.initialize_database()

    def tearDown(self):
        self.temp_dir.cleanup()

    def create_test_case(self, **overrides):
        data = {
            "title": "GPIO output test",
            "description": "Check the GPIO output.",
            "objective": "Verify correct output behavior.",
            "preconditions": "Device is connected.",
            "expected_result": "GPIO output matches the expected level.",
            "execution_type": "hardware",
        }
        data.update(overrides)
        return self.manager.create_test_case(**data)

    def test_database_initialization_is_idempotent(self):
        self.manager.initialize_database()
        self.assertTrue(self.database_path.is_file())

    def test_create_test_case_assigns_id_and_initial_version(self):
        result = self.create_test_case()

        self.assertEqual(result["test_case_id"], "TC-000001")
        self.assertEqual(result["current_version"], 1)
        self.assertEqual(result["status"], "active")
        self.assertEqual(result["definition"]["version"], 1)

    def test_empty_preconditions_are_allowed(self):
        result = self.create_test_case(preconditions="")

        self.assertEqual(
            result["definition"]["preconditions"],
            "",
        )

    def test_nonexistent_version_returns_none(self):
        created = self.create_test_case()

        self.assertIsNone(
            self.manager.get_test_case(
                created["test_case_id"],
                version=0,
            )
        )

    def test_test_case_ids_are_sequential(self):
        first = self.create_test_case()
        second = self.create_test_case(title="Second test")

        self.assertEqual(first["test_case_id"], "TC-000001")
        self.assertEqual(second["test_case_id"], "TC-000002")

    def test_create_test_case_with_steps_and_requirements(self):
        result = self.create_test_case(
            steps=[
                {
                    "description": "Set GPIO 5 HIGH.",
                    "expected_result": "GPIO 5 reads HIGH.",
                    "parameters": {"gpio": 5},
                },
                {
                    "description": "Read GPIO 5.",
                },
            ],
            requirement_ids=["REQ-000001", "REQ-000002"],
        )

        self.assertEqual(len(result["steps"]), 2)
        self.assertEqual(result["steps"][0]["step_order"], 1)
        self.assertEqual(result["steps"][0]["parameters"], {"gpio": 5})
        self.assertEqual(result["steps"][1]["expected_result"], "")
        self.assertEqual(
            result["requirement_ids"],
            ["REQ-000001", "REQ-000002"],
        )

    def test_simple_test_case_can_have_no_steps(self):
        result = self.create_test_case()
        self.assertEqual(result["steps"], [])

    def test_update_creates_new_version(self):
        created = self.create_test_case()

        updated = self.manager.update_test_case(
            created["test_case_id"],
            {"title": "Updated GPIO output test"},
        )

        self.assertEqual(updated["current_version"], 2)
        self.assertEqual(
            updated["definition"]["title"],
            "Updated GPIO output test",
        )

        old_version = self.manager.get_test_case(
            created["test_case_id"], version=1
        )
        self.assertEqual(
            old_version["definition"]["title"],
            "GPIO output test",
        )

    def test_update_preserves_steps_and_requirement_links(self):
        created = self.create_test_case(
            steps=[{"description": "Read GPIO 5."}],
            requirement_ids=["REQ-000001"],
        )

        updated = self.manager.update_test_case(
            created["test_case_id"],
            {"description": "Updated description."},
        )

        self.assertEqual(len(updated["steps"]), 1)
        self.assertEqual(
            updated["requirement_ids"],
            ["REQ-000001"],
        )

    def test_step_change_creates_new_version(self):
        created = self.create_test_case(
            steps=[{"description": "First step."}]
        )

        updated = self.manager.update_test_case(
            created["test_case_id"],
            {},
            steps=[
                {"description": "First step."},
                {"description": "Second step."},
            ],
        )

        self.assertEqual(updated["current_version"], 2)
        self.assertEqual(len(updated["steps"]), 2)

        old_version = self.manager.get_test_case(
            created["test_case_id"], version=1
        )
        self.assertEqual(len(old_version["steps"]), 1)

    def test_requirement_link_change_does_not_create_new_version(self):
        created = self.create_test_case(
            requirement_ids=["REQ-000001"]
        )

        updated = self.manager.update_test_case(
            created["test_case_id"],
            {},
            requirement_ids=["REQ-000002"],
        )

        self.assertEqual(updated["current_version"], 1)
        self.assertEqual(updated["requirement_ids"], ["REQ-000002"])

        history = self.manager.get_version_history(
            created["test_case_id"]
        )
        self.assertEqual(len(history), 1)

    def test_version_history(self):
        created = self.create_test_case()
        self.manager.update_test_case(
            created["test_case_id"],
            {"title": "Version two"},
        )

        history = self.manager.get_version_history(
            created["test_case_id"]
        )

        self.assertEqual([item["version"] for item in history], [1, 2])

    def test_version_history_includes_versioned_steps(self):
        created = self.create_test_case(
            steps=[
                {
                    "description": "Set GPIO 5 HIGH.",
                    "expected_result": "GPIO 5 reads HIGH.",
                    "parameters": {"gpio": 5},
                }
            ]
        )

        self.manager.update_test_case(
            created["test_case_id"],
            {},
            steps=[
                {
                    "description": "Set GPIO 6 HIGH.",
                    "expected_result": "GPIO 6 reads HIGH.",
                    "parameters": {"gpio": 6},
                }
            ],
        )

        history = self.manager.get_version_history(
            created["test_case_id"]
        )

        self.assertEqual(len(history), 2)
        self.assertEqual(
            history[0]["steps"][0]["description"],
            "Set GPIO 5 HIGH.",
        )
        self.assertEqual(
            history[1]["steps"][0]["description"],
            "Set GPIO 6 HIGH.",
        )
        self.assertEqual(
            history[0]["steps"][0]["parameters"],
            {"gpio": 5},
        )

    def test_deactivate_and_reactivate_do_not_create_versions(self):
        created = self.create_test_case()
        test_case_id = created["test_case_id"]

        inactive = self.manager.deactivate_test_case(test_case_id)
        self.assertEqual(inactive["status"], "inactive")
        self.assertEqual(inactive["current_version"], 1)

        self.assertEqual(
            self.manager.list_test_cases(include_inactive=False),
            [],
        )

        active = self.manager.reactivate_test_case(test_case_id)
        self.assertEqual(active["status"], "active")
        self.assertEqual(active["current_version"], 1)

    def test_inactive_test_case_cannot_be_edited(self):
        created = self.create_test_case()
        test_case_id = created["test_case_id"]
        self.manager.deactivate_test_case(test_case_id)

        with self.assertRaises(TestCaseError):
            self.manager.update_test_case(
                test_case_id,
                {"title": "Not allowed"},
            )

    def test_invalid_execution_type_is_rejected(self):
        with self.assertRaises(TestCaseError):
            self.create_test_case(execution_type="unknown")

    def test_invalid_step_is_rejected(self):
        with self.assertRaises(TestCaseError):
            self.create_test_case(steps=[{"expected_result": "Missing action"}])

    def test_empty_update_is_rejected(self):
        created = self.create_test_case()

        with self.assertRaises(TestCaseError):
            self.manager.update_test_case(
                created["test_case_id"], {}
            )

    def test_unknown_test_case_returns_none(self):
        self.assertIsNone(self.manager.get_test_case("TC-999999"))

    def test_database_rejects_invalid_current_version(self):
        created = self.create_test_case()

        with sqlite3.connect(self.database_path) as connection:
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute("""
                    UPDATE test_cases
                    SET current_version = 0
                    WHERE test_case_id = ?
                """, (created["test_case_id"],))

            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute("""
                    UPDATE test_cases
                    SET current_version = 99
                    WHERE test_case_id = ?
                """, (created["test_case_id"],))

    def test_database_rejects_non_positive_version(self):
        created = self.create_test_case()

        with sqlite3.connect(self.database_path) as connection:
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute("""
                    INSERT INTO test_case_versions (
                        test_case_id, version, title, description,
                        objective, preconditions, expected_result,
                        execution_type, created_at, created_by
                    ) VALUES (?, 0, 'Title', 'Description',
                              'Objective', '', 'Expected',
                              'hardware', '2026-01-01', 'manual')
                """, (created["test_case_id"],))

    def test_database_rejects_non_positive_step_order(self):
        created = self.create_test_case()

        version_id = created["definition"]["version_id"]

        with sqlite3.connect(self.database_path) as connection:
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute("""
                    INSERT INTO test_case_steps (
                        test_case_version_id, step_order, description
                    ) VALUES (?, 0, 'Invalid step')
                """, (version_id,))

    def test_create_rejects_invalid_steps_type(self):
        with self.assertRaises(TestCaseError):
            self.create_test_case(steps="")

    def test_create_rejects_invalid_requirement_ids_type(self):
        with self.assertRaises(TestCaseError):
            self.create_test_case(requirement_ids="")

    def test_schema_version_is_initialized(self):
        with sqlite3.connect(self.database_path) as connection:
            row = connection.execute(
                "SELECT value FROM metadata WHERE key = ?",
                ("schema_version",),
            ).fetchone()

        self.assertEqual(row[0], "2")

    def test_schema_v1_migration_preserves_existing_test_cases(self):
        created = self.create_test_case()

        with sqlite3.connect(self.database_path) as connection:
            connection.execute("DROP TABLE test_suite_test_cases")
            connection.execute("DROP TABLE test_suites")
            connection.execute(
                "UPDATE metadata SET value = ? WHERE key = ?",
                ("1", "schema_version"),
            )

        self.manager.initialize_database()

        with sqlite3.connect(self.database_path) as connection:
            version = connection.execute(
                "SELECT value FROM metadata WHERE key = ?",
                ("schema_version",),
            ).fetchone()[0]

            suite_tables = {
                row[0]
                for row in connection.execute("""
                    SELECT name FROM sqlite_master
                    WHERE type = 'table'
                """)
            }

        self.assertEqual(version, "2")
        self.assertIn("test_suites", suite_tables)
        self.assertIn("test_suite_test_cases", suite_tables)

        migrated = self.manager.get_test_case(created["test_case_id"])
        self.assertEqual(
            migrated["test_case_id"],
            created["test_case_id"],
        )
        self.assertEqual(
            migrated["definition"]["title"],
            created["definition"]["title"],
        )

    def test_newer_schema_version_is_rejected(self):
        with sqlite3.connect(self.database_path) as connection:
            connection.execute(
                "UPDATE metadata SET value = ? WHERE key = ?",
                ("99", "schema_version"),
            )

        with self.assertRaises(TestCaseError):
            self.manager.initialize_database()


if __name__ == "__main__":
    unittest.main()
