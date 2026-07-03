"""
src.mcp.sqlite_server — SQLite MCP Server (Sandboxed Local Implementation)
===========================================================================
Implements database persistence operations for the Kaggle MVP using the
standard library sqlite3 module. Per ADR-006, we use a local in-process
implementation rather than a full stdio JSON-RPC daemon.

Schema (Ref: Engineering Plan S2.3 | ADR-004):
  analysis_runs       — run metadata (id, session_id, timestamp, status, ...)
  recommendations     — advisory cards linked to runs (JSON payload per card)
  executive_briefings — full Markdown briefing per run

Security (Ref: PROJECT_CONTEXT.md §7):
  - ALL queries use parameterized placeholders (?) — zero raw SQL interpolation
  - No external network calls
  - Only the three approved tables are written (raw CSV data is NEVER persisted)

Performance (Ref: ARCHITECTURE_READINESS_REVIEW.md §3.2):
  - WAL journal mode: concurrent reads without blocking writes
  - 5-second busy timeout: prevents immediate SQLITE_BUSY error

CRITICAL: Agents MUST NOT import this module directly. All database access
          routes through SQLiteMCPSkill (src.skills.sqlite_mcp).

Ref: Engineering Plan S2.3, S2.4
     PROJECT_CONTEXT.md §6.2 SQLite MCP
     ADR-004 (SQLite Persistence and Database Isolation)
     ADR-006 (Kaggle MVP — local in-process MCP implementation)
"""

from __future__ import annotations

import json
import logging
import os
import sqlite3
import sys
import uuid
from datetime import datetime, timezone
from typing import Any

from src.core.constants import (
    SQLITE_BUSY_TIMEOUT_MS,
    SQLITE_ISOLATION_LEVEL,
    SQLITE_JOURNAL_MODE,
    TABLE_ANALYSIS_RUNS,
    TABLE_RECOMMENDATIONS,
)
from src.core.exceptions import PersistenceError

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Table name constants
# ---------------------------------------------------------------------------
TABLE_EXECUTIVE_BRIEFINGS = "executive_briefings"

# ---------------------------------------------------------------------------
# Database schema DDL
# All tables use strict typing and foreign key constraints.
# Ref: Engineering Plan S2.3 | ADR-004
# ---------------------------------------------------------------------------
SCHEMA_DDL = f"""
CREATE TABLE IF NOT EXISTS {TABLE_ANALYSIS_RUNS} (
    id               TEXT PRIMARY KEY,
    session_id       TEXT NOT NULL,
    timestamp        TEXT NOT NULL,
    status           TEXT NOT NULL CHECK(status IN ('success', 'failed', 'aborted')),
    duration_seconds REAL,
    safety_status    TEXT
);

CREATE TABLE IF NOT EXISTS {TABLE_RECOMMENDATIONS} (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id           TEXT NOT NULL REFERENCES {TABLE_ANALYSIS_RUNS}(id),
    domain           TEXT NOT NULL CHECK(domain IN ('search', 'inventory', 'promotion')),
    priority         INTEGER NOT NULL,
    opportunity_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS {TABLE_EXECUTIVE_BRIEFINGS} (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id           TEXT NOT NULL REFERENCES {TABLE_ANALYSIS_RUNS}(id),
    markdown_text    TEXT NOT NULL
);
"""


def _setup_logging() -> None:
    """
    Configure logging to emit to stderr ONLY.

    CRITICAL: stdout must remain clean for JSON-RPC payloads.
    Ref: IMPLEMENTATION_PLAN.md §13 Risk (stdio stream collisions)
    """
    logging.basicConfig(
        stream=sys.stderr,
        level=logging.INFO,
        format="%(asctime)s [sqlite-mcp] %(levelname)s %(name)s: %(message)s",
    )


