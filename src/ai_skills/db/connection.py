"""SQLite database connection and query helpers."""

import json
import sqlite3
from pathlib import Path


_SCHEMA = Path(__file__).parent / "schema.sql"


class Database:
    def __init__(self, db_path: str = "kms.db"):
        self.db_path = db_path
        self._conn: sqlite3.Connection | None = None

    # ------------------------------------------------------------------
    # Connection lifecycle
    # ------------------------------------------------------------------

    def connect(self) -> "Database":
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._apply_schema()
        return self

    def close(self):
        if self._conn:
            self._conn.close()
            self._conn = None

    def __enter__(self):
        return self.connect()

    def __exit__(self, *_):
        self.close()

    @property
    def conn(self) -> sqlite3.Connection:
        if self._conn is None:
            raise RuntimeError("Database not connected. Call connect() first.")
        return self._conn

    def _apply_schema(self):
        self.conn.executescript(_SCHEMA.read_text())
        self._migrate()
        self.conn.commit()

    def _migrate(self):
        """Apply additive migrations for databases created before schema changes."""
        existing = {
            row[1]
            for row in self.conn.execute("PRAGMA table_info(documents)").fetchall()
        }
        if "storage_uri" not in existing:
            self.conn.execute("ALTER TABLE documents ADD COLUMN storage_uri TEXT")

    # ------------------------------------------------------------------
    # Generic helpers
    # ------------------------------------------------------------------

    def execute(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        return self.conn.execute(sql, params)

    def executemany(self, sql: str, params_seq) -> sqlite3.Cursor:
        return self.conn.executemany(sql, params_seq)

    def commit(self):
        self.conn.commit()

    def fetchone(self, sql: str, params: tuple = ()) -> sqlite3.Row | None:
        return self.conn.execute(sql, params).fetchone()

    def fetchall(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        return self.conn.execute(sql, params).fetchall()

    # ------------------------------------------------------------------
    # JSON helpers (SQLite stores JSON as TEXT)
    # ------------------------------------------------------------------

    @staticmethod
    def to_json(obj) -> str:
        return json.dumps(obj, default=str)

    @staticmethod
    def from_json(text: str | None):
        if text is None:
            return None
        return json.loads(text)

    # ------------------------------------------------------------------
    # FTS search on chunks
    # ------------------------------------------------------------------

    def search_chunks(self, query: str, limit: int = 10) -> list[sqlite3.Row]:
        """Full-text search over document chunks, returns rows with chunk + doc info."""
        return self.fetchall(
            """
            SELECT c.id, c.document_id, c.text, c.page_number, c.section,
                   d.title AS doc_title, d.filename
            FROM chunks c
            JOIN chunks_fts f ON c.rowid = f.rowid
            JOIN documents d ON c.document_id = d.id
            WHERE chunks_fts MATCH ?
            ORDER BY rank
            LIMIT ?
            """,
            (query, limit),
        )
