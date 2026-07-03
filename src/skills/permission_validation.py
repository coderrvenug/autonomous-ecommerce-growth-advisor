"""
src.skills.permission_validation — Tool Permission Validation Skill
===================================================================
Deterministic runtime policy checker that enforces the workspace sandbox
boundary. All file operations are verified to resolve within WORKSPACE_DIR
before any I/O is performed.

Enforces:
  - All file paths must resolve (via os.path.realpath) to within workspace_root
  - Path traversal attacks (../../) are blocked because realpath() resolves them
  - Privilege check: warns if the process is running as root (UID 0)

This is a purely deterministic skill — no LLM calls, no external I/O.

Owner: Trust & Security Advisor
Consumers: TrustSecurityAdvisor (inbound security gate, Node 1)

Ref: Engineering Plan S3.6
     PROJECT_CONTEXT.md §4 Skill Matrix (Tool Permission Validation)
     PROJECT_CONTEXT.md §7 Security Principles (Least Privilege)
     ADR-002 Skill 8 | IMPLEMENTATION_PLAN.md TSK-2.4, §5.4
"""

from __future__ import annotations

import logging
import os
import sys
from typing import Literal

from src.models.security import PermissionCheckResult

logger = logging.getLogger(__name__)


class PermissionValidationSkill:
    """
    Deterministic runtime sandbox permission auditor.

    Validates that file operations remain within the authorised workspace
    boundary by resolving paths to their canonical real paths before comparison.

    Path traversal attacks (e.g. /workspace/session/../../etc/passwd) are
    neutralised because os.path.realpath() resolves symlinks and .. segments
    before the boundary check.

    Usage:
        skill = PermissionValidationSkill(workspace_root="/tmp/growth-advisor")
        result = skill.validate_path_operation("/tmp/growth-advisor/session/data.csv", "read")
        if not result.allowed:
            raise PermissionViolationError(result.reason)

    Ref: Engineering Plan S3.6 | ADR-002 Skill 8
    """

    def __init__(self, workspace_root: str) -> None:
        """
        Args:
            workspace_root: Absolute path to the sandboxed workspace directory.
                            Stored as its canonical realpath so symlinks in the
                            workspace root itself are also resolved.
                            Example: /tmp/growth-advisor
        """
        self._workspace_root = os.path.realpath(workspace_root)
        logger.debug(
            "PermissionValidationSkill initialised. workspace=%s",
            self._workspace_root,
        )

    # -------------------------------------------------------------------------
    # Public API
    # -------------------------------------------------------------------------

    def validate_path_operation(
        self,
        path: str,
        operation: Literal["read", "write"],
    ) -> PermissionCheckResult:
        """
        Validate that a path operation is permitted within the workspace.

        Uses os.path.realpath() to resolve the full canonical path, then checks
        it starts with the workspace root. This approach blocks:
          - Absolute paths outside the workspace (e.g. /etc/passwd)
          - Relative paths (../../sensitive)
          - Symlinks that point outside the workspace

        Args:
            path:      The file path to check. May be relative or absolute.
            operation: The operation type: 'read' or 'write'.

        Returns:
            PermissionCheckResult with allowed=True if within workspace.
        """
        resolved = os.path.realpath(path)

        if self._is_within_workspace(resolved):
            logger.debug(
                "Path operation permitted. operation=%s path=%s resolved=%s",
                operation,
                path,
                resolved,
            )
            return PermissionCheckResult(
                allowed=True,
                reason=(
                    f"Path is within the authorised workspace boundary. "
                    f"Resolved: {resolved}"
                ),
                checked_path=resolved,
                operation=operation,
            )

        logger.warning(
            "Path operation DENIED — outside workspace boundary. "
            "operation=%s path=%s resolved=%s workspace=%s",
            operation,
            path,
            resolved,
            self._workspace_root,
        )
        return PermissionCheckResult(
            allowed=False,
            reason=(
                f"Path resolves outside the authorised workspace. "
                f"Resolved '{resolved}' is not within '{self._workspace_root}'. "
                f"Possible path traversal attempt."
            ),
            checked_path=resolved,
            operation=operation,
        )

    def validate_runtime_privileges(self) -> PermissionCheckResult:
        """
        Check that the current process is NOT running as root/admin.

        Running as root is a security risk in containerised environments:
        a compromised container with root privileges can escape the sandbox.
        This check logs a warning rather than hard-failing, since some
        deployment environments require elevated privileges.

        Platform support:
          - Unix/Linux/macOS: checks os.getuid() == 0
          - Windows: checks ctypes.windll.shell32.IsUserAnAdmin()

        Returns:
            PermissionCheckResult with allowed=True if NOT running as root.
            allowed=False indicates root/admin privileges are active.

        Ref: PROJECT_CONTEXT.md §7 Security Principles (Least Privilege)
        """
        is_root = self._check_is_root()

        if is_root:
            logger.warning(
                "Process is running with root/admin privileges. "
                "This is a security risk in containerised environments."
            )
            return PermissionCheckResult(
                allowed=False,
                reason=(
                    "Process is running with root/admin privileges. "
                    "For security, run as a non-root user."
                ),
                checked_path="<runtime>",
                operation="privilege_check",
            )

        return PermissionCheckResult(
            allowed=True,
            reason="Process is running as a non-root user. Least-privilege principle satisfied.",
            checked_path="<runtime>",
            operation="privilege_check",
        )

    def validate_session_path(self, path: str, session_id: str) -> PermissionCheckResult:
        """
        Validate that a path is within a specific session subdirectory.

        More restrictive than validate_path_operation() — ensures a path is
        not just within the workspace, but within the specific session's
        subdirectory. Prevents one session accessing another session's data.

        Args:
            path:       The file path to validate.
            session_id: The current session identifier. The session directory
                        is expected to be at <workspace_root>/<session_id>/.

        Returns:
            PermissionCheckResult with allowed=True if path is within session dir.
        """
        session_dir = os.path.realpath(
            os.path.join(self._workspace_root, session_id)
        )
        resolved = os.path.realpath(path)

        if resolved.startswith(session_dir + os.sep) or resolved == session_dir:
            return PermissionCheckResult(
                allowed=True,
                reason=(
                    f"Path is within session directory '{session_id}'. "
                    f"Resolved: {resolved}"
                ),
                checked_path=resolved,
                operation="session_scoped_read",
            )

        return PermissionCheckResult(
            allowed=False,
            reason=(
                f"Path resolves outside session directory '{session_id}'. "
                f"Resolved '{resolved}' is not within '{session_dir}'."
            ),
            checked_path=resolved,
            operation="session_scoped_read",
        )

    # -------------------------------------------------------------------------
    # Private helpers
    # -------------------------------------------------------------------------

    def _is_within_workspace(self, resolved_path: str) -> bool:
        """
        True if resolved_path is at or under self._workspace_root.

        Uses startswith() with an appended separator to prevent false positives
        where the workspace root is a prefix of another directory name:
          /tmp/growth-advisor-backup would NOT be accepted as within
          /tmp/growth-advisor.

        Args:
            resolved_path: The canonical absolute path to check.

        Returns:
            True if path is within (or exactly equal to) the workspace root.
        """
        workspace_with_sep = self._workspace_root + os.sep
        return (
            resolved_path == self._workspace_root
            or resolved_path.startswith(workspace_with_sep)
        )

    @staticmethod
    def _check_is_root() -> bool:
        """
        Check if the current process has root/admin privileges.

        Returns:
            True if running as root (Unix UID 0) or Windows Administrator.
        """
        if sys.platform == "win32":
            try:
                import ctypes
                return bool(ctypes.windll.shell32.IsUserAnAdmin())  # type: ignore[attr-defined]
            except Exception:
                return False
        else:
            return os.getuid() == 0  # type: ignore[attr-defined]
