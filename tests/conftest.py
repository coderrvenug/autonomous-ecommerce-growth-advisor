"""
tests/conftest.py — Shared pytest Fixtures
============================================
Provides fixtures available to all tests in the test suite.

Ref: PROJECT_CONTEXT.md §8 Testing
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Generator

import pytest

from src.core.settings import get_settings


@pytest.fixture(autouse=False)
def clear_settings_cache() -> Generator[None, None, None]:
    """Clear the Settings lru_cache before and after a test."""
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def temp_workspace() -> Generator[str, None, None]:
    """Provide a temporary workspace directory, cleaned up after the test."""
    with tempfile.TemporaryDirectory(prefix="growth-advisor-test-") as tmpdir:
        yield tmpdir


@pytest.fixture
def temp_db_path(temp_workspace: str) -> str:
    """Provide a temporary SQLite database path within the temp workspace."""
    return os.path.join(temp_workspace, "test.db")


@pytest.fixture
def minimal_settings_env(
    monkeypatch: pytest.MonkeyPatch,
    temp_workspace: str,
) -> None:
    """
    Set the minimum environment variables for a valid Settings instance.
    Clears the settings cache before and after.
    """
    get_settings.cache_clear()
    monkeypatch.setenv("GEMINI_API_KEY", "test-api-key-abcdef1234567890")
    monkeypatch.setenv("WORKSPACE_DIR", temp_workspace)
    monkeypatch.delenv("AGENT_MODEL_OVERRIDES", raising=False)
    monkeypatch.delenv("ENV", raising=False)
    yield  # type: ignore[misc]
    get_settings.cache_clear()
