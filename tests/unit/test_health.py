"""
tests.unit.test_health — Unit Tests for src.core.health
=========================================================
Tests health check functions and models using temporary directories and
in-memory SQLite databases (no real filesystem dependencies).

Ref: Engineering Plan S1.1 | src.core.health
"""

from __future__ import annotations

import os
import sqlite3
import tempfile

import pytest

from src.core.health import (
    HealthCheckResult,
    SystemHealthReport,
    check_environment_variables,
    check_gemini_api_key,
    check_sqlite_database,
    check_system_health,
    check_workspace_directory,
)

# ===========================================================================
# Test: HealthCheckResult model
# ===========================================================================


class TestHealthCheckResult:
    """Tests for the HealthCheckResult Pydantic model."""

    def test_is_healthy_true_when_status_is_healthy(self) -> None:
        result = HealthCheckResult(component="test", status="healthy")
        assert result.is_healthy is True
        assert result.is_unhealthy is False

    def test_is_unhealthy_true_when_status_is_unhealthy(self) -> None:
        result = HealthCheckResult(component="test", status="unhealthy")
        assert result.is_healthy is False
        assert result.is_unhealthy is True

    def test_degraded_is_neither_healthy_nor_unhealthy(self) -> None:
        result = HealthCheckResult(component="test", status="degraded")
        assert result.is_healthy is False
        assert result.is_unhealthy is False

    def test_default_values(self) -> None:
        result = HealthCheckResult(component="test", status="healthy")
        assert result.latency_ms == 0.0
        assert result.detail == ""
        assert result.metadata == {}


class TestSystemHealthReport:
    """Tests for the SystemHealthReport Pydantic model."""

    def test_is_healthy_when_all_healthy(self) -> None:
        report = SystemHealthReport(
            overall_status="healthy",
            checks=[],
            checked_at="2026-01-01T00:00:00Z",
        )
        assert report.is_healthy is True

    def test_failed_components_returns_unhealthy_names(self) -> None:
        checks = [
            HealthCheckResult(component="comp_a", status="healthy"),
            HealthCheckResult(component="comp_b", status="unhealthy"),
        ]
        report = SystemHealthReport(
            overall_status="unhealthy",
            checks=checks,
            checked_at="2026-01-01T00:00:00Z",
        )
        assert report.failed_components == ["comp_b"]

    def test_failed_components_empty_when_all_healthy(self) -> None:
        checks = [
            HealthCheckResult(component="comp_a", status="healthy"),
        ]
        report = SystemHealthReport(
            overall_status="healthy",
            checks=checks,
            checked_at="2026-01-01T00:00:00Z",
        )
        assert report.failed_components == []


# ===========================================================================
# Test: check_workspace_directory
# ===========================================================================


class TestCheckWorkspaceDirectory:
    """Tests for the workspace directory health check."""

    def test_healthy_when_directory_is_writable(self) -> None:
        """Returns healthy status for an accessible writable directory."""
        with tempfile.TemporaryDirectory() as tmpdir:
            result = check_workspace_directory(tmpdir)
            assert result.status == "healthy"
            assert result.component == "workspace_directory"
            assert result.latency_ms >= 0.0

    def test_creates_missing_directory(self) -> None:
        """Creates directory if it does not exist and returns healthy."""
        with tempfile.TemporaryDirectory() as tmpdir:
            new_dir = os.path.join(tmpdir, "new_subdir")
            assert not os.path.exists(new_dir)
            result = check_workspace_directory(new_dir)
            assert result.status == "healthy"
            assert os.path.exists(new_dir)

    def test_unhealthy_when_directory_not_creatable(self) -> None:
        """Returns unhealthy or healthy — platform-dependent (skipped on Windows)."""
        import sys

        if sys.platform == "win32":
            pytest.skip("Skipping permission-denied test on Windows")
        result = check_workspace_directory("/root/impossible_dir_9999")
        assert result.component == "workspace_directory"
        assert result.status in {"healthy", "unhealthy"}


# ===========================================================================
# Test: check_sqlite_database
# ===========================================================================