class SQLiteMCPServer:
    """
    Sandboxed SQLite persistence server for the Growth Advisor MVP.

    Provides parameterized, typed persistence operations for analysis run data.
    Uses WAL mode and a 5-second busy timeout for reliability.

    CONSTRAINT: NEVER called directly by agents — agents access persistence
    only via SQLiteMCPSkill (src.skills.sqlite_mcp).

    Usage:
        server = SQLiteMCPServer(db_path="/tmp/growth-advisor/advisor.db")
        server._init_schema()
        run_id = server.save_run("sess-uuid", "success", 42.1, "pass")
        server.save_recommendations(run_id, "search", 1, card_json)
        server.save_briefing(run_id, briefing_markdown)
        history = server.get_history(limit=5)

    Ref: Engineering Plan S2.3, S2.4 | ADR-004 | ADR-006
    """

    def __init__(self, db_path: str) -> None:
        """
        Args:
            db_path: Absolute path to the SQLite database file.
                     Parent directory must exist or be creatable.

        Raises:
            PersistenceError: If db_path is empty or its parent directory
                              cannot be created.
        """
        if not db_path:
            raise PersistenceError(
                "db_path must not be empty.",
                operation="init",
                table="",
            )

        self._db_path = db_path
        # Ensure parent directory exists
        parent = os.path.dirname(db_path)
        if parent and not os.path.isdir(parent):
            try:
                os.makedirs(parent, exist_ok=True)
            except OSError as exc:
                raise PersistenceError(
                    f"Cannot create database parent directory '{parent}': {exc}",
                    operation="init",
                    table="",
                ) from exc

        logger.debug("SQLiteMCPServer initialised. db_path=%s", db_path)

    # -------------------------------------------------------------------------
    # Connection and Schema
    # -------------------------------------------------------------------------

    def _get_connection(self) -> sqlite3.Connection:
        """
        Open a SQLite connection with WAL journal mode and busy timeout.

        Returns:
            sqlite3.Connection with row_factory=sqlite3.Row for dict-like access.

        Ref: Engineering Plan S2.3 | ARCHITECTURE_READINESS_REVIEW.md §3.2
        """
        conn = sqlite3.connect(
            self._db_path,
            timeout=SQLITE_BUSY_TIMEOUT_MS / 1000,  # Convert ms → seconds
            isolation_level=SQLITE_ISOLATION_LEVEL,
        )
        conn.row_factory = sqlite3.Row
        conn.execute(f"PRAGMA journal_mode={SQLITE_JOURNAL_MODE};")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def _init_schema(self) -> None:
        """
        Create all tables if they do not exist and set WAL mode.

        Safe to call multiple times (all DDL uses CREATE TABLE IF NOT EXISTS).
        Called automatically by the first operation that requires the schema.

        Ref: Engineering Plan S2.3 | ADR-004 §Decision 3
        """
        try:
            with self._get_connection() as conn:
                conn.executescript(SCHEMA_DDL)
            logger.info("SQLite schema initialised. db=%s", self._db_path)
        except sqlite3.Error as exc:
            raise PersistenceError(
                f"Schema initialisation failed: {exc}",
                operation="schema_init",
                table="all",
                context={"db_path": self._db_path},
            ) from exc

    # -------------------------------------------------------------------------
    # MCP Tool: save_run
    # -------------------------------------------------------------------------

    def save_run(
        self,
        session_id: str,
        status: str,
        duration_seconds: float,
        safety_status: str,
    ) -> str:
        """
        Insert a new analysis run record and return its generated run_id.

        All values are inserted via parameterized placeholders (no SQL injection
        possible). The run_id is a UUID4 string generated server-side.

        Args:
            session_id:       UUID of the current analysis session.
            status:           Run outcome ('success', 'failed', 'aborted').
            duration_seconds: Total workflow execution time in seconds.
            safety_status:    Result of security gates ('pass' or 'fail').

        Returns:
            Generated run_id UUID string.

        Raises:
            PersistenceError: If the INSERT fails.

        Ref: Engineering Plan S2.4 | ADR-004 §Decision 3 (parameterized queries)
        """
        run_id = str(uuid.uuid4())
        timestamp = datetime.now(tz=timezone.utc).isoformat()

        try:
            with self._get_connection() as conn:
                conn.execute(
                    f"""
                    INSERT INTO {TABLE_ANALYSIS_RUNS}
                        (id, session_id, timestamp, status, duration_seconds, safety_status)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (run_id, session_id, timestamp, status, duration_seconds, safety_status),
                )
            logger.info(
                "save_run: run_id=%s session=%s status=%s", run_id, session_id, status
            )
            return run_id
        except sqlite3.Error as exc:
            raise PersistenceError(
                f"save_run failed for session '{session_id}': {exc}",
                operation="insert",
                table=TABLE_ANALYSIS_RUNS,
                context={"session_id": session_id, "status": status},
            ) from exc

    # -------------------------------------------------------------------------
    # MCP Tool: save_recommendations
    # -------------------------------------------------------------------------

    def save_recommendations(
        self,
        run_id: str,
        domain: str,
        priority: int,
        opportunity_json: str,
    ) -> bool:
        """
        Insert a recommendation record linked to a run.

        Args:
            run_id:           Run ID returned by save_run().
            domain:           'search', 'inventory', or 'promotion'.
            priority:         Priority rank (1 = highest priority).
            opportunity_json: JSON-serialized RecommendationCard dict.

        Returns:
            True on success.

        Raises:
            PersistenceError: If the INSERT fails.

        Ref: Engineering Plan S2.4 | ADR-004 §Decision 3
        """
        try:
            with self._get_connection() as conn:
                conn.execute(
                    f"""
                    INSERT INTO {TABLE_RECOMMENDATIONS}
                        (run_id, domain, priority, opportunity_json)
                    VALUES (?, ?, ?, ?)
                    """,
                    (run_id, domain, priority, opportunity_json),
                )
            logger.debug(
                "save_recommendations: run_id=%s domain=%s priority=%d",
                run_id, domain, priority,
            )
            return True
        except sqlite3.Error as exc:
            raise PersistenceError(
                f"save_recommendations failed for run '{run_id}': {exc}",
                operation="insert",
                table=TABLE_RECOMMENDATIONS,
                context={"run_id": run_id, "domain": domain},
            ) from exc

    # -------------------------------------------------------------------------
    # MCP Tool: save_briefing
    # -------------------------------------------------------------------------

    def save_briefing(self, run_id: str, markdown_text: str) -> bool:
        """
        Insert the executive briefing Markdown for a completed run.

        Only the briefing text is stored — raw CSV content is NEVER persisted
        (Ref: ADR-004 §Decision 2).

        Args:
            run_id:        Run ID returned by save_run().
            markdown_text: Complete executive briefing in Markdown format.

        Returns:
            True on success.

        Raises:
            PersistenceError: If the INSERT fails.
        """
        try:
            with self._get_connection() as conn:
                conn.execute(
                    f"""
                    INSERT INTO {TABLE_EXECUTIVE_BRIEFINGS}
                        (run_id, markdown_text)
                    VALUES (?, ?)
                    """,
                    (run_id, markdown_text),
                )
            logger.debug(
                "save_briefing: run_id=%s chars=%d", run_id, len(markdown_text)
            )
            return True
        except sqlite3.Error as exc:
            raise PersistenceError(
                f"save_briefing failed for run '{run_id}': {exc}",
                operation="insert",
                table=TABLE_EXECUTIVE_BRIEFINGS,
                context={"run_id": run_id},
            ) from exc

    # -------------------------------------------------------------------------
    # MCP Tool: get_history
    # -------------------------------------------------------------------------

    def get_history(self, limit: int = 10) -> str:
        """
        Return a JSON-serialized list of recent analysis runs (newest first).

        Each record includes: id, session_id, timestamp, status,
        duration_seconds, and safety_status.

        Args:
            limit: Maximum number of runs to return. Default: 10.

        Returns:
            JSON string (array of run record dicts).

        Raises:
            PersistenceError: If the SELECT fails.
        """
        try:
            with self._get_connection() as conn:
                cursor = conn.execute(
                    f"""
                    SELECT id, session_id, timestamp, status,
                           duration_seconds, safety_status
                    FROM   {TABLE_ANALYSIS_RUNS}
                    ORDER BY timestamp DESC
                    LIMIT ?
                    """,
                    (limit,),
                )
                rows = [dict(row) for row in cursor.fetchall()]
            logger.debug("get_history: returned %d records", len(rows))
            return json.dumps(rows)
        except sqlite3.Error as exc:
            raise PersistenceError(
                f"get_history failed: {exc}",
                operation="select",
                table=TABLE_ANALYSIS_RUNS,
                context={"limit": limit},
            ) from exc

    # -------------------------------------------------------------------------
    # Repository extension: get_run_with_briefing
    # -------------------------------------------------------------------------

    def get_run_with_briefing(self, run_id: str) -> dict[str, Any] | None:
        """
        Return a single run record with its executive briefing text.

        Used by the Streamlit history panel to display a past briefing.

        Args:
            run_id: The UUID of the run to retrieve.

        Returns:
            Dict with run metadata + 'briefing_markdown' key, or None if not found.

        Raises:
            PersistenceError: If the SELECT fails.
        """
        try:
            with self._get_connection() as conn:
                cursor = conn.execute(
                    f"""
                    SELECT r.id, r.session_id, r.timestamp, r.status,
                           r.duration_seconds, r.safety_status,
                           b.markdown_text AS briefing_markdown
                    FROM   {TABLE_ANALYSIS_RUNS} r
                    LEFT JOIN {TABLE_EXECUTIVE_BRIEFINGS} b ON b.run_id = r.id
                    WHERE  r.id = ?
                    """,
                    (run_id,),
                )
                row = cursor.fetchone()
            return dict(row) if row else None
        except sqlite3.Error as exc:
            raise PersistenceError(
                f"get_run_with_briefing failed for run_id '{run_id}': {exc}",
                operation="select",
                table=TABLE_ANALYSIS_RUNS,
                context={"run_id": run_id},
            ) from exc

    # -------------------------------------------------------------------------
    # Repository extension: get_recommendations_for_run
    # -------------------------------------------------------------------------

    def get_recommendations_for_run(self, run_id: str) -> list[dict[str, Any]]:
        """
        Return all recommendation records for a given run.

        Args:
            run_id: The UUID of the run.

        Returns:
            List of recommendation dicts (ordered by priority ASC).
            Each dict has: id, run_id, domain, priority, opportunity_json.

        Raises:
            PersistenceError: If the SELECT fails.
        """
        try:
            with self._get_connection() as conn:
                cursor = conn.execute(
                    f"""
                    SELECT id, run_id, domain, priority, opportunity_json
                    FROM   {TABLE_RECOMMENDATIONS}
                    WHERE  run_id = ?
                    ORDER BY priority ASC
                    """,
                    (run_id,),
                )
                return [dict(row) for row in cursor.fetchall()]
        except sqlite3.Error as exc:
            raise PersistenceError(
                f"get_recommendations_for_run failed for run_id '{run_id}': {exc}",
                operation="select",
                table=TABLE_RECOMMENDATIONS,
                context={"run_id": run_id},
            ) from exc

    @property
    def db_path(self) -> str:
        """Return the database file path."""
        return self._db_path


def main() -> None:
    """
    Entry point for running SQLiteMCPServer as a standalone process.

    For the Kaggle MVP, the server is used in-process via SQLiteMCPSkill.
    This entry point is provided for future subprocess deployment.
    """
    _setup_logging()
    db_path = os.environ.get(
        "SQLITE_DB_PATH", "/tmp/growth-advisor/advisor.db"
    )
    logger.info("SQLite MCP Server starting. db_path=%s", db_path)
    server = SQLiteMCPServer(db_path=db_path)
    server._init_schema()
    logger.info("SQLiteMCPServer ready. db_path=%s", server.db_path)
    # In production, this would start the stdio MCP server loop here.
    # For the Kaggle MVP, the server is used in-process (ADR-006).


if __name__ == "__main__":
    main()
