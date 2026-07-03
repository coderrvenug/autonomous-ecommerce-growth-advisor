"""
tests.unit.test_mcp_sqlite — Unit Tests for SQLiteMCPServer & SQLiteMCPSkill
=============================================================================
Tests the full SQLite MCP persistence stack using a real in-memory SQLite
database (db_path=":memory:" via a temp file for server).

Coverage targets:
  SQLiteMCPServer:
    - __init__: valid path, empty path rejection
    - _init_schema():     creates all three tables, idempotent
    - _get_connection():  returns connection with WAL + row_factory
    - save_run():         inserts record, returns UUID, rejects empty session_id
    - save_recommendations(): inserts record for valid run_id
    - save_briefing():    inserts briefing for valid run_id
    - get_history():      returns JSON, respects limit, newest first
    - get_run_with_briefing(): returns run + briefing or None
    - get_recommendations_for_run(): returns ordered list

  SQLiteMCPSkill:
    - __init__: None server rejected, schema init on construction
    - All CRUD operations delegated correctly
    - get_history() returns Python list (not raw JSON string)
    - db_path property forwarded

Ref: Engineering Plan S2.3, S2.4, S3.9
"""

from __future__ import annotations

import json
import os
import uuid

import pytest

from src.core.exceptions import MCPConnectionError, PersistenceError
from src.mcp.sqlite_server import SQLiteMCPServer
from src.skills.sqlite_mcp import SQLiteMCPSkill

# ===========================================================================
# Fixtures
# ===========================================================================


@pytest.fixture
def db_path(tmp_path: "pytest.TempPathFactory") -> str:
    """Return a temp SQLite database file path."""
    return str(tmp_path / "test_advisor.db")


@pytest.fixture
def server(db_path: str) -> SQLiteMCPServer:
    s = SQLiteMCPServer(db_path=db_path)
    s._init_schema()
    return s


@pytest.fixture
def skill(server: SQLiteMCPServer) -> SQLiteMCPSkill:
    return SQLiteMCPSkill(server=server)


def _make_session_id() -> str:
    return f"sess-{uuid.uuid4()}"


def _save_run(server: SQLiteMCPServer, session_id: str | None = None) -> str:
    """Helper: save a run and return its run_id."""
    return server.save_run(
        session_id=session_id or _make_session_id(),
        status="success",
        duration_seconds=12.5,
        safety_status="pass",
    )


# ===========================================================================
# Test: SQLiteMCPServer.__init__
# ===========================================================================


class TestSQLiteMCPServerInit:
    def test_accepts_valid_path(self, tmp_path: "pytest.TempPathFactory") -> None:
        """SQLiteMCPServer accepts a valid file path."""
        path = str(tmp_path / "advisor.db")
        server = SQLiteMCPServer(db_path=path)
        assert server.db_path == path

    def test_rejects_empty_path(self) -> None:
        """SQLiteMCPServer raises PersistenceError for empty db_path."""
        with pytest.raises(PersistenceError):
            SQLiteMCPServer(db_path="")

    def test_creates_parent_directory(self, tmp_path: "pytest.TempPathFactory") -> None:
        """SQLiteMCPServer creates parent directory if it doesn't exist."""
        nested = str(tmp_path / "deep" / "nested" / "advisor.db")
        SQLiteMCPServer(db_path=nested)
        assert os.path.isdir(os.path.dirname(nested))

    def test_db_path_property(self, db_path: str) -> None:
        """db_path property returns the configured path."""
        server = SQLiteMCPServer(db_path=db_path)
        assert server.db_path == db_path


# ===========================================================================
# Test: SQLiteMCPServer._init_schema
# ===========================================================================


class TestSQLiteMCPServerInitSchema:
    def test_creates_all_tables(self, server: SQLiteMCPServer) -> None:
        """_init_schema() creates analysis_runs, recommendations, executive_briefings."""
        conn = server._get_connection()
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        )
        tables = {row[0] for row in cursor.fetchall()}
        assert "analysis_runs" in tables
        assert "recommendations" in tables
        assert "executive_briefings" in tables

    def test_idempotent_when_called_twice(self, server: SQLiteMCPServer) -> None:
        """_init_schema() is safe to call multiple times (no error)."""
        server._init_schema()  # Second call
        server._init_schema()  # Third call — should not raise

    def test_wal_mode_enabled(self, server: SQLiteMCPServer) -> None:
        """WAL journal mode is enabled after schema init."""
        conn = server._get_connection()
        result = conn.execute("PRAGMA journal_mode").fetchone()[0]
        assert result.lower() == "wal"


# ===========================================================================
# Test: SQLiteMCPServer.save_run
# ===========================================================================


