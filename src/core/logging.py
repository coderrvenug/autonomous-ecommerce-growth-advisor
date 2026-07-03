"""
src.core.logging — Structured Logging Configuration
=====================================================
Configures the Python logging subsystem for the Growth Advisor application.
Supports two output formats:

  'text'  — Human-readable for local development:
              2026-06-30 00:00:00 INFO     src.workflow [run=abc123] Message

  'json'  — Structured JSON for production/observability:
              {"timestamp": "...", "level": "INFO", "logger": "src.workflow",
               "run_id": "abc123", "agent": "search_insights", "message": "..."}

CRITICAL: MCP server processes (filesystem_server.py, sqlite_server.py) call
_setup_mcp_logging() which routes ALL output to stderr. Their stdout must
remain exclusively for JSON-RPC payloads.
Ref: IMPLEMENTATION_PLAN.md §13 Risk (stdio stream collisions)

Usage:
    # Application startup
    from src.core.logging import configure_logging
    configure_logging(level="INFO", fmt="text")

    # Structured context injection (per-request)
    from src.core.logging import get_logger, RunContext
    logger = get_logger(__name__)
    with RunContext(run_id="abc123", agent_id="search_insights"):
        logger.info("Analysis started")  # Includes run_id + agent_id automatically

Ref: PROJECT_CONTEXT.md §8 Logging (structured format, Run ID, Agent Name, etc.)
"""

from __future__ import annotations

import contextvars
import json
import logging
import sys
from datetime import datetime, timezone
from typing import Any, MutableMapping

# ---------------------------------------------------------------------------
# Context variables — injected into every log record within their scope
# ---------------------------------------------------------------------------
_run_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("run_id", default="")
_session_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("session_id", default="")
_agent_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("agent_id", default="")
_node_var: contextvars.ContextVar[str] = contextvars.ContextVar("node", default="")


# ===========================================================================
# Log record filter — injects context vars into every record
# ===========================================================================


class _ContextFilter(logging.Filter):
    """
    Injects run_id, session_id, agent_id, and node into every log record.

    This filter is attached to the root logger so that any logger in the
    application automatically includes workflow trace fields.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        record.run_id = _run_id_var.get()  # type: ignore[attr-defined]
        record.session_id = _session_id_var.get()  # type: ignore[attr-defined]
        record.agent_id = _agent_id_var.get()  # type: ignore[attr-defined]
        record.node = _node_var.get()  # type: ignore[attr-defined]
        return True


# ===========================================================================
# Formatters
# ===========================================================================


class _TextFormatter(logging.Formatter):
    """
    Human-readable log formatter for development output.

    Format: TIMESTAMP  LEVEL     LOGGER            [ctx=...] MESSAGE
    """

    _FMT = (
        "%(asctime)s  %(levelname)-8s %(name)-35s "
        "[run=%(run_id)s agent=%(agent_id)s node=%(node)s] %(message)s"
    )
    _DATEFMT = "%Y-%m-%d %H:%M:%S"

    def __init__(self) -> None:
        super().__init__(fmt=self._FMT, datefmt=self._DATEFMT)


class _JSONFormatter(logging.Formatter):
    """
    Structured JSON log formatter for production and observability pipelines.

    Each log line is a single JSON object on stdout/stderr.
    """

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "run_id": getattr(record, "run_id", ""),
            "session_id": getattr(record, "session_id", ""),
            "agent_id": getattr(record, "agent_id", ""),
            "node": getattr(record, "node", ""),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


# ===========================================================================
# Public configuration entry points
# ===========================================================================


def configure_logging(
    level: str = "INFO",
    fmt: str = "text",
    stream: Any = sys.stdout,
) -> None:
    """
    Configure the root logger for the main application process.

    Call once at application startup before any other imports that use logging.

    Args:
        level: Logging level string ('DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL').
        fmt:   Output format. 'text' for human-readable, 'json' for structured.
        stream: Output stream. Defaults to sys.stdout.

    Example:
        from src.core.logging import configure_logging
        configure_logging(level="DEBUG", fmt="text")
    """
    root_logger = logging.getLogger()
    root_logger.setLevel(getattr(logging, level.upper(), logging.INFO))

    # Remove any existing handlers to avoid duplicate output
    root_logger.handlers.clear()

    handler = logging.StreamHandler(stream)
    handler.setLevel(getattr(logging, level.upper(), logging.INFO))

    if fmt == "json":
        handler.setFormatter(_JSONFormatter())
    else:
        handler.setFormatter(_TextFormatter())

    root_logger.addHandler(handler)
    root_logger.addFilter(_ContextFilter())

    # Silence noisy third-party libraries
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("google.auth").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)

    logging.getLogger(__name__).info(
        "Logging configured. level=%s format=%s", level, fmt
    )


def configure_mcp_logging(server_name: str, level: str = "INFO") -> None:
    """
    Configure logging for an MCP server process.

    CRITICAL: Routes ALL output to stderr. stdout must remain clean for
    JSON-RPC payloads.

    Args:
        server_name: Human-readable server name for log prefix (e.g., 'filesystem-mcp').
        level: Logging level string.

    Ref: IMPLEMENTATION_PLAN.md §13 Risk (stdio stream collisions)
    """
    root_logger = logging.getLogger()
    root_logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    root_logger.handlers.clear()

    # stderr ONLY — stdout is reserved for JSON-RPC
    handler = logging.StreamHandler(sys.stderr)
    handler.setLevel(getattr(logging, level.upper(), logging.INFO))
    handler.setFormatter(
        logging.Formatter(
            fmt=f"%(asctime)s [{server_name}] %(levelname)s %(name)s: %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
    )
    root_logger.addHandler(handler)


def get_logger(name: str) -> logging.Logger:
    """
    Return a named logger. Convenience wrapper for logging.getLogger().

    Args:
        name: Logger name (typically __name__).

    Returns:
        logging.Logger instance.
    """
    return logging.getLogger(name)


# ===========================================================================
# Context manager for structured trace injection
# ===========================================================================


class RunContext:
    """
    Context manager that injects run/agent/node identifiers into all log
    records emitted within its scope.

    Usage:
        with RunContext(run_id="abc123", agent_id="search_insights", node="3"):
            logger.info("Starting analysis")  # log includes run_id, agent_id, node

    Supports nesting — inner contexts override outer values within their scope.

    Ref: PROJECT_CONTEXT.md §8 Logging (Run ID, Agent Name, State Node, Timestamp)
    """

    def __init__(
        self,
        run_id: str = "",
        session_id: str = "",
        agent_id: str = "",
        node: str = "",
    ) -> None:
        self._run_id = run_id
        self._session_id = session_id
        self._agent_id = agent_id
        self._node = node
        self._tokens: list[contextvars.Token[str]] = []

    def __enter__(self) -> "RunContext":
        self._tokens = [
            _run_id_var.set(self._run_id),
            _session_id_var.set(self._session_id),
            _agent_id_var.set(self._agent_id),
            _node_var.set(self._node),
        ]
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: object,
    ) -> None:
        for token in reversed(self._tokens):
            token.var.reset(token)


class _ContextAdapter(logging.LoggerAdapter[logging.Logger]):
    """
    LoggerAdapter that merges extra context into every log record.

    Not required when using RunContext, but available for callers that prefer
    the adapter pattern over context managers.
    """

    def process(
        self, msg: str, kwargs: MutableMapping[str, Any]
    ) -> tuple[str, MutableMapping[str, Any]]:
        extra = kwargs.get("extra", {})
        extra.update(self.extra)  # type: ignore[arg-type]
        kwargs["extra"] = extra
        return msg, kwargs
