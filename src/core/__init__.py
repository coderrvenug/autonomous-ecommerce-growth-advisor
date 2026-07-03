"""
src.core — Core Infrastructure Layer
======================================
Provides the foundational cross-cutting concerns consumed by every layer
of the Growth Advisor system.

Modules:
  settings     — Pydantic Settings with env-var loading and validation
  logging      — Structured logging configuration with run-ID injection
  constants    — System-wide literals (file schemas, limits, paths)
  exceptions   — Typed exception hierarchy for all failure modes
  types        — Domain-specific type aliases for clear signatures
  health       — Health check functions for startup and Docker HEALTHCHECK
  startup      — Application startup orchestration (directory init, wiring)

Import convention:
  from src.core.settings import get_settings
  from src.core.exceptions import SecurityViolationError
  from src.core.logging import configure_logging

Ref: PROJECT_CONTEXT.md §8 Coding Standards
     Engineering Plan M1 (S1.1, S1.2)
"""

# NOTE: To avoid import-time side effects (env-var reading, file I/O),
# this __init__.py deliberately does NOT re-export from submodules.
# Import directly from the submodule instead:
#   from src.core.settings import get_settings
#   from src.core.exceptions import GrowthAdvisorError
#   from src.core.constants import CSV_MAX_FILE_SIZE_BYTES
