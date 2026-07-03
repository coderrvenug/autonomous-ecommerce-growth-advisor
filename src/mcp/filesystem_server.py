"""
src.mcp.filesystem_server — Filesystem MCP Server (Sandboxed Local Implementation)
====================================================================================
Implements sandboxed file operations for the Kaggle MVP. Per ADR-006, we use a
local in-process implementation rather than a full stdio JSON-RPC daemon, which
achieves all the same security boundary enforcement without requiring subprocess
management in the Streamlit runtime.

Security model (Ref: PROJECT_CONTEXT.md §7, ADR-002 Skill 5):
  - All paths are resolved with os.path.realpath() before use
  - Any path that resolves outside workspace_root is rejected immediately
  - Directory traversal sequences (../) are neutralised by realpath()
  - write_file() creates parent directories only within the workspace boundary
  - File size is capped at CSV_MAX_FILE_SIZE_BYTES on read

Tools exposed (same interface as MCP protocol tool/call names):
  read_file   — Read file content from the sandboxed workspace
  write_file  — Write content to a sandboxed file
  list_dir    — List filenames within a sandboxed directory

CRITICAL: All Python logging in this module MUST go to stderr if called as a
          subprocess. The class is safe to use in-process for the Kaggle MVP.

Ref: Engineering Plan S2.1, S2.2
     PROJECT_CONTEXT.md §6.1 Filesystem MCP
     ADR-002 Skill 5 | ADR-006 (Kaggle MVP — local sandboxed tools)
"""

from __future__ import annotations

import logging
import os
import sys

from src.core.constants import CSV_MAX_FILE_SIZE_BYTES
from src.core.exceptions import MCPConnectionError, PermissionViolationError

logger = logging.getLogger(__name__)


def _setup_logging() -> None:
    """
    Configure logging to emit to stderr ONLY.

    CRITICAL: stdout must remain clean for JSON-RPC payloads if
    this module is ever run as a subprocess.
    Ref: IMPLEMENTATION_PLAN.md §13 Risk (stdio stream collisions)
    """
    logging.basicConfig(
        stream=sys.stderr,
        level=logging.INFO,
        format="%(asctime)s [filesystem-mcp] %(levelname)s %(name)s: %(message)s",
    )


def _validate_path(path: str, workspace_root: str) -> str:
    """
    Resolve and validate a path is strictly within workspace_root.

    Uses os.path.realpath() to neutralise all symlinks and ../
    traversal sequences before comparing against the workspace boundary.

    Args:
        path:           The path requested by the caller.
        workspace_root: The absolute sandboxed workspace directory.

    Returns:
        The resolved absolute path (safe to use for I/O).

    Raises:
        PermissionViolationError: If the resolved path is outside workspace_root.

    Ref: Engineering Plan S2.1 | PROJECT_CONTEXT.md §7 Security Principles
    """
    resolved_workspace = os.path.realpath(workspace_root)
    resolved_path = os.path.realpath(path)

    # Ensure path is strictly within the workspace root
    # Add os.sep to prevent prefix collision (e.g. /tmp/work matching /tmp/workspace)
    if not resolved_path.startswith(resolved_workspace + os.sep) and \
       resolved_path != resolved_workspace:
        raise PermissionViolationError(
            f"Path '{path}' resolves outside the workspace boundary. "
            f"Workspace root: '{resolved_workspace}'. "
            f"Resolved path: '{resolved_path}'.",
            attempted_path=path,
            operation="read",
        )

    return resolved_path


