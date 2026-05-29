import sqlite3
from pathlib import Path
from typing import Iterable


SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id INTEGER NOT NULL,
    title TEXT NOT NULL,
    premise TEXT NOT NULL DEFAULT '',
    intent TEXT NOT NULL DEFAULT '',
    references_text TEXT NOT NULL DEFAULT '',
    current_stage TEXT NOT NULL DEFAULT 'overview',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS project_sections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    section_type TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(project_id) REFERENCES projects(id)
);

CREATE TABLE IF NOT EXISTS consistency_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    note_type TEXT NOT NULL,
    body TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(project_id) REFERENCES projects(id)
);
"""


class Database:
    def __init__(self, path: str) -> None:
        self.path = path
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._init()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init(self) -> None:
        with self._connect() as conn:
            conn.executescript(SCHEMA)

    def create_project(self, owner_id: int, title: str, premise: str) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO projects (owner_id, title, premise) VALUES (?, ?, ?)",
                (owner_id, title, premise),
            )
            return int(cur.lastrowid)

    def list_projects(self, owner_id: int) -> list[sqlite3.Row]:
        with self._connect() as conn:
            return list(
                conn.execute(
                    "SELECT * FROM projects WHERE owner_id = ? ORDER BY updated_at DESC",
                    (owner_id,),
                )
            )

    def get_project(self, project_id: int, owner_id: int) -> sqlite3.Row | None:
        with self._connect() as conn:
            return conn.execute(
                "SELECT * FROM projects WHERE id = ? AND owner_id = ?",
                (project_id, owner_id),
            ).fetchone()

    def update_project_field(self, project_id: int, owner_id: int, field: str, value: str) -> None:
        allowed = {"premise", "intent", "references_text", "current_stage"}
        if field not in allowed:
            raise ValueError(f"Unsupported field: {field}")
        with self._connect() as conn:
            conn.execute(
                f"UPDATE projects SET {field} = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ? AND owner_id = ?",
                (value, project_id, owner_id),
            )

    def add_section(self, project_id: int, section_type: str, title: str, body: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO project_sections (project_id, section_type, title, body) VALUES (?, ?, ?, ?)",
                (project_id, section_type, title, body),
            )
            conn.execute(
                "UPDATE projects SET updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (project_id,),
            )

    def update_section_body(self, section_id: int, body: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE project_sections SET body = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (body, section_id),
            )
            row = conn.execute(
                "SELECT project_id FROM project_sections WHERE id = ?",
                (section_id,),
            ).fetchone()
            if row:
                conn.execute(
                    "UPDATE projects SET updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                    (row["project_id"],),
                )

    def sections(self, project_id: int, types: Iterable[str] | None = None) -> list[sqlite3.Row]:
        with self._connect() as conn:
            if not types:
                return list(conn.execute("SELECT * FROM project_sections WHERE project_id = ? ORDER BY id", (project_id,)))
            values = list(types)
            placeholders = ",".join("?" for _ in values)
            return list(
                conn.execute(
                    f"SELECT * FROM project_sections WHERE project_id = ? AND section_type IN ({placeholders}) ORDER BY id",
                    (project_id, *values),
                )
            )

    def add_consistency_note(self, project_id: int, note_type: str, body: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO consistency_notes (project_id, note_type, body) VALUES (?, ?, ?)",
                (project_id, note_type, body),
            )

    def notes(self, project_id: int) -> list[sqlite3.Row]:
        with self._connect() as conn:
            return list(conn.execute("SELECT * FROM consistency_notes WHERE project_id = ? ORDER BY id", (project_id,)))
