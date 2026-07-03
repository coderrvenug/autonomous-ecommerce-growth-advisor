"""
src.skills.sqlite_mcp — Client-Side SQLite MCP Skill
=====================================================
Thin client wrapper that provides a typed Python API over SQLiteMCPServer.

For the Kaggle MVP (ADR-006), this skill calls the server in-process. The
interface is identical to what a real subprocess MCP client would expose, so
the skill can be upgraded to subprocess mode without any agent code changes.

CRITICAL CONSTRAINT: Agents MUST NOT import sqlite3 directly. All database
access routes through this skill → SQLiteMCPServer.

Architecture boundary (Ref: ADR-004 §Decision 3):
  Agent code → SQLiteMCPSkill → SQLiteMCPServer → sqlite3 → SQLite DB

What IS persisted (Ref: ADR-004 §Decision 2):
  ✅ Analysis run metadata (session_id, status, duration, safety_status)
  ✅ Recommendation cards as JSON
  ✅ Executive briefing Markdown

What is NEVER persisted:
  ❌ Raw CSV file contents
  ❌ User-uploaded binary data

Owner: GrowthAdvisorWorkflow (Node 8 persistence)
Consumers: GrowthAdvisorWorkflow, Streamlit history panel

Ref: Engineering Plan S3.9 (Skill 6 — SQLite MCP Access)
     PROJECT_CONTEXT.md §4 Skill Matrix
     PROJECT_CONTEXT.md §6.2 SQLite MCP
     ADR-002 Skill 6 | ADR-004 | ADR-006
"""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING, Any, cast

from src.core.exceptions import MCPConnectionError, PersistenceError

if TYPE_CHECKING:
    from src.mcp.sqlite_server import SQLiteMCPServer

logger = logging.getLogger(__name__)