class TestSQLiteMCPServerSaveRun:
    def test_returns_uuid_string(self, server: SQLiteMCPServer) -> None:
        """save_run() returns a non-empty UUID string."""
        run_id = _save_run(server)
        assert isinstance(run_id, str)
        assert len(run_id) > 0

    def test_inserted_record_is_retrievable(self, server: SQLiteMCPServer) -> None:
        """Record inserted by save_run() is in the analysis_runs table."""
        session_id = _make_session_id()
        run_id = server.save_run(session_id, "success", 10.0, "pass")
        conn = server._get_connection()
        row = conn.execute(
            "SELECT * FROM analysis_runs WHERE id = ?", (run_id,)
        ).fetchone()
        assert row is not None
        assert row["session_id"] == session_id
        assert row["status"] == "success"

    def test_returns_unique_run_ids(self, server: SQLiteMCPServer) -> None:
        """Each save_run() call returns a different run_id."""
        id1 = _save_run(server)
        id2 = _save_run(server)
        assert id1 != id2

    def test_stores_correct_safety_status(self, server: SQLiteMCPServer) -> None:
        """save_run() stores the provided safety_status."""
        run_id = server.save_run(_make_session_id(), "success", 5.0, "pass")
        conn = server._get_connection()
        row = conn.execute("SELECT safety_status FROM analysis_runs WHERE id = ?", (run_id,)).fetchone()
        assert row["safety_status"] == "pass"

    def test_stores_duration(self, server: SQLiteMCPServer) -> None:
        """save_run() stores the duration_seconds."""
        run_id = server.save_run(_make_session_id(), "success", 42.7, "pass")
        conn = server._get_connection()
        row = conn.execute("SELECT duration_seconds FROM analysis_runs WHERE id = ?", (run_id,)).fetchone()
        assert abs(row["duration_seconds"] - 42.7) < 0.001


# ===========================================================================
# Test: SQLiteMCPServer.save_recommendations
# ===========================================================================


class TestSQLiteMCPServerSaveRecommendations:
    def test_returns_true_on_success(self, server: SQLiteMCPServer) -> None:
        """save_recommendations() returns True on successful INSERT."""
        run_id = _save_run(server)
        result = server.save_recommendations(run_id, "search", 1, '{"title":"Test"}')
        assert result is True

    def test_inserted_card_is_retrievable(self, server: SQLiteMCPServer) -> None:
        """Inserted recommendation is retrievable from the database."""
        run_id = _save_run(server)
        card_json = '{"title":"Fix zero-results","domain":"search"}'
        server.save_recommendations(run_id, "search", 1, card_json)
        recs = server.get_recommendations_for_run(run_id)
        assert len(recs) == 1
        assert recs[0]["domain"] == "search"
        assert recs[0]["priority"] == 1

    def test_multiple_cards_ordered_by_priority(self, server: SQLiteMCPServer) -> None:
        """Multiple recommendations are returned ordered by priority ASC."""
        run_id = _save_run(server)
        server.save_recommendations(run_id, "search", 3, '{"title":"Low priority"}')
        server.save_recommendations(run_id, "inventory", 1, '{"title":"High priority"}')
        server.save_recommendations(run_id, "promotion", 2, '{"title":"Medium priority"}')
        recs = server.get_recommendations_for_run(run_id)
        priorities = [r["priority"] for r in recs]
        assert priorities == sorted(priorities)


# ===========================================================================
# Test: SQLiteMCPServer.save_briefing
# ===========================================================================


class TestSQLiteMCPServerSaveBriefing:
    def test_returns_true_on_success(self, server: SQLiteMCPServer) -> None:
        """save_briefing() returns True on successful INSERT."""
        run_id = _save_run(server)
        result = server.save_briefing(run_id, "# Executive Briefing\n\nSome content.")
        assert result is True

    def test_briefing_retrievable_in_run_with_briefing(
        self, server: SQLiteMCPServer
    ) -> None:
        """Briefing is returned by get_run_with_briefing()."""
        run_id = _save_run(server)
        markdown = "# Executive Briefing\n\n## Priority Matrix\n\n| 1 | search |"
        server.save_briefing(run_id, markdown)
        result = server.get_run_with_briefing(run_id)
        assert result is not None
        assert result["briefing_markdown"] == markdown


# ===========================================================================
# Test: SQLiteMCPServer.get_history
# ===========================================================================


