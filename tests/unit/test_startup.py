"""
tests.unit.test_startup — Unit Tests for src.core.startup
==========================================================
Tests the application bootstrap orchestration using temp directories
and mocked dependencies to avoid real API calls or disk side effects.

Ref: Engineering Plan S1.1 | src.core.startup
"""

from __future__ import annotations

import os
import tempfile
from unittest.mock import MagicMock, patch

import pytest

from src.core.exceptions import ConfigurationError
from src.core.startup import (
    ApplicationContainer,
    _ensure_workspace_directories,
    bootstrap_mcp_server,
    create_session_directory,
)


class TestEnsureWorkspaceDirectories:
    """Tests for _ensure_workspace_directories()."""

    def test_creates_missing_directory(self) -> None:
        """Creates workspace directory if it does not exist."""
        with tempfile.TemporaryDirectory() as tmpdir:
            new_dir = os.path.join(tmpdir, "workspace")
            assert not os.path.exists(new_dir)
            _ensure_workspace_directories(new_dir)
            assert os.path.exists(new_dir)

    def test_existing_directory_is_ok(self) -> None:
        """Does not raise if the directory already exists."""
        with tempfile.TemporaryDirectory() as tmpdir:
            _ensure_workspace_directories(tmpdir)  # Should not raise

    def test_raises_configuration_error_on_permission_denied(self) -> None:
        """Raises ConfigurationError if directory cannot be created (Linux only)."""
        import sys
        if sys.platform == "win32":
            pytest.skip("Permission-denied directory creation not testable on Windows")
        bad_path = "/root/growth-advisor-test-9999"
        if not os.path.exists(bad_path):
            with pytest.raises(ConfigurationError):
                _ensure_workspace_directories(bad_path)


class TestCreateSessionDirectory:
    """Tests for create_session_directory()."""

    def test_creates_session_subdirectory(self) -> None:
        """Creates a session directory under the workspace root."""
        with tempfile.TemporaryDirectory() as tmpdir:
            session_dir = create_session_directory(tmpdir, "session-test-123")
            assert os.path.exists(session_dir)
            assert session_dir == os.path.join(tmpdir, "session-test-123")

    def test_returns_absolute_path(self) -> None:
        """Returns an absolute path string."""
        with tempfile.TemporaryDirectory() as tmpdir:
            session_dir = create_session_directory(tmpdir, "sess-abc")
            assert os.path.isabs(session_dir)

    def test_idempotent_when_dir_exists(self) -> None:
        """Does not raise when called twice for the same session."""
        with tempfile.TemporaryDirectory() as tmpdir:
            create_session_directory(tmpdir, "sess-abc")
            create_session_directory(tmpdir, "sess-abc")  # Should not raise


class TestApplicationContainer:
    """Tests for ApplicationContainer dataclass."""

    def test_container_holds_settings(self) -> None:
        """ApplicationContainer stores the settings instance."""
        mock_settings = MagicMock()
        mock_report = MagicMock()

        container = ApplicationContainer(
            settings=mock_settings,
            health_report=mock_report,
        )
        assert container.settings is mock_settings
        assert container.health_report is mock_report


class TestBootstrapMCPServer:
    """Tests for bootstrap_mcp_server()."""

    def test_returns_settings(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """bootstrap_mcp_server returns a Settings instance."""
        import tempfile
        ws = os.path.join(tempfile.gettempdir(), "ga-mcp-test")
        monkeypatch.setenv("GEMINI_API_KEY", "test-api-key-abcdef1234567890")
        monkeypatch.setenv("WORKSPACE_DIR", ws)

        from src.core.settings import get_settings
        get_settings.cache_clear()

        with patch("src.core.logging.configure_mcp_logging"):
            settings = bootstrap_mcp_server("test-mcp-server")

        from src.core.settings import Settings
        assert isinstance(settings, Settings)
        get_settings.cache_clear()
