"""SQLite-based requirement management for Embedded Lab."""

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


class RequirementsError(Exception):
    """Raised when a requirement operation is invalid."""


class RequirementsManager:
    PRIORITIES = {"critical", "high", "medium", "low"}
    STATUSES = {"active", "inactive"}

    def __init__(self, database_path):
        self.database_path = Path(database_path).expanduser().resolve()

    def _connect(self):
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.database_path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    @staticmethod
    def _now():
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    def initialize_database(self, initial_requirements=None):
        """Create the database without overwriting an existing one."""
        with self._connect() as connection:
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS metadata (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS requirements (
                    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                    requirement_id TEXT UNIQUE,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL,
                    rationale TEXT NOT NULL,
                    acceptance_criteria TEXT NOT NULL,
                    priority TEXT NOT NULL
                        CHECK(priority IN ('critical','high','medium','low')),
                    verification_method TEXT NOT NULL,
                    verification_reference TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'active'
                        CHECK(status IN ('active','inactive')),
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS requirement_history (
                    history_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    requirement_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    snapshot TEXT NOT NULL,
                    changed_at TEXT NOT NULL,
                    FOREIGN KEY(requirement_id)
                        REFERENCES requirements(requirement_id)
                );

                CREATE TRIGGER IF NOT EXISTS prevent_requirement_delete
                BEFORE DELETE ON requirements
                BEGIN
                    SELECT RAISE(ABORT, 'Requirements cannot be deleted');
                END;

                CREATE TRIGGER IF NOT EXISTS prevent_requirement_id_change
                BEFORE UPDATE OF requirement_id ON requirements
                WHEN OLD.requirement_id IS NOT NULL
                 AND OLD.requirement_id IS NOT NEW.requirement_id
                BEGIN
                    SELECT RAISE(ABORT, 'Requirement IDs are immutable');
                END;
            """)

            connection.execute(
                "INSERT OR IGNORE INTO metadata(key, value) VALUES (?, ?)",
                ("schema_version", "1"),
            )

        for requirement in initial_requirements or []:
            self.create_requirement(**requirement)

    @staticmethod
    def _validate(data, partial=False):
        required = {
            "title": "Title",
            "description": "Task description",
            "rationale": "Rationale / benefit",
            "acceptance_criteria": "Acceptance criteria",
            "priority": "Priority",
            "verification_method": "Verification method",
        }

        for field, label in required.items():
            value = data.get(field)
            if not partial or field in data:
                if not isinstance(value, str) or not value.strip():
                    raise RequirementsError(f"{label} is required.")

        if "priority" in data and data["priority"] not in RequirementsManager.PRIORITIES:
            raise RequirementsError("Invalid priority.")

        if "acceptance_criteria" in data:
            criteria = data["acceptance_criteria"]
            if isinstance(criteria, list):
                criteria = "\n".join(
                    item.strip() for item in criteria
                    if isinstance(item, str) and item.strip()
                )
                data["acceptance_criteria"] = criteria
            if not isinstance(criteria, str) or not criteria.strip():
                raise RequirementsError("Acceptance criteria are required.")

        if "verification_reference" in data:
            if not isinstance(data["verification_reference"], str):
                raise RequirementsError("Invalid verification reference.")

    @staticmethod
    def _snapshot(row):
        return {key: row[key] for key in row.keys()}

    def create_requirement(
        self,
        title,
        description,
        rationale,
        acceptance_criteria,
        priority,
        verification_method,
        verification_reference="",
    ):
        data = {
            "title": title,
            "description": description,
            "rationale": rationale,
            "acceptance_criteria": acceptance_criteria,
            "priority": priority,
            "verification_method": verification_method,
            "verification_reference": verification_reference,
        }
        self._validate(data)
        now = self._now()

        with self._connect() as connection:
            cursor = connection.execute("""
                INSERT INTO requirements (
                    title, description, rationale, acceptance_criteria,
                    priority, verification_method, verification_reference,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                title.strip(),
                description.strip(),
                rationale.strip(),
                acceptance_criteria.strip()
                    if isinstance(acceptance_criteria, str)
                    else "\n".join(acceptance_criteria),
                priority,
                verification_method.strip(),
                verification_reference.strip(),
                now,
                now,
            ))

            sequence = cursor.lastrowid
            requirement_id = f"REQ-{sequence:06d}"
            connection.execute(
                "UPDATE requirements SET requirement_id = ? WHERE sequence = ?",
                (requirement_id, sequence),
            )
            row = connection.execute(
                "SELECT * FROM requirements WHERE requirement_id = ?",
                (requirement_id,),
            ).fetchone()
            self._record_history(connection, row, "created", now)
            return self._snapshot(row)

    def _record_history(self, connection, row, action, timestamp):
        connection.execute("""
            INSERT INTO requirement_history (
                requirement_id, action, snapshot, changed_at
            ) VALUES (?, ?, ?, ?)
        """, (
            row["requirement_id"],
            action,
            json.dumps(self._snapshot(row), ensure_ascii=False),
            timestamp,
        ))

    def get_requirement(self, requirement_id):
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM requirements WHERE requirement_id = ?",
                (requirement_id,),
            ).fetchone()
            return self._snapshot(row) if row else None

    def list_requirements(self, include_inactive=True):
        query = "SELECT * FROM requirements"
        if not include_inactive:
            query += " WHERE status = 'active'"
        query += " ORDER BY sequence"

        with self._connect() as connection:
            return [
                self._snapshot(row)
                for row in connection.execute(query).fetchall()
            ]

    def update_requirement(self, requirement_id, changes):
        allowed = {
            "title", "description", "rationale", "acceptance_criteria",
            "priority", "verification_method", "verification_reference",
        }
        if not isinstance(changes, dict) or not changes:
            raise RequirementsError("No changes supplied.")
        if set(changes) - allowed:
            raise RequirementsError("Unsupported or immutable field.")

        self._validate(changes, partial=True)
        assignments = ", ".join(f"{key} = ?" for key in changes)
        values = [
            value.strip() if isinstance(value, str) else value
            for value in changes.values()
        ]
        now = self._now()

        with self._connect() as connection:
            cursor = connection.execute(
                f"UPDATE requirements SET {assignments}, updated_at = ? "
                "WHERE requirement_id = ? AND status = 'active'",
                (*values, now, requirement_id),
            )
            if cursor.rowcount == 0:
                raise RequirementsError(
                    "Requirement not found or already inactive."
                )

            row = connection.execute(
                "SELECT * FROM requirements WHERE requirement_id = ?",
                (requirement_id,),
            ).fetchone()
            self._record_history(connection, row, "updated", now)
            return self._snapshot(row)

    def deactivate_requirement(self, requirement_id):
        now = self._now()
        with self._connect() as connection:
            cursor = connection.execute("""
                UPDATE requirements
                SET status = 'inactive', updated_at = ?
                WHERE requirement_id = ? AND status = 'active'
            """, (now, requirement_id))

            if cursor.rowcount == 0:
                raise RequirementsError(
                    "Requirement not found or already inactive."
                )

            row = connection.execute(
                "SELECT * FROM requirements WHERE requirement_id = ?",
                (requirement_id,),
            ).fetchone()
            self._record_history(connection, row, "deactivated", now)
            return self._snapshot(row)

    def reactivate_requirement(self, requirement_id):
        now = self._now()

        with self._connect() as connection:
            cursor = connection.execute("""
                UPDATE requirements
                SET status = 'active', updated_at = ?
                WHERE requirement_id = ? AND status = 'inactive'
            """, (now, requirement_id))

            if cursor.rowcount == 0:
                raise RequirementsError(
                    "Requirement not found or already active."
                )

            row = connection.execute(
                "SELECT * FROM requirements WHERE requirement_id = ?",
                (requirement_id,),
            ).fetchone()

            self._record_history(connection, row, "reactivated", now)

            return self._snapshot(row)

    def get_history(self, requirement_id):
        with self._connect() as connection:
            rows = connection.execute("""
                SELECT action, snapshot, changed_at
                FROM requirement_history
                WHERE requirement_id = ?
                ORDER BY history_id
            """, (requirement_id,)).fetchall()

            return [
                {
                    "action": row["action"],
                    "snapshot": json.loads(row["snapshot"]),
                    "changed_at": row["changed_at"],
                }
                for row in rows
            ]