class SQLiteMCPSkill:
    """
    Client-side wrapper for SQLiteMCPServer.

    Provides a typed Python API for persistence operations. All writes use
    parameterized queries (enforced in SQLiteMCPServer). Schema is initialised
    lazily on first use.

    CONSTRAINT: NEVER imports sqlite3. NEVER executes raw SQL.
    All persistence routes through SQLiteMCPServer.

    Usage:
        server = SQLiteMCPServer(db_path="/tmp/growth-advisor/advisor.db")
        server._init_schema()
        skill = SQLiteMCPSkill(server=server)

        run_id = skill.save_run("sess-uuid", "success", 42.1, "pass")
        skill.save_recommendations(run_id, "search", 1, card_json)
        skill.save_briefing(run_id, briefing_markdown)
        history = skill.get_history(limit=5)

    Ref: Engineering Plan S3.9 | ADR-002 Skill 6 | ADR-004
    """

    def __init__(self, server: "SQLiteMCPServer") -> None:
        """
        Args:
            server: SQLiteMCPServer instance (in-process for MVP).

        Raises:
            MCPConnectionError: If server is None.
        """
        if server is None:
            raise MCPConnectionError(
                "SQLiteMCPSkill requires a non-None SQLiteMCPServer instance.",
                server_name="sqlite",
            )
        self._server = server
        # Initialise schema on first construction — idempotent
        try:
            self._server._init_schema()
        except PersistenceError as exc:
            raise MCPConnectionError(
                f"SQLiteMCPSkill: schema initialisation failed: {exc}",
                server_name="sqlite",
                context={"error": str(exc)},
            ) from exc

        logger.debug("SQLiteMCPSkill ready. db_path=%s", server.db_path)

    # -------------------------------------------------------------------------
    # save_run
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

        Args:
            session_id:       UUID of the current analysis session.
            status:           Run outcome ('success', 'failed', 'aborted').
            duration_seconds: Total workflow execution time in seconds.
            safety_status:    Result of security gates ('pass' or 'fail').

        Returns:
            Generated run_id UUID string.

        Raises:
            PersistenceError: If the INSERT fails.
            MCPConnectionError: On unexpected errors.

        Ref: Engineering Plan S3.9
        """
        logger.debug(
            "SQLiteMCPSkill.save_run: session=%s status=%s", session_id, status
        )
        try:
            return self._server.save_run(
                session_id=session_id,
                status=status,
                duration_seconds=duration_seconds,
                safety_status=safety_status,
            )
        except PersistenceError:
            raise
        except Exception as exc:
            raise MCPConnectionError(
                f"Unexpected error in save_run for session '{session_id}': {exc}",
                server_name="sqlite",
                context={"session_id": session_id},
            ) from exc

    # -------------------------------------------------------------------------
    # save_recommendations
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
            opportunity_json: JSON-serialized RecommendationCard.

        Returns:
            True on success.

        Raises:
            PersistenceError: If the INSERT fails.
        """
        logger.debug(
            "SQLiteMCPSkill.save_recommendations: run_id=%s domain=%s", run_id, domain
        )
        try:
            return self._server.save_recommendations(
                run_id=run_id,
                domain=domain,
                priority=priority,
                opportunity_json=opportunity_json,
            )
        except PersistenceError:
            raise
        except Exception as exc:
            raise MCPConnectionError(
                f"Unexpected error in save_recommendations: {exc}",
                server_name="sqlite",
            ) from exc

    # -------------------------------------------------------------------------
    # save_briefing
    # -------------------------------------------------------------------------

    def save_briefing(self, run_id: str, markdown_text: str) -> bool:
        """
        Insert the executive briefing Markdown for a completed run.

        Raw CSV data is NEVER passed to this method (ADR-004 §Decision 2).

        Args:
            run_id:        Run ID returned by save_run().
            markdown_text: Complete executive briefing in Markdown format.

        Returns:
            True on success.

        Raises:
            PersistenceError: If the INSERT fails.
        """
        logger.debug(
            "SQLiteMCPSkill.save_briefing: run_id=%s chars=%d", run_id, len(markdown_text)
        )
        try:
            return self._server.save_briefing(
                run_id=run_id, markdown_text=markdown_text
            )
        except PersistenceError:
            raise
        except Exception as exc:
            raise MCPConnectionError(
                f"Unexpected error in save_briefing: {exc}",
                server_name="sqlite",
            ) from exc

    # -------------------------------------------------------------------------
    # get_history
    # -------------------------------------------------------------------------

    def get_history(self, limit: int = 10) -> list[dict[str, Any]]:
        """
        Retrieve the most recent analysis runs from the database.

        Args:
            limit: Maximum number of runs to return (default 10).

        Returns:
            List of run record dicts, newest first. Each dict contains:
            id, session_id, timestamp, status, duration_seconds, safety_status.

        Raises:
            PersistenceError: If the SELECT fails.
        """
        logger.debug("SQLiteMCPSkill.get_history: limit=%d", limit)
        try:
            json_str = self._server.get_history(limit=limit)
            return cast("list[dict[str, Any]]", json.loads(json_str))
        except PersistenceError:
            raise
        except Exception as exc:
            raise MCPConnectionError(
                f"Unexpected error in get_history: {exc}",
                server_name="sqlite",
            ) from exc

    # -------------------------------------------------------------------------
    # get_run_with_briefing (repository extension)
    # -------------------------------------------------------------------------

    def get_run_with_briefing(self, run_id: str) -> dict[str, Any] | None:
        """
        Return a single run record with its executive briefing Markdown.

        Used by the Streamlit history panel to display past briefings.

        Args:
            run_id: UUID of the run to retrieve.

        Returns:
            Dict with run metadata + 'briefing_markdown', or None if not found.
        """
        logger.debug("SQLiteMCPSkill.get_run_with_briefing: run_id=%s", run_id)
        try:
            return self._server.get_run_with_briefing(run_id=run_id)
        except PersistenceError:
            raise
        except Exception as exc:
            raise MCPConnectionError(
                f"Unexpected error in get_run_with_briefing: {exc}",
                server_name="sqlite",
            ) from exc

    # -------------------------------------------------------------------------
    # get_recommendations_for_run (repository extension)
    # -------------------------------------------------------------------------

    def get_recommendations_for_run(self, run_id: str) -> list[dict[str, Any]]:
        """
        Return all recommendation records for a given run.

        Args:
            run_id: UUID of the run.

        Returns:
            List of recommendation dicts, ordered by priority ASC.
        """
        logger.debug(
            "SQLiteMCPSkill.get_recommendations_for_run: run_id=%s", run_id
        )
        try:
            return self._server.get_recommendations_for_run(run_id=run_id)
        except PersistenceError:
            raise
        except Exception as exc:
            raise MCPConnectionError(
                f"Unexpected error in get_recommendations_for_run: {exc}",
                server_name="sqlite",
            ) from exc

    @property
    def db_path(self) -> str:
        """Return the database file path from the underlying server."""
        return self._server.db_path