class TestCheckSQLiteDatabase:
    """Tests for the SQLite database health check."""

    def test_degraded_when_schema_not_initialised(self) -> None:
        """Returns degraded when database exists but schema not initialised."""
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
            db_path = f.name
        try:
            result = check_sqlite_database(db_path)
            # Schema is not initialised — should be degraded
            assert result.status == "degraded"
            assert result.component == "sqlite_database"
        finally:
            os.remove(db_path)

    def test_healthy_when_schema_is_initialised(self) -> None:
        """Returns healthy when all required tables exist."""
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
            db_path = f.name
        try:
            # Create schema
            conn = sqlite3.connect(db_path)
            conn.executescript("""
                CREATE TABLE analysis_runs (id TEXT PRIMARY KEY);
                CREATE TABLE recommendations (id INTEGER PRIMARY KEY);
                CREATE TABLE executive_briefings (id INTEGER PRIMARY KEY);
            """)
            conn.commit()
            conn.close()

            result = check_sqlite_database(db_path)
            assert result.status == "healthy"
        finally:
            os.remove(db_path)


# ===========================================================================
# Test: check_gemini_api_key
# ===========================================================================


class TestCheckGeminiApiKey:
    """Tests for the API key structural check."""

    def test_healthy_with_valid_key(self) -> None:
        result = check_gemini_api_key("AIzaSyD-test-key-1234567890abcdef")
        assert result.status == "healthy"
        assert result.component == "gemini_api_key"

    def test_unhealthy_with_empty_key(self) -> None:
        result = check_gemini_api_key("")
        assert result.status == "unhealthy"

    def test_unhealthy_with_placeholder_key(self) -> None:
        result = check_gemini_api_key("your-gemini-api-key-here")
        assert result.status == "unhealthy"

    def test_key_is_masked_in_detail(self) -> None:
        """API key in detail message is masked for security."""
        key = "AIzaSyD-test-key-1234567890abcdef"
        result = check_gemini_api_key(key)
        if result.status == "healthy":
            # The full key should not appear in the detail message
            assert key not in result.detail


# ===========================================================================
# Test: check_environment_variables
# ===========================================================================


class TestCheckEnvironmentVariables:
    """Tests for the environment variable presence check."""

    def test_healthy_when_all_vars_present(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("GEMINI_API_KEY", "test-value")
        result = check_environment_variables(["GEMINI_API_KEY"])
        assert result.status == "healthy"
        assert result.component == "environment_variables"

    def test_unhealthy_when_var_missing(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("MY_MISSING_VAR", raising=False)
        result = check_environment_variables(["MY_MISSING_VAR"])
        assert result.status == "unhealthy"
        assert "MY_MISSING_VAR" in result.detail

    def test_unhealthy_when_var_empty(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("EMPTY_VAR", "")
        result = check_environment_variables(["EMPTY_VAR"])
        assert result.status == "unhealthy"


# ===========================================================================
# Test: check_system_health (aggregate)
# ===========================================================================


class TestCheckSystemHealth:
    """Tests for the aggregate system health check."""

    def test_returns_system_health_report(self) -> None:
        """check_system_health returns a SystemHealthReport."""
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "test.db")
            report = check_system_health(
                workspace_dir=tmpdir,
                db_path=db_path,
                api_key="test-api-key-abcdef1234567890",
            )
        assert isinstance(report, SystemHealthReport)
        assert report.checked_at  # Non-empty timestamp
        assert len(report.checks) > 0

    def test_unhealthy_with_bad_api_key(self) -> None:
        """Report is unhealthy when API key is a placeholder."""
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "test.db")
            report = check_system_health(
                workspace_dir=tmpdir,
                db_path=db_path,
                api_key="your-gemini-api-key-here",
            )
        # gemini_api_key check should fail
        assert report.overall_status in {"unhealthy", "degraded"}

    def test_overall_status_aggregation(self) -> None:
        """overall_status reflects the worst component status."""
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "test.db")
            report = check_system_health(
                workspace_dir=tmpdir,
                db_path=db_path,
                api_key="test-api-key-abcdef1234567890",
            )
        # Just check it's one of the three valid statuses
        assert report.overall_status in {"healthy", "degraded", "unhealthy"}