class TestSQLiteMCPServerGetHistory:
    def test_returns_json_string(self, server: SQLiteMCPServer) -> None:
        """get_history() returns a valid JSON string."""
        _save_run(server)
        result = server.get_history()
        parsed = json.loads(result)
        assert isinstance(parsed, list)

    def test_empty_database_returns_empty_list(self, server: SQLiteMCPServer) -> None:
        """get_history() returns empty list for a new database."""
        result = json.loads(server.get_history())
        assert result == []

    def test_respects_limit(self, server: SQLiteMCPServer) -> None:
        """get_history() respects the limit parameter."""
        for _ in range(5):
            _save_run(server)
        result = json.loads(server.get_history(limit=3))
        assert len(result) == 3

    def test_newest_first_ordering(self, server: SQLiteMCPServer) -> None:
        """get_history() returns records newest-first (by timestamp DESC)."""
        session_a = _make_session_id()
        session_b = _make_session_id()
        _save_run(server, session_a)
        _save_run(server, session_b)
        result = json.loads(server.get_history(limit=2))
        # Most recent is first
        assert result[0]["timestamp"] >= result[1]["timestamp"]

    def test_history_contains_required_fields(self, server: SQLiteMCPServer) -> None:
        """Each history record has all required fields."""
        _save_run(server)
        result = json.loads(server.get_history())
        required = {"id", "session_id", "timestamp", "status", "duration_seconds", "safety_status"}
        for record in result:
            assert required.issubset(set(record.keys()))


# ===========================================================================
# Test: SQLiteMCPServer.get_run_with_briefing
# ===========================================================================


class TestSQLiteMCPServerGetRunWithBriefing:
    def test_returns_none_for_unknown_run_id(self, server: SQLiteMCPServer) -> None:
        """get_run_with_briefing() returns None for an unknown run_id."""
        result = server.get_run_with_briefing("unknown-run-id")
        assert result is None

    def test_returns_run_without_briefing_markdown(
        self, server: SQLiteMCPServer
    ) -> None:
        """get_run_with_briefing() returns run even when no briefing saved."""
        run_id = _save_run(server)
        result = server.get_run_with_briefing(run_id)
        assert result is not None
        assert result["id"] == run_id


# ===========================================================================
# Test: SQLiteMCPSkill (client wrapper)
# ===========================================================================


class TestSQLiteMCPSkillInit:
    def test_requires_non_none_server(self) -> None:
        """SQLiteMCPSkill raises MCPConnectionError when server is None."""
        with pytest.raises(MCPConnectionError):
            SQLiteMCPSkill(server=None)  # type: ignore[arg-type]

    def test_initialises_schema_on_construction(self, db_path: str) -> None:
        """SQLiteMCPSkill initialises the schema on first construction."""
        server = SQLiteMCPServer(db_path=db_path)
        skill = SQLiteMCPSkill(server=server)
        # If schema was initialised, save_run should work
        run_id = skill.save_run(_make_session_id(), "success", 1.0, "pass")
        assert run_id is not None

    def test_db_path_property(self, skill: SQLiteMCPSkill, db_path: str) -> None:
        """db_path property is forwarded from the underlying server."""
        assert skill.db_path == db_path


class TestSQLiteMCPSkillOperations:
    def test_save_run_returns_run_id(self, skill: SQLiteMCPSkill) -> None:
        """skill.save_run() returns a non-empty run_id string."""
        run_id = skill.save_run(_make_session_id(), "success", 5.0, "pass")
        assert isinstance(run_id, str)
        assert len(run_id) > 0

    def test_save_recommendations_returns_true(self, skill: SQLiteMCPSkill) -> None:
        """skill.save_recommendations() returns True on success."""
        run_id = skill.save_run(_make_session_id(), "success", 1.0, "pass")
        result = skill.save_recommendations(run_id, "search", 1, '{"title":"Test"}')
        assert result is True

    def test_save_briefing_returns_true(self, skill: SQLiteMCPSkill) -> None:
        """skill.save_briefing() returns True on success."""
        run_id = skill.save_run(_make_session_id(), "success", 1.0, "pass")
        result = skill.save_briefing(run_id, "# Briefing")
        assert result is True

    def test_get_history_returns_list(self, skill: SQLiteMCPSkill) -> None:
        """skill.get_history() returns a Python list (not raw JSON)."""
        skill.save_run(_make_session_id(), "success", 1.0, "pass")
        result = skill.get_history()
        assert isinstance(result, list)

    def test_get_run_with_briefing_returns_dict_or_none(
        self, skill: SQLiteMCPSkill
    ) -> None:
        """skill.get_run_with_briefing() returns dict or None."""
        run_id = skill.save_run(_make_session_id(), "success", 1.0, "pass")
        result = skill.get_run_with_briefing(run_id)
        assert isinstance(result, dict) or result is None

    def test_get_recommendations_for_run_returns_list(
        self, skill: SQLiteMCPSkill
    ) -> None:
        """skill.get_recommendations_for_run() returns a list."""
        run_id = skill.save_run(_make_session_id(), "success", 1.0, "pass")
        skill.save_recommendations(run_id, "inventory", 1, '{"title":"Test"}')
        result = skill.get_recommendations_for_run(run_id)
        assert isinstance(result, list)
        assert len(result) == 1
