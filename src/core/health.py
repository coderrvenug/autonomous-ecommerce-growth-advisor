"""
src.core.health — Health Check Functions
=========================================
Provides synchronous health check functions for:
  1. Docker HEALTHCHECK directive (HTTP probe via Streamlit's _stcore/health)
  2. Application startup self-check (verify MCP daemons, workspace, DB)
  3. Streamlit UI sidebar status (live component status display)

Health status values:
  'healthy'   — Component is fully operational
  'degraded'  — Component is running but with reduced capacity
  'unhealthy' — Component has failed and requires intervention

Each check returns a HealthCheckResult Pydantic model for structured reporting.

Ref: IMPLEMENTATION_PLAN.md §11.3 Health Checks
     Engineering Plan S8.1 (Dockerfile HEALTHCHECK)
"""

from __future__ import annotations

import logging
import os
import sqlite3
import time
from typing import Any

from pydantic import BaseModel, Field

from src.core.constants import (
    HEALTH_STATUS_DEGRADED,
    HEALTH_STATUS_HEALTHY,
    HEALTH_STATUS_UNHEALTHY,
    SQLITE_BUSY_TIMEOUT_MS,
)

logger = logging.getLogger(__name__)


# ===========================================================================
# Health Check Result Model
# ===========================================================================


class HealthCheckResult(BaseModel):
    """
    Structured result from a single component health check.

    Used by the startup validator and the Streamlit status dashboard.
    """

    component: str = Field(description="Name of the component being checked.")
    status: str = Field(
        description=f"One of: '{HEALTH_STATUS_HEALTHY}', '{HEALTH_STATUS_DEGRADED}', '{HEALTH_STATUS_UNHEALTHY}'."
    )
    latency_ms: float = Field(
        default=0.0,
        description="Time taken to complete the health check in milliseconds.",
    )
    detail: str = Field(
        default="",
        description="Human-readable description of the check result or failure reason.",
    )
    metadata: dict[str, Any] = Field(
        default_factory=dict,
        description="Optional additional diagnostic metadata.",
    )

    @property
    def is_healthy(self) -> bool:
        """True if status is 'healthy'."""
        return self.status == HEALTH_STATUS_HEALTHY

    @property
    def is_unhealthy(self) -> bool:
        """True if status is 'unhealthy'."""
        return self.status == HEALTH_STATUS_UNHEALTHY


class SystemHealthReport(BaseModel):
    """
    Aggregated health report for all system components.

    Returned by check_system_health() at startup and on demand.
    """

    overall_status: str = Field(
        description="Worst status across all components ('healthy', 'degraded', 'unhealthy')."
    )
    checks: list[HealthCheckResult] = Field(
        default_factory=list,
        description="Individual check results for each component.",
    )
    checked_at: str = Field(
        description="ISO 8601 timestamp when the health check was performed."
    )

    @property
    def is_healthy(self) -> bool:
        """True if all components are healthy."""
        return self.overall_status == HEALTH_STATUS_HEALTHY

    @property
    def failed_components(self) -> list[str]:
        """Names of components that are unhealthy."""
        return [c.component for c in self.checks if c.is_unhealthy]


# ===========================================================================
# Individual component checks
# ===========================================================================


def check_workspace_directory(workspace_dir: str) -> HealthCheckResult:
    """
    Verify the workspace directory exists and is writable.

    Creates the directory if it does not exist (expected at first startup).

    Args:
        workspace_dir: Absolute path to the sandboxed workspace root.

    Returns:
        HealthCheckResult with status indicating workspace availability.
    """
    start = time.monotonic()
    try:
        os.makedirs(workspace_dir, exist_ok=True)
        # Write-test: create and immediately delete a probe file
        probe_path = os.path.join(workspace_dir, ".health_probe")
        with open(probe_path, "w") as f:
            f.write("ok")
        os.remove(probe_path)

        latency = (time.monotonic() - start) * 1000
        logger.debug("Workspace health check passed. dir=%s", workspace_dir)
        return HealthCheckResult(
            component="workspace_directory",
            status=HEALTH_STATUS_HEALTHY,
            latency_ms=round(latency, 2),
            detail=f"Directory exists and is writable: {workspace_dir}",
            metadata={"path": workspace_dir},
        )
    except OSError as exc:
        latency = (time.monotonic() - start) * 1000
        logger.error("Workspace health check failed: %s", exc)
        return HealthCheckResult(
            component="workspace_directory",
            status=HEALTH_STATUS_UNHEALTHY,
            latency_ms=round(latency, 2),
            detail=f"Workspace not accessible: {exc}",
            metadata={"path": workspace_dir, "error": str(exc)},
        )