class FilesystemMCPServer:
    """
    Sandboxed file operation server for the Growth Advisor MVP.

    Enforces workspace boundary on every operation. Safe to use in-process
    for the Kaggle MVP (per ADR-006 — local sandboxed tools are explicitly
    approved for MVP scope).

    Usage:
        server = FilesystemMCPServer(workspace_root="/tmp/growth-advisor")
        content = server.read_file("/tmp/growth-advisor/session/products.csv")
        server.write_file("/tmp/growth-advisor/session/out.md", "# Report")
        files = server.list_dir("/tmp/growth-advisor/session")

    Ref: Engineering Plan S2.1, S2.2 | ADR-002 Skill 5
    """

    def __init__(self, workspace_root: str) -> None:
        """
        Args:
            workspace_root: Absolute path to the sandboxed workspace directory.
                            All file operations are restricted to this directory tree.

        Raises:
            MCPConnectionError: If workspace_root is not an absolute path.
        """
        if not os.path.isabs(workspace_root):
            raise MCPConnectionError(
                f"workspace_root must be an absolute path. Got: '{workspace_root}'",
                server_name="filesystem",
                context={"workspace_root": workspace_root},
            )
        self._workspace_root = workspace_root
        logger.debug(
            "FilesystemMCPServer initialised. workspace_root=%s", workspace_root
        )

    # -------------------------------------------------------------------------
    # MCP Tool: read_file
    # -------------------------------------------------------------------------

    def read_file(self, path: str) -> str:
        """
        Read and return the contents of a sandboxed file.

        The path is resolved and boundary-checked before any I/O.
        File size is validated against CSV_MAX_FILE_SIZE_BYTES to prevent
        memory exhaustion from oversized files.

        Args:
            path: Path to the file (absolute or relative — will be resolved).

        Returns:
            File contents as a UTF-8 string.

        Raises:
            PermissionViolationError: If path is outside workspace_root.
            FileNotFoundError:        If the file does not exist.
            MCPConnectionError:       If the file exceeds the size limit.

        Ref: Engineering Plan S2.2 | PROJECT_CONTEXT.md §7 (input validation)
        """
        safe_path = _validate_path(path, self._workspace_root)

        if not os.path.isfile(safe_path):
            raise FileNotFoundError(
                f"File not found within workspace: '{safe_path}'"
            )

        file_size = os.path.getsize(safe_path)
        if file_size > CSV_MAX_FILE_SIZE_BYTES:
            raise MCPConnectionError(
                f"File size {file_size:,} bytes exceeds limit of "
                f"{CSV_MAX_FILE_SIZE_BYTES:,} bytes. path='{safe_path}'",
                server_name="filesystem",
                context={"path": safe_path, "size": file_size},
            )

        with open(safe_path, encoding="utf-8") as fh:
            content = fh.read()

        logger.debug("read_file: path=%s size=%d bytes", safe_path, len(content))
        return content

    # -------------------------------------------------------------------------
    # MCP Tool: write_file
    # -------------------------------------------------------------------------

    def write_file(self, path: str, content: str) -> bool:
        """
        Write content to a sandboxed file path.

        Parent directories are created automatically if they don't exist,
        but only within the workspace_root boundary.

        Args:
            path:    Target file path (will be boundary-checked).
            content: UTF-8 string content to write.

        Returns:
            True on success.

        Raises:
            PermissionViolationError: If path is outside workspace_root.
            MCPConnectionError:       If the write operation fails.

        Ref: Engineering Plan S2.2
        """
        safe_path = _validate_path(path, self._workspace_root)
        parent_dir = os.path.dirname(safe_path)

        try:
            os.makedirs(parent_dir, exist_ok=True)
            with open(safe_path, "w", encoding="utf-8") as fh:
                fh.write(content)
            logger.debug("write_file: path=%s chars=%d", safe_path, len(content))
            return True
        except OSError as exc:
            raise MCPConnectionError(
                f"write_file failed for path '{safe_path}': {exc}",
                server_name="filesystem",
                context={"path": safe_path, "error": str(exc)},
            ) from exc

    # -------------------------------------------------------------------------
    # MCP Tool: list_dir
    # -------------------------------------------------------------------------

    def list_dir(self, path: str) -> list[str]:
        """
        List filenames in a sandboxed directory.

        Returns filenames only (not full paths). Each entry is a file name
        within the requested directory.

        Args:
            path: Directory path (will be boundary-checked).

        Returns:
            Sorted list of filenames (files only, not subdirectories).

        Raises:
            PermissionViolationError: If path is outside workspace_root.
            FileNotFoundError:        If the directory does not exist.

        Ref: Engineering Plan S2.2
        """
        safe_path = _validate_path(path, self._workspace_root)

        if not os.path.isdir(safe_path):
            raise FileNotFoundError(
                f"Directory not found within workspace: '{safe_path}'"
            )

        entries = [
            name for name in sorted(os.listdir(safe_path))
            if os.path.isfile(os.path.join(safe_path, name))
        ]
        logger.debug("list_dir: path=%s entries=%d", safe_path, len(entries))
        return entries

    # -------------------------------------------------------------------------
    # Extension: ensure_session_dir (used by workflow on session init)
    # -------------------------------------------------------------------------

    def ensure_session_dir(self, session_id: str) -> str:
        """
        Create and return the session-scoped subdirectory within workspace_root.

        Called by the workflow coordinator when initialising a new analysis session.
        The directory is created if it does not already exist.

        Args:
            session_id: UUID string for the current session.

        Returns:
            Absolute path to the session directory: <workspace_root>/<session_id>/

        Raises:
            PermissionViolationError: If session_dir resolves outside workspace.
            MCPConnectionError:       If the directory cannot be created.

        Ref: PROJECT_CONTEXT.md §6.1 (Session subdirectory: session_<uuid>)
        """
        session_dir = os.path.join(self._workspace_root, session_id)
        safe_dir = _validate_path(session_dir, self._workspace_root)

        try:
            os.makedirs(safe_dir, exist_ok=True)
            logger.debug("ensure_session_dir: created %s", safe_dir)
            return safe_dir
        except OSError as exc:
            raise MCPConnectionError(
                f"Failed to create session directory '{safe_dir}': {exc}",
                server_name="filesystem",
                context={"session_dir": safe_dir, "error": str(exc)},
            ) from exc

    @property
    def workspace_root(self) -> str:
        """Return the absolute workspace_root path."""
        return self._workspace_root


def main() -> None:
    """
    Entry point for running FilesystemMCPServer as a standalone process.

    For the Kaggle MVP, the server is used in-process via FilesystemMCPSkill.
    This entry point is provided for future subprocess deployment.

    Reads WORKSPACE_DIR from environment and starts the server.
    """
    _setup_logging()
    workspace_root = os.environ.get("WORKSPACE_DIR", "/tmp/growth-advisor")
    logger.info("Filesystem MCP Server starting. workspace_root=%s", workspace_root)
    server = FilesystemMCPServer(workspace_root=workspace_root)
    logger.info(
        "FilesystemMCPServer ready. workspace_root=%s", server.workspace_root
    )
    # In production, this would start the stdio MCP server loop here.
    # For the Kaggle MVP, the server is used in-process (ADR-006).


if __name__ == "__main__":
    main()
