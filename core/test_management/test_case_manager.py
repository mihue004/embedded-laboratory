"""SQLite-based test case management for Embedded Lab."""

import json
import sqlite3
from contextlib import contextmanager
import re
from datetime import datetime, timezone
from pathlib import Path


class TestCaseError(Exception):
    """Raised when a test case operation is invalid."""

    __test__ = False


class TestCaseManager:

    __test__ = False

    SCHEMA_VERSION = 2

    EXECUTION_TYPES = {"software", "hardware", "manual"}
    STATUSES = {"active", "inactive"}
    SOURCES = {"manual", "ai"}

    DEFINITION_FIELDS = {
        "title",
        "description",
        "objective",
        "preconditions",
        "expected_result",
        "execution_type",
    }

    def __init__(self, database_path):
        self.database_path = Path(database_path).expanduser().resolve()

    @contextmanager
    def _connect(self):
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.database_path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")

        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    @staticmethod
    def _now():
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    def initialize_database(self):
        """Create the database without overwriting existing data."""
        with self._connect() as connection:
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS metadata (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS test_cases (
                    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                    test_case_id TEXT UNIQUE,
                    current_version INTEGER NOT NULL DEFAULT 1,
                    status TEXT NOT NULL DEFAULT 'active'
                        CHECK(status IN ('active', 'inactive')),
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS test_case_versions (
                    version_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    test_case_id TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL,
                    objective TEXT NOT NULL,
                    preconditions TEXT NOT NULL,
                    expected_result TEXT NOT NULL,
                    execution_type TEXT NOT NULL
                        CHECK(execution_type IN ('software', 'hardware', 'manual')),
                    created_at TEXT NOT NULL,
                    created_by TEXT NOT NULL
                        CHECK(created_by IN ('manual', 'ai')),
                    UNIQUE(test_case_id, version),
                    FOREIGN KEY(test_case_id)
                        REFERENCES test_cases(test_case_id)
                );

                CREATE TABLE IF NOT EXISTS test_case_requirements (
                    test_case_id TEXT NOT NULL,
                    requirement_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (test_case_id, requirement_id),
                    FOREIGN KEY(test_case_id)
                        REFERENCES test_cases(test_case_id)
                );

                CREATE TABLE IF NOT EXISTS test_case_steps (
                    step_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    test_case_version_id INTEGER NOT NULL,
                    step_order INTEGER NOT NULL,
                    description TEXT NOT NULL,
                    expected_result TEXT NOT NULL DEFAULT '',
                    parameters TEXT NOT NULL DEFAULT '{}',
                    UNIQUE(test_case_version_id, step_order),
                    FOREIGN KEY(test_case_version_id)
                        REFERENCES test_case_versions(version_id)
                );

                CREATE TABLE IF NOT EXISTS test_case_version_requirements (
                    test_case_version_id INTEGER NOT NULL,
                    requirement_id TEXT NOT NULL,
                    PRIMARY KEY(test_case_version_id, requirement_id),
                    FOREIGN KEY(test_case_version_id)
                        REFERENCES test_case_versions(version_id)
                );

                CREATE TRIGGER IF NOT EXISTS validate_current_version_update
                BEFORE UPDATE OF current_version ON test_cases
                WHEN NEW.current_version < 1
                    OR NOT EXISTS (
                        SELECT 1
                        FROM test_case_versions
                        WHERE test_case_id = NEW.test_case_id
                          AND version = NEW.current_version
                    )
                BEGIN
                    SELECT RAISE(ABORT, 'Invalid current Test Case version');
                END;

                CREATE TRIGGER IF NOT EXISTS validate_version_number
                BEFORE INSERT ON test_case_versions
                WHEN NEW.version < 1
                BEGIN
                    SELECT RAISE(ABORT, 'Version must be positive');
                END;

                CREATE TRIGGER IF NOT EXISTS validate_step_order
                BEFORE INSERT ON test_case_steps
                WHEN NEW.step_order < 1
                BEGIN
                    SELECT RAISE(ABORT, 'Step order must be positive');
                END;

                CREATE TRIGGER IF NOT EXISTS prevent_test_case_id_change
                BEFORE UPDATE OF test_case_id ON test_cases
                WHEN OLD.test_case_id IS NOT NULL
                    AND OLD.test_case_id IS NOT NEW.test_case_id
                BEGIN
                    SELECT RAISE(ABORT, 'Test Case IDs are immutable');
                END;

                CREATE TRIGGER IF NOT EXISTS prevent_version_update
                BEFORE UPDATE ON test_case_versions
                BEGIN
                    SELECT RAISE(ABORT, 'Test Case versions are immutable');
                END;

                CREATE TRIGGER IF NOT EXISTS prevent_version_delete
                BEFORE DELETE ON test_case_versions
                BEGIN
                    SELECT RAISE(ABORT, 'Test Case versions cannot be deleted');
                END;

                CREATE TRIGGER IF NOT EXISTS prevent_step_update
                BEFORE UPDATE ON test_case_steps
                BEGIN
                    SELECT RAISE(ABORT, 'Test Case steps are immutable');
                END;

                CREATE TRIGGER IF NOT EXISTS prevent_step_delete
                BEFORE DELETE ON test_case_steps
                BEGIN
                    SELECT RAISE(ABORT, 'Test Case steps cannot be deleted');
                END;

                CREATE TRIGGER IF NOT EXISTS prevent_requirement_link_update
                BEFORE UPDATE ON test_case_version_requirements
                BEGIN
                    SELECT RAISE(ABORT, 'Requirement links are immutable');
                END;

                CREATE TRIGGER IF NOT EXISTS prevent_requirement_link_delete
                BEFORE DELETE ON test_case_version_requirements
                BEGIN
                    SELECT RAISE(ABORT, 'Requirement links cannot be deleted');
                END;
            """)

            row = connection.execute(
                "SELECT value FROM metadata WHERE key = ?",
                ("schema_version",),
            ).fetchone()

            if row is None:
                connection.execute(
                    "INSERT INTO metadata(key, value) VALUES (?, ?)",
                    ("schema_version", str(self.SCHEMA_VERSION)),
                )
                stored_version = self.SCHEMA_VERSION
            else:
                try:
                    stored_version = int(row["value"])
                except (TypeError, ValueError):
                    raise TestCaseError(
                        "Invalid database schema version."
                    )

                if stored_version > self.SCHEMA_VERSION:
                    raise TestCaseError(
                        "Database schema is newer than supported."
                    )

                if stored_version not in {1, self.SCHEMA_VERSION}:
                    raise TestCaseError(
                        "Database schema migration is not supported."
                    )

            connection.execute("""
                CREATE TABLE IF NOT EXISTS test_suites (
                    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                    suite_id TEXT UNIQUE,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'active'
                        CHECK(status IN ('active', 'inactive')),
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    created_by TEXT NOT NULL
                        CHECK(created_by IN ('manual', 'ai'))
                )
            """)

            connection.execute("""
                CREATE TABLE IF NOT EXISTS test_suite_test_cases (
                    suite_id TEXT NOT NULL,
                    test_case_id TEXT NOT NULL,
                    position INTEGER NOT NULL CHECK(position >= 1),
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (suite_id, test_case_id),
                    UNIQUE (suite_id, position),
                    FOREIGN KEY (suite_id)
                        REFERENCES test_suites(suite_id),
                    FOREIGN KEY (test_case_id)
                        REFERENCES test_cases(test_case_id)
                )
            """)

            if stored_version < self.SCHEMA_VERSION:
                connection.execute(
                    "UPDATE metadata SET value = ? WHERE key = ?",
                    (str(self.SCHEMA_VERSION), "schema_version"),
                )

    @staticmethod
    def _validate_definition(data, partial=False):
        required = {
            "title": "Title",
            "description": "Description",
            "objective": "Objective",
            "expected_result": "Expected result",
            "execution_type": "Execution type",
        }

        for field, label in required.items():
            if not partial or field in data:
                value = data.get(field)
                if not isinstance(value, str) or not value.strip():
                    raise TestCaseError(f"{label} is required.")

        if "preconditions" in data:
            if not isinstance(data["preconditions"], str):
                raise TestCaseError("Preconditions must be text.")

        if "execution_type" in data:
            if data["execution_type"] not in TestCaseManager.EXECUTION_TYPES:
                raise TestCaseError("Invalid execution type.")

    @staticmethod
    def _validate_steps(steps):
        if not isinstance(steps, list):
            raise TestCaseError("Steps must be a list.")

        validated = []
        for index, step in enumerate(steps, start=1):
            if not isinstance(step, dict):
                raise TestCaseError("Each step must be an object.")

            if set(step) - {
                "description", "expected_result", "parameters"
            }:
                raise TestCaseError("Unsupported step field.")

            description = step.get("description")
            expected = step.get("expected_result", "")
            parameters = step.get("parameters", {})

            if not isinstance(description, str) or not description.strip():
                raise TestCaseError(
                    f"Description is required for step {index}."
                )

            if not isinstance(expected, str):
                raise TestCaseError(
                    f"Invalid expected result in step {index}."
                )

            if not isinstance(parameters, dict):
                raise TestCaseError(
                    f"Parameters must be an object in step {index}."
                )

            validated.append({
                "description": description.strip(),
                "expected_result": expected.strip(),
                "parameters": parameters,
            })

        return validated

    @staticmethod
    def _validate_requirement_ids(requirement_ids):
        if not isinstance(requirement_ids, list):
            raise TestCaseError("Requirement IDs must be a list.")

        validated = []
        for requirement_id in requirement_ids:
            if (
                not isinstance(requirement_id, str)
                or not requirement_id.strip()
            ):
                raise TestCaseError("Invalid Requirement ID.")

            requirement_id = requirement_id.strip()
            if requirement_id not in validated:
                validated.append(requirement_id)

        return validated

    @staticmethod
    def _snapshot(row):
        return {key: row[key] for key in row.keys()}

    def _insert_version(
        self,
        connection,
        test_case_id,
        version,
        definition,
        steps,
        created_by,
        timestamp,
    ):
        if created_by not in self.SOURCES:
            raise TestCaseError("Invalid creation source.")

        cursor = connection.execute("""
            INSERT INTO test_case_versions (
                test_case_id, version, title, description, objective,
                preconditions, expected_result, execution_type,
                created_at, created_by
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            test_case_id,
            version,
            definition["title"].strip(),
            definition["description"].strip(),
            definition["objective"].strip(),
            definition["preconditions"].strip(),
            definition["expected_result"].strip(),
            definition["execution_type"],
            timestamp,
            created_by,
        ))

        version_id = cursor.lastrowid

        for order, step in enumerate(steps, start=1):
            connection.execute("""
                INSERT INTO test_case_steps (
                    test_case_version_id, step_order, description,
                    expected_result, parameters
                ) VALUES (?, ?, ?, ?, ?)
            """, (
                version_id,
                order,
                step["description"],
                step["expected_result"],
                json.dumps(step["parameters"], ensure_ascii=False),
            ))

        return version_id

    def create_test_case(
        self,
        title,
        description,
        objective,
        preconditions,
        expected_result,
        execution_type,
        steps=None,
        requirement_ids=None,
        created_by="manual",
    ):
        """Create a test case and its initial immutable version."""
        definition = {
            "title": title,
            "description": description,
            "objective": objective,
            "preconditions": preconditions,
            "expected_result": expected_result,
            "execution_type": execution_type,
        }
        self._validate_definition(definition)
        validated_steps = self._validate_steps(
            [] if steps is None else steps
        )
        validated_requirements = self._validate_requirement_ids(
            [] if requirement_ids is None else requirement_ids
        )

        if created_by not in self.SOURCES:
            raise TestCaseError("Invalid creation source.")

        now = self._now()

        with self._connect() as connection:
            cursor = connection.execute("""
                INSERT INTO test_cases (
                    current_version, status, created_at, updated_at
                ) VALUES (1, 'active', ?, ?)
            """, (now, now))

            sequence = cursor.lastrowid
            test_case_id = f"TC-{sequence:06d}"

            connection.execute(
                "UPDATE test_cases SET test_case_id = ? WHERE sequence = ?",
                (test_case_id, sequence),
            )

            self._insert_version(
                connection,
                test_case_id,
                1,
                definition,
                validated_steps,
                created_by,
                now,
            )

            for requirement_id in validated_requirements:
                connection.execute("""
                    INSERT INTO test_case_requirements (
                        test_case_id, requirement_id, created_at
                    ) VALUES (?, ?, ?)
                """, (test_case_id, requirement_id, now))

            return self._get_test_case(connection, test_case_id)

    def _get_test_case(self, connection, test_case_id, version=None):
        test_case = connection.execute(
            "SELECT * FROM test_cases WHERE test_case_id = ?",
            (test_case_id,),
        ).fetchone()

        if not test_case:
            return None

        selected_version = (
            test_case["current_version"]
            if version is None
            else version
        )

        definition = connection.execute("""
            SELECT * FROM test_case_versions
            WHERE test_case_id = ? AND version = ?
        """, (test_case_id, selected_version)).fetchone()

        if not definition:
            return None

        result = self._snapshot(test_case)
        result["definition"] = self._snapshot(definition)

        result["steps"] = [
            {
                "step_order": row["step_order"],
                "description": row["description"],
                "expected_result": row["expected_result"],
                "parameters": json.loads(row["parameters"]),
            }
            for row in connection.execute("""
                SELECT * FROM test_case_steps
                WHERE test_case_version_id = ?
                ORDER BY step_order
            """, (definition["version_id"],)).fetchall()
        ]

        result["requirement_ids"] = [
            row["requirement_id"]
            for row in connection.execute("""
                SELECT requirement_id
                FROM test_case_requirements
                WHERE test_case_id = ?
                ORDER BY requirement_id
            """, (test_case_id,)).fetchall()
        ]

        return result

    def get_test_case(self, test_case_id, version=None):
        with self._connect() as connection:
            return self._get_test_case(
                connection, test_case_id, version
            )

    def list_test_cases(self, include_inactive=True):
        query = "SELECT test_case_id FROM test_cases"
        if not include_inactive:
            query += " WHERE status = 'active'"
        query += " ORDER BY sequence"

        with self._connect() as connection:
            ids = connection.execute(query).fetchall()
            return [
                self._get_test_case(connection, row["test_case_id"])
                for row in ids
            ]

    def update_test_case(
        self,
        test_case_id,
        changes,
        steps=None,
        requirement_ids=None,
        created_by="manual",
    ):
        """Create a new immutable version from the current definition."""
        if not isinstance(changes, dict):
            raise TestCaseError("Changes must be an object.")

        if set(changes) - self.DEFINITION_FIELDS:
            raise TestCaseError("Unsupported or immutable field.")

        if not changes and steps is None and requirement_ids is None:
            raise TestCaseError("No changes supplied.")

        self._validate_definition(changes, partial=True)

        if created_by not in self.SOURCES:
            raise TestCaseError("Invalid creation source.")

        now = self._now()

        with self._connect() as connection:
            current = self._get_test_case(connection, test_case_id)

            if not current:
                raise TestCaseError("Test Case not found.")

            if current["status"] != "active":
                raise TestCaseError("Inactive Test Cases cannot be edited.")

            definition = dict(current["definition"])
            definition = {
                field: definition[field]
                for field in self.DEFINITION_FIELDS
            }
            definition.update(changes)

            validated_steps = (
                self._validate_steps(steps)
                if steps is not None
                else [
                    {
                        "description": step["description"],
                        "expected_result": step["expected_result"],
                        "parameters": step["parameters"],
                    }
                    for step in current["steps"]
                ]
            )

            validated_requirements = (
                self._validate_requirement_ids(requirement_ids)
                if requirement_ids is not None
                else current["requirement_ids"]
            )

            current_definition = {
                field: current["definition"][field]
                for field in self.DEFINITION_FIELDS
            }

            definition_changed = (
                definition != current_definition
                or validated_steps != [
                    {
                        "description": step["description"],
                        "expected_result": step["expected_result"],
                        "parameters": step["parameters"],
                    }
                    for step in current["steps"]
                ]
            )

            requirements_changed = (
                validated_requirements != current["requirement_ids"]
            )

            if definition_changed:
                new_version = current["current_version"] + 1

                self._insert_version(
                    connection,
                    test_case_id,
                    new_version,
                    definition,
                    validated_steps,
                    created_by,
                    now,
                )

                connection.execute("""
                    UPDATE test_cases
                    SET current_version = ?
                    WHERE test_case_id = ?
                """, (new_version, test_case_id))

            if requirements_changed:
                connection.executemany("""
                    DELETE FROM test_case_requirements
                    WHERE test_case_id = ? AND requirement_id = ?
                """, [
                    (test_case_id, requirement_id)
                    for requirement_id in current["requirement_ids"]
                    if requirement_id not in validated_requirements
                ])

                connection.executemany("""
                    INSERT INTO test_case_requirements (
                        test_case_id, requirement_id, created_at
                    ) VALUES (?, ?, ?)
                """, [
                    (test_case_id, requirement_id, now)
                    for requirement_id in validated_requirements
                    if requirement_id not in current["requirement_ids"]
                ])

            if definition_changed or requirements_changed:
                connection.execute("""
                    UPDATE test_cases
                    SET updated_at = ?
                    WHERE test_case_id = ?
                """, (now, test_case_id))

            return self._get_test_case(connection, test_case_id)

    def get_version_history(self, test_case_id):
        with self._connect() as connection:
            rows = connection.execute("""
                SELECT *
                FROM test_case_versions
                WHERE test_case_id = ?
                ORDER BY version
            """, (test_case_id,)).fetchall()

            history = []

            for row in rows:
                version = self._snapshot(row)

                steps = connection.execute("""
                    SELECT step_order, description,
                           expected_result, parameters
                    FROM test_case_steps
                    WHERE test_case_version_id = ?
                    ORDER BY step_order
                """, (row["version_id"],)).fetchall()

                version["steps"] = [
                    {
                        "step_order": step["step_order"],
                        "description": step["description"],
                        "expected_result": step["expected_result"],
                        "parameters": json.loads(step["parameters"]),
                    }
                    for step in steps
                ]

                history.append(version)

            return history

    def _change_status(self, test_case_id, old_status, new_status):
        now = self._now()

        with self._connect() as connection:
            cursor = connection.execute("""
                UPDATE test_cases
                SET status = ?, updated_at = ?
                WHERE test_case_id = ? AND status = ?
            """, (new_status, now, test_case_id, old_status))

            if cursor.rowcount == 0:
                raise TestCaseError(
                    "Test Case not found or already has the requested status."
                )

            return self._get_test_case(connection, test_case_id)

    def deactivate_test_case(self, test_case_id):
        return self._change_status(
            test_case_id, "active", "inactive"
        )

    def reactivate_test_case(self, test_case_id):
        return self._change_status(
            test_case_id, "inactive", "active"
        )
