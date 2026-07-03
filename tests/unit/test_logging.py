"""
tests.unit.test_logging — Unit Tests for src.core.logging
==========================================================
Tests the logging configuration functions, RunContext context manager,
and context-variable injection into log records.

Ref: Engineering Plan S1.1 | src.core.logging
"""

from __future__ import annotations

import logging
import sys

import pytest

from src.core.logging import (
    RunContext,
    _agent_id_var,
    _node_var,
    _run_id_var,
    _session_id_var,
    configure_logging,
    configure_mcp_logging,
    get_logger,
)


class TestConfigureLogging:
    """Tests for configure_logging()."""

    def test_configure_logging_sets_root_level(self) -> None:
        """configure_logging sets the root logger to the specified level."""
        configure_logging(level="DEBUG", stream=sys.stderr)
        assert logging.getLogger().level == logging.DEBUG
        # Reset to INFO to avoid polluting other tests
        configure_logging(level="INFO", stream=sys.stderr)

    def test_configure_logging_accepts_all_levels(self) -> None:
        """configure_logging accepts all standard Python log levels."""
        for level in ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]:
            configure_logging(level=level, stream=sys.stderr)  # Should not raise

    def test_configure_logging_text_format(self) -> None:
        """configure_logging with fmt='text' does not raise."""
        configure_logging(level="INFO", fmt="text", stream=sys.stderr)

    def test_configure_logging_json_format(self) -> None:
        """configure_logging with fmt='json' does not raise."""
        configure_logging(level="INFO", fmt="json", stream=sys.stderr)


class TestConfigureMCPLogging:
    """Tests for configure_mcp_logging()."""

    def test_mcp_logging_uses_stderr(self) -> None:
        """configure_mcp_logging routes to stderr (verified via handler check)."""
        configure_mcp_logging(server_name="test-mcp", level="INFO")
        root_handlers = logging.getLogger().handlers
        assert any(
            getattr(h, "stream", None) is sys.stderr
            for h in root_handlers
        ), "Expected at least one handler writing to stderr"

    def test_mcp_logging_does_not_use_stdout(self) -> None:
        """configure_mcp_logging must never route to stdout (JSON-RPC collision risk)."""
        configure_mcp_logging(server_name="test-mcp", level="INFO")
        root_handlers = logging.getLogger().handlers
        assert not any(
            getattr(h, "stream", None) is sys.stdout
            for h in root_handlers
        ), "No handler should write to stdout in MCP mode"


class TestGetLogger:
    """Tests for get_logger()."""

    def test_returns_logger_instance(self) -> None:
        """get_logger returns a logging.Logger instance."""
        logger = get_logger("test.module")
        assert isinstance(logger, logging.Logger)

    def test_logger_name_matches_argument(self) -> None:
        """Logger name matches the provided name argument."""
        logger = get_logger("my.custom.module")
        assert logger.name == "my.custom.module"


class TestRunContext:
    """Tests for the RunContext context manager."""

    def teardown_method(self) -> None:
        """Reset context variables after each test."""
        # Reset by entering a clean RunContext
        with RunContext():
            pass

    def test_sets_run_id_within_context(self) -> None:
        """run_id is set inside RunContext and cleared after exit."""
        assert _run_id_var.get() == ""
        with RunContext(run_id="test-run-123"):
            assert _run_id_var.get() == "test-run-123"
        assert _run_id_var.get() == ""

    def test_sets_session_id_within_context(self) -> None:
        """session_id is set inside RunContext."""
        with RunContext(session_id="sess-456"):
            assert _session_id_var.get() == "sess-456"

    def test_sets_agent_id_within_context(self) -> None:
        """agent_id is set inside RunContext."""
        with RunContext(agent_id="search_insights"):
            assert _agent_id_var.get() == "search_insights"

    def test_sets_node_within_context(self) -> None:
        """node is set inside RunContext."""
        with RunContext(node="3"):
            assert _node_var.get() == "3"

    def test_clears_all_vars_after_exit(self) -> None:
        """All context vars are reset to empty strings after context exit."""
        with RunContext(run_id="r", session_id="s", agent_id="a", node="n"):
            pass
        assert _run_id_var.get() == ""
        assert _session_id_var.get() == ""
        assert _agent_id_var.get() == ""
        assert _node_var.get() == ""

    def test_nested_contexts_restore_outer_values(self) -> None:
        """Nested RunContext restores outer context values on exit."""
        with RunContext(run_id="outer"):
            assert _run_id_var.get() == "outer"
            with RunContext(run_id="inner"):
                assert _run_id_var.get() == "inner"
            assert _run_id_var.get() == "outer"

    def test_context_restored_on_exception(self) -> None:
        """Context vars are restored even when an exception is raised inside."""
        with pytest.raises(ValueError):
            with RunContext(run_id="exc-test"):
                raise ValueError("test error")
        assert _run_id_var.get() == ""

    def test_returns_self_from_enter(self) -> None:
        """__enter__ returns the RunContext instance."""
        ctx = RunContext(run_id="test")
        result = ctx.__enter__()
        assert result is ctx
        ctx.__exit__(None, None, None)
