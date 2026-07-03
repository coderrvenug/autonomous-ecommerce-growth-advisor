"""
src.skills.filesystem_mcp — Client-Side Filesystem MCP Skill
=============================================================
Thin client wrapper that provides a typed Python API over FilesystemMCPServer.

For the Kaggle MVP (ADR-006), this skill calls the server in-process rather
than via subprocess stdio. The interface is identical to what a real subprocess
MCP client would expose, so the skill layer can be upgraded to subprocess mode
without changing any agent code.

CRITICAL CONSTRAINT: This class is the ONLY approved way for agents and the
workflow to access filesystem files. Agents MUST NOT call open(), os.open(),
or any direct filesystem function.

Architecture boundary (Ref: ADR-002 Skill 5):
  Agent code → FilesystemMCPSkill → FilesystemMCPServer → OS filesystem

Security boundary:
  FilesystemMCPServer enforces workspace_root sandboxing on every operation.
  FilesystemMCPSkill adds error translation and structured logging.

Owner: Workflow engine, Trust & Security Advisor
Consumers: CSVParsingSkill, PermissionValidationSkill, GrowthAdvisorWorkflow

Ref: Engineering Plan S3.9 (Skill 5 — Filesystem MCP Access)
     PROJECT_CONTEXT.md §4 Skill Matrix
     PROJECT_CONTEXT.md §6.1 Filesystem MCP
     ADR-002 Skill 5 | ADR-006 (in-process MVP)
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from src.core.exceptions import MCPConnectionError, PermissionViolationError

if TYPE_CHECKING:
    from src.mcp.filesystem_server import FilesystemMCPServer

logger = logging.getLogger(__name__)


class FilesystemMCPSkill:
    """
    Client-side wrapper for FilesystemMCPServer.

    Provides a typed Python API for sandboxed file operations. For the Kaggle
    MVP, communicates with the server in-process. In production, this wrapper
    would be replaced with a subprocess stdio MCP client without any agent
    code changes.

    CONSTRAINT: NEVER call open(), os.open(), or any direct filesystem function.
    All I/O is delegated to the FilesystemMCPServer instance.

    Usage:
        server = FilesystemMCPServer(workspace_root="/tmp/growth-advisor")
        skill = FilesystemMCPSkill(server=server)
        content = skill.read_file("/tmp/growth-advisor/session/products.csv")
        skill.write_file("/tmp/growth-advisor/session/out.md", "# Report")
        files = skill.list_dir("/tmp/growth-advisor/session")

    Ref: Engineering Plan S3.9 | ADR-002 Skill 5
    """

    def __init__(self, server: "FilesystemMCPServer") -> None:
        """
        Args:
            server: FilesystemMCPServer instance (in-process for MVP).

        Raises:
            MCPConnectionError: If server is None.
        """
        if server is None:
            raise MCPConnectionError(
                "FilesystemMCPSkill requires a non-None FilesystemMCPServer instance.",
                server_name="filesystem",
            )
        self._server = server
        logger.debug(
            "FilesystemMCPSkill ready. workspace_root=%s", server.workspace_root
        )

    # -------------------------------------------------------------------------
    # read_file
    # -------------------------------------------------------------------------

    def read_file(self, path: str) -> str:
        """
        Read the contents of a sandboxed file.

        Delegates to FilesystemMCPServer.read_file() with error translation.

        Args:
            path: Absolute path to the file within the workspace.

        Returns:
            File contents as a UTF-8 string.

        Raises:
            PermissionViolationError: If path is outside the workspace boundary.
            FileNotFoundError:        If the file does not exist.
            MCPConnectionError:       If the file exceeds the size limit or IO fails.

        Ref: Engineering Plan S3.9
        """
        logger.debug("FilesystemMCPSkill.read_file: path=%s", path)
        try:
            return self._server.read_file(path)
        except (PermissionViolationError, FileNotFoundError, MCPConnectionError):
            raise
        except Exception as exc:
            raise MCPConnectionError(
                f"Unexpected error reading file '{path}': {exc}",
                server_name="filesystem",
                context={"path": path, "error": str(exc)},
            ) from exc

    # -------------------------------------------------------------------------
    # write_file
    # -------------------------------------------------------------------------

    def write_file(self, path: str, content: str) -> bool:
        """
        Write content to a sandboxed file path.

        Delegates to FilesystemMCPServer.write_file() with error translation.
        Parent directories are created automatically within the workspace.

        Args:
            path:    Target file path within the workspace.
            content: UTF-8 string content to write.

        Returns:
            True on success.

        Raises:
            PermissionViolationError: If path is outside the workspace boundary.
            MCPConnectionError:       If the write operation fails.

        Ref: Engineering Plan S3.9
        """
        logger.debug("FilesystemMCPSkill.write_file: path=%s chars=%d", path, len(content))
        try:
            return self._server.write_file(path, content)
        except (PermissionViolationError, MCPConnectionError):
            raise
        except Exception as exc:
            raise MCPConnectionError(
                f"Unexpected error writing file '{path}': {exc}",
                server_name="filesystem",
                context={"path": path, "error": str(exc)},
            ) from exc

    # -------------------------------------------------------------------------
    # list_dir
    # -------------------------------------------------------------------------

    def list_dir(self, path: str) -> list[str]:
        """
        List filenames in a sandboxed directory.

        Args:
            path: Directory path within the workspace.

        Returns:
            Sorted list of filenames (files only, not subdirectories).

        Raises:
            PermissionViolationError: If path is outside the workspace boundary.
            FileNotFoundError:        If the directory does not exist.
            MCPConnectionError:       If the list operation fails.

        Ref: Engineering Plan S3.9
        """
        logger.debug("FilesystemMCPSkill.list_dir: path=%s", path)
        try:
            return self._server.list_dir(path)
        except (PermissionViolationError, FileNotFoundError, MCPConnectionError):
            raise
        except Exception as exc:
            raise MCPConnectionError(
                f"Unexpected error listing directory '{path}': {exc}",
                server_name="filesystem",
                context={"path": path, "error": str(exc)},
            ) from exc

    # -------------------------------------------------------------------------
    # ensure_session_dir
    # -------------------------------------------------------------------------

    def ensure_session_dir(self, session_id: str) -> str:
        """
        Create and return the session-scoped subdirectory within workspace_root.

        Args:
            session_id: UUID string for the current session.

        Returns:
            Absolute path to the session directory.

        Raises:
            PermissionViolationError: If session dir resolves outside workspace.
            MCPConnectionError:       If directory creation fails.
        """
        logger.debug("FilesystemMCPSkill.ensure_session_dir: session_id=%s", session_id)
        return self._server.ensure_session_dir(session_id)

    @property
    def workspace_root(self) -> str:
        """Return the workspace root from the underlying server."""
        return self._server.workspace_root
