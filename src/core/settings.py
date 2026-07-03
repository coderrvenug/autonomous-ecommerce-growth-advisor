"""
src.core.settings — Application Settings via Pydantic Settings
===============================================================
Single source of truth for all runtime configuration. Reads from environment
variables (and an optional .env file) with full validation at startup.

All settings are immutable after construction (frozen=True). Call
get_settings() anywhere in the application to obtain the singleton instance.

Environment variables (defined in .env.example):
  GEMINI_API_KEY   — Required. Gemini API key.
  WORKSPACE_DIR    — Optional. Defaults to /tmp/growth-advisor.
  SQLITE_DB_PATH   — Optional. Defaults to /tmp/growth-advisor/advisor.db.
  LOG_LEVEL        — Optional. Defaults to INFO.
  LOG_FORMAT       — Optional. 'json' or 'text'. Defaults to 'text'.
  MAX_CSV_SIZE_MB  — Optional. Defaults to 5 (5 MB per file).
  AGENT_MODEL_OVERRIDES — Optional. JSON string of agent_id→model_id overrides.
  ENV              — Optional. 'development', 'production'. Defaults to 'development'.

Ref: PROJECT_CONTEXT.md §8 Coding Standards
     IMPLEMENTATION_PLAN.md §11.2 Environment Variables
     Engineering Plan S1.1 (pyproject.toml, .env.example)
"""

from __future__ import annotations

import json
import os
from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    Immutable application settings loaded from environment variables.

    Usage:
        settings = get_settings()
        print(settings.gemini_api_key)

    All fields are validated at construction time. A missing GEMINI_API_KEY
    raises a ValidationError immediately at startup — fail fast, fail clearly.

    Ref: ADR-003 (LLM Strategy) | IMPLEMENTATION_PLAN.md §11.2
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        frozen=True,          # Settings are immutable after construction
        extra="ignore",       # Silently ignore unknown env vars
    )

    # -------------------------------------------------------------------------
    # Required settings
    # -------------------------------------------------------------------------
    gemini_api_key: str = Field(
        description=(
            "Gemini API key for all LLM calls. "
            "Obtain from https://aistudio.google.com/ "
            "Ref: ADR-003"
        ),
    )

    # -------------------------------------------------------------------------
    # Runtime path settings
    # -------------------------------------------------------------------------
    workspace_dir: str = Field(
        default="/tmp/growth-advisor",
        description=(
            "Root directory for session-keyed CSV upload workspaces. "
            "Session subdirectories are created as: <workspace_dir>/<session_id>/ "
            "Ref: PROJECT_CONTEXT.md §6.1 Filesystem MCP"
        ),
    )

    sqlite_db_path: str = Field(
        default="",  # Resolved in model_validator below
        description=(
            "Absolute path to the SQLite database file. "
            "Defaults to <workspace_dir>/advisor.db "
            "Ref: ADR-004"
        ),
    )

    # -------------------------------------------------------------------------
    # Logging settings
    # -------------------------------------------------------------------------
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = Field(
        default="INFO",
        description="Python logging level for the main application process.",
    )

    log_format: Literal["text", "json"] = Field(
        default="text",
        description=(
            "'text' for human-readable development output. "
            "'json' for structured production logging."
        ),
    )

    # -------------------------------------------------------------------------
    # CSV upload settings
    # -------------------------------------------------------------------------
    max_csv_size_mb: int = Field(
        default=5,
        ge=1,
        le=50,
        description=(
            "Maximum allowed CSV file size in megabytes. "
            "Ref: PROJECT_CONTEXT.md §7 Security Principles (Input Validation)"
        ),
    )

    # -------------------------------------------------------------------------
    # LLM / Model settings
    # -------------------------------------------------------------------------
    agent_model_overrides: str = Field(
        default="{}",
        description=(
            "JSON string mapping agent_id → model_id for per-agent model overrides. "
            "Example: '{\"growth_strategist\": \"gemini-2.5-pro\"}' "
            "Ref: ADR-003 Decision §3 (Agent-Model Configuration Decoupling)"
        ),
    )

    # -------------------------------------------------------------------------
    # Environment
    # -------------------------------------------------------------------------
    env: Literal["development", "production"] = Field(
        default="development",
        description="Deployment environment. Controls debug verbosity and safety checks.",
    )

    # -------------------------------------------------------------------------
    # Derived properties (computed, not env vars)
    # -------------------------------------------------------------------------
    @property
    def max_csv_size_bytes(self) -> int:
        """Maximum CSV file size in bytes (converted from max_csv_size_mb)."""
        return self.max_csv_size_mb * 1024 * 1024

    @property
    def is_production(self) -> bool:
        """True when running in the production environment."""
        return self.env == "production"

    @property
    def parsed_model_overrides(self) -> dict[str, str]:
        """
        Parse agent_model_overrides JSON string into a typed dict.

        Returns an empty dict if the JSON is invalid (with a logged warning).
        """
        try:
            result = json.loads(self.agent_model_overrides)
            if isinstance(result, dict):
                return {str(k): str(v) for k, v in result.items()}
            return {}
        except json.JSONDecodeError:
            return {}

    # -------------------------------------------------------------------------
    # Validators
    # -------------------------------------------------------------------------
    @field_validator("gemini_api_key")
    @classmethod
    def gemini_api_key_must_not_be_empty(cls, v: str) -> str:
        """Reject empty or placeholder API keys at startup."""
        v = v.strip()
        if not v:
            raise ValueError(
                "GEMINI_API_KEY must not be empty. "
                "Set it in your .env file or as an environment variable."
            )
        if v.lower() in {"your-gemini-api-key-here", "placeholder", "changeme"}:
            raise ValueError(
                f"GEMINI_API_KEY appears to be a placeholder value: '{v}'. "
                "Replace it with a real API key from https://aistudio.google.com/"
            )
        return v

    @field_validator("workspace_dir")
    @classmethod
    def workspace_dir_must_be_absolute(cls, v: str) -> str:
        """Ensure workspace_dir is an absolute path to prevent ambiguity."""
        v = v.strip()
        if not os.path.isabs(v):
            raise ValueError(
                f"WORKSPACE_DIR must be an absolute path. Got: '{v}'"
            )
        return v

    @field_validator("agent_model_overrides")
    @classmethod
    def agent_model_overrides_must_be_valid_json(cls, v: str) -> str:
        """Validate that AGENT_MODEL_OVERRIDES is parseable JSON."""
        try:
            json.loads(v)
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"AGENT_MODEL_OVERRIDES must be a valid JSON string. Error: {exc}"
            ) from exc
        return v

    @model_validator(mode="after")
    def resolve_sqlite_db_path(self) -> "Settings":
        """
        Default sqlite_db_path to <workspace_dir>/advisor.db when not set.

        This runs after all field validators, allowing us to derive the DB path
        from the validated workspace_dir.
        """
        if not self.sqlite_db_path:
            # Use object.__setattr__ because the model is frozen
            object.__setattr__(
                self,
                "sqlite_db_path",
                os.path.join(self.workspace_dir, "advisor.db"),
            )
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """
    Return the application settings singleton.

    Uses lru_cache(maxsize=1) so Settings is constructed exactly once per
    process lifetime. The instance is validated at first call — any
    misconfiguration raises a ValidationError immediately.

    Usage:
        from src.core.settings import get_settings
        settings = get_settings()

    In tests, call get_settings.cache_clear() before overriding env vars
    to force re-construction with test values.

    Returns:
        The validated, immutable Settings instance.
    """
    return Settings()  # type: ignore[call-arg]  # pydantic-settings reads env vars
