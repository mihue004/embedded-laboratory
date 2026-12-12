
"""SQLite-based test suite management for Embedded Lab."""

from core.test_management.test_case_manager import (
    TestCaseError,
    TestCaseManager,
)


class TestSuiteManager(TestCaseManager):

    __test__ = False

    SOURCES = {"manual", "ai"}

    def create_test_suite(
        self,
        title,
        description="",
        created_by="manual",
    ):
        """Create a test suite."""
        if not isinstance(title, str) or not title.strip():
            raise TestCaseError("Title is required.")

        if not isinstance(description, str):
            raise TestCaseError("Description must be text.")

        if created_by not in self.SOURCES:
            raise TestCaseError("Invalid creation source.")

        now = self._now()

        with self._connect() as connection:
            cursor = connection.execute("""
                INSERT INTO test_suites (
                    title, description, status,
                    created_at, updated_at, created_by
                ) VALUES (?, ?, 'active', ?, ?, ?)
            """, (
                title.strip(),
                description.strip(),
                now,
                now,
                created_by,
            ))

            sequence = cursor.lastrowid
            suite_id = f"TS-{sequence:06d}"

            connection.execute(
                "UPDATE test_suites SET suite_id = ? WHERE sequence = ?",
                (suite_id, sequence),
            )

            return self._get_test_suite(connection, suite_id)

    def _get_test_suite(self, connection, suite_id):
        """Retrieve a suite and its assigned test cases."""
        suite = connection.execute(
            "SELECT * FROM test_suites WHERE suite_id = ?",
            (suite_id,),
        ).fetchone()

        if not suite:
            return None

        result = self._snapshot(suite)

        result["test_cases"] = [
            dict(row)
            for row in connection.execute("""
                SELECT
                    tc.test_case_id,
                    tc.status,
                    tc.current_version,
                    tcv.title,
                    stc.position
                FROM test_suite_test_cases stc
                JOIN test_cases tc
                    ON tc.test_case_id = stc.test_case_id
                JOIN test_case_versions tcv
                    ON tcv.test_case_id = tc.test_case_id
                    AND tcv.version = tc.current_version
                WHERE stc.suite_id = ?
                ORDER BY stc.position
            """, (suite_id,)).fetchall()
        ]

        return result

    def update_test_suite(self, suite_id, changes):
        """Update the title or description of a test suite."""
        if not isinstance(changes, dict):
            raise TestCaseError("Changes must be an object.")

        if not changes:
            raise TestCaseError("No changes supplied.")

        if set(changes) - {"title", "description"}:
            raise TestCaseError("Unsupported or immutable field.")

        if "title" in changes:
            title = changes["title"]
            if not isinstance(title, str) or not title.strip():
                raise TestCaseError("Title is required.")
            changes = dict(changes)
            changes["title"] = title.strip()

        if "description" in changes:
            description = changes["description"]
            if not isinstance(description, str):
                raise TestCaseError("Description must be text.")
            changes = dict(changes)
            changes["description"] = description.strip()

        now = self._now()

        with self._connect() as connection:
            current = self._get_test_suite(connection, suite_id)

            if not current:
                raise TestCaseError("Test Suite not found.")

            assignments = ", ".join(
                f"{field} = ?" for field in changes
            )
            values = list(changes.values())
            values.extend([now, suite_id])

            connection.execute(
                f"""
                    UPDATE test_suites
                    SET {assignments}, updated_at = ?
                    WHERE suite_id = ?
                """,
                values,
            )

            return self._get_test_suite(connection, suite_id)

    def add_test_case_to_suite(self, suite_id, test_case_id):
        """Add a test case to a suite."""
        with self._connect() as connection:
            if not connection.execute(
                "SELECT 1 FROM test_suites WHERE suite_id = ?",
                (suite_id,),
            ).fetchone():
                raise TestCaseError("Test Suite not found.")

            if not self._get_test_case(connection, test_case_id):
                raise TestCaseError("Test Case not found.")

            existing = connection.execute("""
                SELECT 1 FROM test_suite_test_cases
                WHERE suite_id = ? AND test_case_id = ?
            """, (suite_id, test_case_id)).fetchone()

            if existing:
                raise TestCaseError(
                    "Test Case is already assigned to this suite."
                )

            position = connection.execute("""
                SELECT COALESCE(MAX(position), 0) + 1
                FROM test_suite_test_cases
                WHERE suite_id = ?
            """, (suite_id,)).fetchone()[0]

            connection.execute("""
                INSERT INTO test_suite_test_cases (
                    suite_id, test_case_id, position, created_at
                ) VALUES (?, ?, ?, ?)
            """, (
                suite_id,
                test_case_id,
                position,
                self._now(),
            ))

            return self._get_test_suite(connection, suite_id)

    def remove_test_case_from_suite(self, suite_id, test_case_id):
        """Remove a test case assignment from a suite."""
        with self._connect() as connection:
            if not connection.execute(
                "SELECT 1 FROM test_suites WHERE suite_id = ?",
                (suite_id,),
            ).fetchone():
                raise TestCaseError("Test Suite not found.")

            cursor = connection.execute("""
                DELETE FROM test_suite_test_cases
                WHERE suite_id = ? AND test_case_id = ?
            """, (suite_id, test_case_id))

            if cursor.rowcount == 0:
                raise TestCaseError(
                    "Test Case assignment not found."
                )

            remaining_ids = [
                row["test_case_id"]
                for row in connection.execute("""
                    SELECT test_case_id
                    FROM test_suite_test_cases
                    WHERE suite_id = ?
                    ORDER BY position
                """, (suite_id,)).fetchall()
            ]

            offset = len(remaining_ids) + connection.execute("""
                SELECT COALESCE(MAX(position), 0)
                FROM test_suite_test_cases
                WHERE suite_id = ?
            """, (suite_id,)).fetchone()[0]

            connection.execute("""
                UPDATE test_suite_test_cases
                SET position = position + ?
                WHERE suite_id = ?
            """, (offset, suite_id))

            for position, remaining_id in enumerate(
                remaining_ids, start=1
            ):
                connection.execute("""
                    UPDATE test_suite_test_cases
                    SET position = ?
                    WHERE suite_id = ? AND test_case_id = ?
                """, (position, suite_id, remaining_id))

            return self._get_test_suite(connection, suite_id)

    def reorder_test_cases(self, suite_id, test_case_ids):
        """Set the complete order of test cases in a suite."""
        if not isinstance(test_case_ids, list):
            raise TestCaseError("Test Case IDs must be a list.")

        if any(
            not isinstance(test_case_id, str)
            or not test_case_id.strip()
            for test_case_id in test_case_ids
        ):
            raise TestCaseError("Invalid Test Case ID.")

        test_case_ids = [
            test_case_id.strip()
            for test_case_id in test_case_ids
        ]

        if len(test_case_ids) != len(set(test_case_ids)):
            raise TestCaseError("Duplicate Test Case IDs.")

        with self._connect() as connection:
            if not connection.execute(
                "SELECT 1 FROM test_suites WHERE suite_id = ?",
                (suite_id,),
            ).fetchone():
                raise TestCaseError("Test Suite not found.")

            current_ids = [
                row["test_case_id"]
                for row in connection.execute("""
                    SELECT test_case_id
                    FROM test_suite_test_cases
                    WHERE suite_id = ?
                    ORDER BY position
                """, (suite_id,)).fetchall()
            ]

            if set(test_case_ids) != set(current_ids):
                raise TestCaseError(
                    "The list must contain all assigned Test Cases."
                )

            if not test_case_ids:
                return self._get_test_suite(connection, suite_id)

            offset = len(current_ids) + max(
                row["position"]
                for row in connection.execute("""
                    SELECT position
                    FROM test_suite_test_cases
                    WHERE suite_id = ?
                """, (suite_id,)).fetchall()
            )

            connection.execute("""
                UPDATE test_suite_test_cases
                SET position = position + ?
                WHERE suite_id = ?
            """, (offset, suite_id))

            for position, test_case_id in enumerate(
                test_case_ids, start=1
            ):
                connection.execute("""
                    UPDATE test_suite_test_cases
                    SET position = ?
                    WHERE suite_id = ? AND test_case_id = ?
                """, (position, suite_id, test_case_id))

            return self._get_test_suite(connection, suite_id)

    def _change_suite_status(self, suite_id, old_status, new_status):
        now = self._now()

        with self._connect() as connection:
            cursor = connection.execute("""
                UPDATE test_suites
                SET status = ?, updated_at = ?
                WHERE suite_id = ? AND status = ?
            """, (new_status, now, suite_id, old_status))

            if cursor.rowcount == 0:
                raise TestCaseError(
                    "Test Suite not found or already has the requested status."
                )

            return self._get_test_suite(connection, suite_id)

    def deactivate_test_suite(self, suite_id):
        return self._change_suite_status(
            suite_id, "active", "inactive"
        )

    def reactivate_test_suite(self, suite_id):
        return self._change_suite_status(
            suite_id, "inactive", "active"
        )

    def get_test_suite(self, suite_id):
        with self._connect() as connection:
            return self._get_test_suite(connection, suite_id)

    def list_test_suites(self, include_inactive=True):
        query = "SELECT suite_id FROM test_suites"

        if not include_inactive:
            query += " WHERE status = 'active'"

        query += " ORDER BY sequence"

        with self._connect() as connection:
            rows = connection.execute(query).fetchall()

            return [
                self._get_test_suite(connection, row["suite_id"])
                for row in rows
            ]