def check_sqlite_database(db_path: str) -> HealthCheckResult:
    """
    Verify the SQLite database file is accessible and the schema is initialised.

    Opens a direct sqlite3 connection (this is the health checker, not a
    business agent — direct sqlite3 access is permitted here).

    Args:
        db_path: Absolute path to the SQLite database file.

    Returns:
        HealthCheckResult with schema validation status.
    """
    start = time.monotonic()
    try:
        conn = sqlite3.connect(db_path, timeout=SQLITE_BUSY_TIMEOUT_MS / 1000)
        cursor = conn.cursor()

        # Check all required tables exist
        cursor.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        )
        existing_tables = {row[0] for row in cursor.fetchall()}
        required_tables = {"analysis_runs", "recommendations", "executive_briefings"}
        missing = required_tables - existing_tables

        conn.close()
        latency = (time.monotonic() - start) * 1000

        if missing:
            return HealthCheckResult(
                component="sqlite_database",
                status=HEALTH_STATUS_DEGRADED,
                latency_ms=round(latency, 2),
                detail=f"Database accessible but schema not initialised. Missing tables: {missing}",
                metadata={"db_path": db_path, "missing_tables": list(missing)},
            )

        logger.debug("SQLite health check passed. db=%s", db_path)
        return HealthCheckResult(
            component="sqlite_database",
            status=HEALTH_STATUS_HEALTHY,
            latency_ms=round(latency, 2),
            detail=f"Database accessible with complete schema: {db_path}",
            metadata={"db_path": db_path, "tables": list(existing_tables)},
        )

    except sqlite3.Error as exc:
        latency = (time.monotonic() - start) * 1000
        logger.error("SQLite health check failed: %s", exc)
        return HealthCheckResult(
            component="sqlite_database",
            status=HEALTH_STATUS_UNHEALTHY,
            latency_ms=round(latency, 2),
            detail=f"Database not accessible: {exc}",
            metadata={"db_path": db_path, "error": str(exc)},
        )


def check_gemini_api_key(api_key: str) -> HealthCheckResult:
    """
    Verify the Gemini API key is present and not a placeholder.

    This is a structural check only — it does NOT make an actual API call
    to avoid consuming quota during health checks.

    Args:
        api_key: The GEMINI_API_KEY value from settings.

    Returns:
        HealthCheckResult indicating key presence.
    """
    start = time.monotonic()
    placeholder_values = {"your-gemini-api-key-here", "placeholder", "changeme", ""}

    if not api_key or api_key.strip().lower() in placeholder_values:
        latency = (time.monotonic() - start) * 1000
        return HealthCheckResult(
            component="gemini_api_key",
            status=HEALTH_STATUS_UNHEALTHY,
            latency_ms=round(latency, 2),
            detail="GEMINI_API_KEY is missing or is a placeholder value.",
        )

    latency = (time.monotonic() - start) * 1000
    # Mask the key — only show first 8 chars
    masked = api_key[:8] + "..." + api_key[-4:] if len(api_key) > 12 else "***"
    return HealthCheckResult(
        component="gemini_api_key",
        status=HEALTH_STATUS_HEALTHY,
        latency_ms=round(latency, 2),
        detail=f"API key present: {masked}",
    )


def check_environment_variables(required_vars: list[str]) -> HealthCheckResult:
    """
    Verify that all required environment variables are set.

    Args:
        required_vars: List of env var names that must be non-empty.

    Returns:
        HealthCheckResult listing any missing variables.
    """
    start = time.monotonic()
    missing = [v for v in required_vars if not os.environ.get(v, "").strip()]
    latency = (time.monotonic() - start) * 1000

    if missing:
        return HealthCheckResult(
            component="environment_variables",
            status=HEALTH_STATUS_UNHEALTHY,
            latency_ms=round(latency, 2),
            detail=f"Missing required environment variables: {missing}",
            metadata={"missing": missing},
        )

    return HealthCheckResult(
        component="environment_variables",
        status=HEALTH_STATUS_HEALTHY,
        latency_ms=round(latency, 2),
        detail=f"All {len(required_vars)} required environment variables are set.",
    )


# ===========================================================================
# Aggregate system health check
# ===========================================================================


def check_system_health(
    workspace_dir: str,
    db_path: str,
    api_key: str,
) -> SystemHealthReport:
    """
    Run all component health checks and return an aggregated SystemHealthReport.

    This is called at application startup and can be exposed as a Streamlit
    status page. It does NOT make any LLM API calls.

    Args:
        workspace_dir: Absolute path to the workspace root directory.
        db_path: Absolute path to the SQLite database file.
        api_key: Gemini API key from settings.

    Returns:
        SystemHealthReport with per-component results and overall status.
    """
    from datetime import datetime, timezone

    logger.info("Running system health checks...")

    checks: list[HealthCheckResult] = [
        check_environment_variables(["GEMINI_API_KEY"]),
        check_gemini_api_key(api_key),
        check_workspace_directory(workspace_dir),
        check_sqlite_database(db_path),
    ]

    # Determine overall status (worst-case aggregation)
    statuses = {c.status for c in checks}
    if HEALTH_STATUS_UNHEALTHY in statuses:
        overall = HEALTH_STATUS_UNHEALTHY
    elif HEALTH_STATUS_DEGRADED in statuses:
        overall = HEALTH_STATUS_DEGRADED
    else:
        overall = HEALTH_STATUS_HEALTHY

    report = SystemHealthReport(
        overall_status=overall,
        checks=checks,
        checked_at=datetime.now(tz=timezone.utc).isoformat(),
    )

    logger.info(
        "System health check complete. overall=%s failed=%s",
        overall,
        report.failed_components,
    )
    return report
