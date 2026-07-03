"""
src.core.startup — Application Startup Orchestration
=====================================================
Centralises all application initialisation steps that must complete before
the Streamlit UI or workflow can process requests:

  1. Load and validate Settings (fail fast on bad config)
  2. Configure structured logging
  3. Create workspace directory hierarchy
  4. Run system health checks
  5. Construct and return the dependency container

The ApplicationContainer is the single object passed into the Streamlit app
and workflow. It holds all constructed dependencies and eliminates hidden
global state.

Usage:
    container = bootstrap_application()
    # container.settings, container.model_provider, etc. are all ready to use

Ref: PROJECT_CONTEXT.md §8 Coding Standards
     IMPLEMENTATION_PLAN.md §11.1 Docker Configuration
     Engineering Plan S4.1 (ModelProvider), S1.1 (configs)
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from src.core.exceptions import ConfigurationError
from src.core.health import SystemHealthReport, check_system_health
from src.core.logging import RunContext, configure_logging, get_logger
from src.core.settings import Settings, get_settings

logger = get_logger(__name__)


# ===========================================================================
# Dependency Container (replaces hidden global state)
# ===========================================================================


@dataclass
class ApplicationContainer:
    """
    Immutable dependency container holding all initialised application objects.

    Constructed once at startup by bootstrap_application() and passed into
    the Streamlit session state and workflow runner.

    Using a dataclass rather than a module-level singleton avoids hidden state
    and makes dependencies explicit and testable.

    Attributes:
        settings:       Validated application settings.
        health_report:  System health status from startup checks.
        model_provider: Configured ModelProvider for LLM access.
    """

    settings: Settings
    health_report: SystemHealthReport
    model_provider: object = field(default_factory=object)  # ModelProvider (avoid circular)


# ===========================================================================
# Workspace initialisation
# ===========================================================================


def _ensure_workspace_directories(workspace_dir: str) -> None:
    """
    Create the workspace root directory if it does not exist.

    Also pre-creates the directory with correct permissions so that the
    Filesystem MCP daemon can write session subdirectories immediately.

    Args:
        workspace_dir: Absolute path from Settings.workspace_dir.

    Raises:
        ConfigurationError: If the directory cannot be created.
    """
    try:
        os.makedirs(workspace_dir, exist_ok=True)
        logger.info("Workspace directory ready: %s", workspace_dir)
    except OSError as exc:
        raise ConfigurationError(
            f"Cannot create workspace directory '{workspace_dir}': {exc}",
            context={"workspace_dir": workspace_dir, "error": str(exc)},
        ) from exc


def create_session_directory(workspace_dir: str, session_id: str) -> str:
    """
    Create a session-scoped subdirectory within the workspace root.

    Called by the Streamlit UI when a new analysis session begins.
    Session directories are isolated to prevent concurrent users from
    overwriting each other's uploaded files.

    Args:
        workspace_dir: Absolute path to the workspace root.
        session_id:    UUID string for the current Streamlit session.

    Returns:
        Absolute path to the created session directory.

    Raises:
        ConfigurationError: If the directory cannot be created.

    Ref: IMPLEMENTATION_PLAN.md §13 Risk (concurrent Streamlit users)
         PROJECT_CONTEXT.md §6.1 (/tmp/growth-advisor/<session-id>/)
    """
    session_dir = os.path.join(workspace_dir, session_id)
    try:
        os.makedirs(session_dir, exist_ok=True)
        logger.debug("Session directory created: %s", session_dir)
        return session_dir
    except OSError as exc:
        raise ConfigurationError(
            f"Cannot create session directory '{session_dir}': {exc}",
            context={"session_dir": session_dir, "error": str(exc)},
        ) from exc


# ===========================================================================
# ModelProvider construction (deferred import to avoid circular deps)
# ===========================================================================


def _build_model_provider(settings: Settings) -> object:
    """
    Construct and return a configured ModelProvider instance.

    Deferred import prevents circular imports between core and config layers.

    Args:
        settings: Validated application settings.

    Returns:
        Configured ModelProvider instance.
    """
    from src.config.model_provider import ModelProvider

    return ModelProvider(
        api_key=settings.gemini_api_key,
        config_overrides=settings.parsed_model_overrides,
    )


# ===========================================================================
# Main bootstrap entry point
# ===========================================================================


def bootstrap_application() -> ApplicationContainer:
    """
    Perform all startup initialisation steps and return a ready ApplicationContainer.

    Steps:
      1. Load Settings (validates env vars — raises ValidationError on failure)
      2. Configure structured logging
      3. Create workspace directory
      4. Run system health checks
      5. Construct ModelProvider
      6. Return ApplicationContainer

    Raises:
        ConfigurationError: If a required configuration is invalid.
        ValidationError:    If Settings validation fails (missing env vars etc.)

    Returns:
        ApplicationContainer with all dependencies ready to use.

    Usage:
        container = bootstrap_application()
        # Then pass container into Streamlit session state or CLI runner
    """
    # Step 1: Load and validate settings
    settings = get_settings()

    # Step 2: Configure logging (must be before any other log calls)
    configure_logging(level=settings.log_level, fmt=settings.log_format)

    with RunContext():
        logger.info(
            "Growth Advisor starting. env=%s workspace=%s",
            settings.env,
            settings.workspace_dir,
        )

        # Step 3: Workspace directory
        _ensure_workspace_directories(settings.workspace_dir)

        # Step 4: Health checks
        health_report = check_system_health(
            workspace_dir=settings.workspace_dir,
            db_path=settings.sqlite_db_path,
            api_key=settings.gemini_api_key,
        )

        if not health_report.is_healthy:
            failed = health_report.failed_components
            logger.error("Startup health checks failed: %s", failed)
            # In production, raise hard. In development, warn and continue.
            if settings.is_production:
                raise ConfigurationError(
                    f"Startup health checks failed for components: {failed}. "
                    "Fix configuration before running in production.",
                    context={"failed_components": failed},
                )
            logger.warning(
                "Health check failures detected in development mode. "
                "Continuing — some features may not work correctly."
            )

        # Step 5: ModelProvider
        model_provider = _build_model_provider(settings)

        # Step 6: Assemble container
        container = ApplicationContainer(
            settings=settings,
            health_report=health_report,
            model_provider=model_provider,
        )

        logger.info(
            "Application bootstrap complete. health=%s",
            health_report.overall_status,
        )
        return container


def bootstrap_mcp_server(server_name: str) -> Settings:
    """
    Minimal startup for MCP server processes.

    MCP servers only need settings and logging — they do not run health checks
    or construct ModelProviders.

    Args:
        server_name: Human-readable server name for logging prefix.

    Returns:
        Validated Settings instance.
    """
    from src.core.logging import configure_mcp_logging

    # MCP servers MUST log to stderr — stdout is for JSON-RPC
    configure_mcp_logging(server_name=server_name)
    settings = get_settings()
    logger.info("%s started. workspace=%s", server_name, settings.workspace_dir)
    return settings
