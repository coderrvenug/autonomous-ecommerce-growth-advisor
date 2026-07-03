"""
tests.unit.test_settings — Unit Tests for src.core.settings
=============================================================
Tests all Settings field validators, derived properties, and the
get_settings() singleton factory using monkeypatched environment variables.

Uses tempfile.gettempdir() for platform-agnostic workspace paths
(avoids /tmp which is not a valid Windows absolute path).

Coverage targets:
  - All field validators (gemini_api_key, workspace_dir, agent_model_overrides)
  - model_validator (sqlite_db_path default resolution)
  - Derived properties (max_csv_size_bytes, is_production, parsed_model_overrides)
  - get_settings() cache behaviour

Ref: Engineering Plan S1.1 | PROJECT_CONTEXT.md §11 Definition of Done (80% unit test coverage)
"""

from __future__ import annotations

import json
import os
import tempfile

import pytest
from pydantic import ValidationError

from src.core.settings import Settings, get_settings

# Platform-agnostic absolute workspace path for tests
_TMP = tempfile.gettempdir()
_WS = os.path.join(_TMP, "ga-test-workspace")
_WS2 = os.path.join(_TMP, "ga-test-workspace-2")


# ===========================================================================
# Fixtures
# ===========================================================================


@pytest.fixture(autouse=True)
def clear_settings_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    """Clear the lru_cache before and after each test to ensure isolation."""
    monkeypatch.delenv("SQLITE_DB_PATH", raising=False)
    get_settings.cache_clear()
    yield  # type: ignore[misc]
    get_settings.cache_clear()


# ===========================================================================
# Test: Settings construction (happy path)
# ===========================================================================


class TestSettingsConstruction:
    """Tests for valid Settings construction from environment variables."""

    def test_minimal_settings_constructs_successfully(self) -> None:
        """Settings constructs with only GEMINI_API_KEY and WORKSPACE_DIR."""
        settings = Settings(
            gemini_api_key="test-api-key-abcdef1234567890",
            workspace_dir=_WS,
        )
        assert settings.gemini_api_key == "test-api-key-abcdef1234567890"
        assert settings.workspace_dir == _WS

    def test_default_values_are_correct(self) -> None:
        """Default values for optional settings are as specified in the docstring."""
        settings = Settings(
            gemini_api_key="test-api-key-abcdef1234567890",
            workspace_dir=_WS,
        )
        assert settings.log_level == "INFO"
        assert settings.log_format == "text"
        assert settings.max_csv_size_mb == 5
        assert settings.agent_model_overrides == "{}"
        assert settings.env == "development"

    def test_sqlite_db_path_defaults_to_workspace_subpath(self) -> None:
        """sqlite_db_path defaults to <workspace_dir>/advisor.db."""
        settings = Settings(
            gemini_api_key="test-api-key-abcdef1234567890",
            workspace_dir=_WS,
            _env_file=None,
        )
        expected = os.path.join(_WS, "advisor.db")
        assert settings.sqlite_db_path == expected

    def test_sqlite_db_path_explicit_override(self) -> None:
        """An explicitly set SQLITE_DB_PATH is respected."""
        custom_db = os.path.join(_TMP, "custom.db")
        settings = Settings(
            gemini_api_key="test-api-key-abcdef1234567890",
            workspace_dir=_WS,
            sqlite_db_path=custom_db,
            _env_file=None,
        )
        assert settings.sqlite_db_path == custom_db

    def test_settings_is_frozen(self) -> None:
        """Settings instances are immutable (frozen=True)."""
        settings = Settings(
            gemini_api_key="test-api-key-abcdef1234567890",
            workspace_dir=_WS,
        )
        with pytest.raises(Exception):  # ValidationError or TypeError
            settings.log_level = "DEBUG"  # type: ignore[misc]


# ===========================================================================
# Test: Field validators
# ===========================================================================


class TestGeminiApiKeyValidator:
    """Tests for the gemini_api_key field validator."""

    def test_empty_key_raises_validation_error(self) -> None:
        """An empty GEMINI_API_KEY raises ValidationError."""
        with pytest.raises(ValidationError, match="must not be empty"):
            Settings(gemini_api_key="", workspace_dir=_WS)

    def test_whitespace_only_key_raises_validation_error(self) -> None:
        """A whitespace-only GEMINI_API_KEY raises ValidationError."""
        with pytest.raises(ValidationError, match="must not be empty"):
            Settings(gemini_api_key="   ", workspace_dir=_WS)

    @pytest.mark.parametrize("placeholder", [
        "your-gemini-api-key-here",
        "placeholder",
        "changeme",
        "YOUR-GEMINI-API-KEY-HERE",  # Case-insensitive check
    ])
    def test_placeholder_key_raises_validation_error(self, placeholder: str) -> None:
        """Known placeholder values are rejected."""
        with pytest.raises(ValidationError, match="placeholder"):
            Settings(gemini_api_key=placeholder, workspace_dir=_WS)

    def test_valid_key_is_accepted(self) -> None:
        """A realistic-looking API key string is accepted."""
        settings = Settings(
            gemini_api_key="AIzaSyD-test-key-1234567890abcdef",
            workspace_dir=_WS,
        )
        assert settings.gemini_api_key == "AIzaSyD-test-key-1234567890abcdef"

    def test_key_is_stripped_of_whitespace(self) -> None:
        """Leading/trailing whitespace is stripped from the API key."""
        settings = Settings(
            gemini_api_key="  test-api-key-abcdef1234567890  ",
            workspace_dir=_WS,
        )
        assert settings.gemini_api_key == "test-api-key-abcdef1234567890"


class TestWorkspaceDirValidator:
    """Tests for the workspace_dir field validator."""

    def test_relative_path_raises_validation_error(self) -> None:
        """A relative WORKSPACE_DIR raises ValidationError."""
        with pytest.raises(ValidationError, match="absolute path"):
            Settings(
                gemini_api_key="test-api-key-abcdef1234567890",
                workspace_dir="relative/path",
            )

    def test_absolute_path_is_accepted(self) -> None:
        """An absolute WORKSPACE_DIR is accepted."""
        ws = os.path.join(_TMP, "my-workspace")
        settings = Settings(
            gemini_api_key="test-api-key-abcdef1234567890",
            workspace_dir=ws,
        )
        assert settings.workspace_dir == ws


class TestAgentModelOverridesValidator:
    """Tests for the agent_model_overrides field validator."""

    def test_invalid_json_raises_validation_error(self) -> None:
        """Non-JSON AGENT_MODEL_OVERRIDES raises ValidationError."""
        with pytest.raises(ValidationError, match="valid JSON"):
            Settings(
                gemini_api_key="test-api-key-abcdef1234567890",
                workspace_dir=_WS,
                agent_model_overrides="not-json",
            )

    def test_valid_json_object_is_accepted(self) -> None:
        """Valid JSON object string is accepted."""
        overrides = json.dumps({"growth_strategist": "gemini-2.5-pro"})
        settings = Settings(
            gemini_api_key="test-api-key-abcdef1234567890",
            workspace_dir=_WS,
            agent_model_overrides=overrides,
        )
        assert settings.agent_model_overrides == overrides

    def test_empty_json_object_is_accepted(self) -> None:
        """Empty JSON object '{}' is the valid default."""
        settings = Settings(
            gemini_api_key="test-api-key-abcdef1234567890",
            workspace_dir=_WS,
            agent_model_overrides="{}",
        )
        assert settings.agent_model_overrides == "{}"


# ===========================================================================
# Test: Derived properties
# ===========================================================================


class TestDerivedProperties:
    """Tests for Settings computed properties."""

    def test_max_csv_size_bytes(self) -> None:
        """max_csv_size_bytes correctly converts MB to bytes."""
        settings = Settings(
            gemini_api_key="test-api-key-abcdef1234567890",
            workspace_dir=_WS,
            max_csv_size_mb=5,
        )
        assert settings.max_csv_size_bytes == 5 * 1024 * 1024

    def test_max_csv_size_bytes_custom(self) -> None:
        """Custom max_csv_size_mb is correctly converted."""
        settings = Settings(
            gemini_api_key="test-api-key-abcdef1234567890",
            workspace_dir=_WS,
            max_csv_size_mb=10,
        )
        assert settings.max_csv_size_bytes == 10 * 1024 * 1024

    def test_is_production_false_for_development(self) -> None:
        """is_production returns False for env='development'."""
        settings = Settings(
            gemini_api_key="test-api-key-abcdef1234567890",
            workspace_dir=_WS,
            env="development",
        )
        assert settings.is_production is False

    def test_is_production_true_for_production(self) -> None:
        """is_production returns True for env='production'."""
        settings = Settings(
            gemini_api_key="test-api-key-abcdef1234567890",
            workspace_dir=_WS,
            env="production",
        )
        assert settings.is_production is True

    def test_parsed_model_overrides_empty(self) -> None:
        """parsed_model_overrides returns empty dict for '{}'."""
        settings = Settings(
            gemini_api_key="test-api-key-abcdef1234567890",
            workspace_dir=_WS,
        )
        assert settings.parsed_model_overrides == {}

    def test_parsed_model_overrides_with_value(self) -> None:
        """parsed_model_overrides correctly parses a valid JSON override."""
        overrides = {"growth_strategist": "gemini-2.5-pro"}
        settings = Settings(
            gemini_api_key="test-api-key-abcdef1234567890",
            workspace_dir=_WS,
            agent_model_overrides=json.dumps(overrides),
        )
        assert settings.parsed_model_overrides == overrides


# ===========================================================================
# Test: get_settings() factory
# ===========================================================================


class TestGetSettingsSingleton:
    """Tests for the get_settings() lru_cache singleton factory."""

    def test_get_settings_returns_settings_instance(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """get_settings() returns a Settings instance."""
        monkeypatch.setenv("GEMINI_API_KEY", "test-api-key-abcdef1234567890")
        monkeypatch.setenv("WORKSPACE_DIR", _WS)
        settings = get_settings()
        assert isinstance(settings, Settings)

    def test_get_settings_returns_same_instance(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """get_settings() returns the same cached instance on repeated calls."""
        monkeypatch.setenv("GEMINI_API_KEY", "test-api-key-abcdef1234567890")
        monkeypatch.setenv("WORKSPACE_DIR", _WS)
        s1 = get_settings()
        s2 = get_settings()
        assert s1 is s2

    def test_cache_clear_forces_reconstruction(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """After cache_clear(), get_settings() re-constructs from env vars."""
        monkeypatch.setenv("GEMINI_API_KEY", "test-api-key-abcdef1234567890")
        monkeypatch.setenv("WORKSPACE_DIR", _WS)
        s1 = get_settings()
        assert s1.workspace_dir == _WS

        get_settings.cache_clear()
        monkeypatch.setenv("WORKSPACE_DIR", _WS2)
        s2 = get_settings()
        assert s2.workspace_dir == _WS2
        assert s1 is not s2
