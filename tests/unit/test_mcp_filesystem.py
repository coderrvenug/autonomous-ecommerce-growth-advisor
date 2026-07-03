"""
tests.unit.test_mcp_filesystem — Unit Tests for FilesystemMCPServer & FilesystemMCPSkill
==========================================================================================
Tests the full sandboxed filesystem MCP stack using a real temporary directory.

Coverage targets:
  FilesystemMCPServer:
    - _validate_path(): valid path, traversal rejection, boundary edge cases
    - read_file():  happy path, file-not-found, oversized file, path traversal
    - write_file(): happy path, creates parent dirs, path traversal
    - list_dir():   happy path, non-existent dir, path traversal
    - ensure_session_dir(): creates dir, returns path
    - workspace_root property

  FilesystemMCPSkill:
    - __init__: None server rejected
    - read_file / write_file / list_dir / ensure_session_dir delegation
    - workspace_root property forwarded

Ref: Engineering Plan S2.1, S2.2, S3.9
"""

from __future__ import annotations

import os

import pytest

from src.core.exceptions import MCPConnectionError, PermissionViolationError
from src.mcp.filesystem_server import FilesystemMCPServer, _validate_path
from src.skills.filesystem_mcp import FilesystemMCPSkill

# ===========================================================================
# Fixtures
# ===========================================================================


@pytest.fixture
def workspace(tmp_path: "pytest.TempPathFactory") -> str:
    """Return an absolute temporary workspace root."""
    return str(tmp_path)


@pytest.fixture
def server(workspace: str) -> FilesystemMCPServer:
    return FilesystemMCPServer(workspace_root=workspace)


@pytest.fixture
def skill(server: FilesystemMCPServer) -> FilesystemMCPSkill:
    return FilesystemMCPSkill(server=server)


# ===========================================================================
# Test: _validate_path (standalone helper)
# ===========================================================================


class TestValidatePath:
    def test_valid_path_within_workspace(self, workspace: str) -> None:
        """Valid path inside workspace is returned resolved."""
        target = os.path.join(workspace, "session", "products.csv")
        os.makedirs(os.path.dirname(target), exist_ok=True)
        # Just test the resolve — don't need file to exist for validation
        resolved = _validate_path(target, workspace)
        assert resolved.startswith(workspace)

    def test_path_traversal_rejected(self, workspace: str) -> None:
        """Path traversal using ../ is rejected."""
        evil_path = os.path.join(workspace, "session", "..", "..", "etc", "passwd")
        with pytest.raises(PermissionViolationError):
            _validate_path(evil_path, workspace)

    def test_sibling_dir_rejected(self, workspace: str) -> None:
        """A path that is a sibling (not child) of workspace is rejected."""
        parent = os.path.dirname(workspace)
        sibling = os.path.join(parent, "sibling_not_workspace")
        os.makedirs(sibling, exist_ok=True)
        try:
            with pytest.raises(PermissionViolationError):
                _validate_path(sibling, workspace)
        finally:
            import shutil
            shutil.rmtree(sibling, ignore_errors=True)


    def test_workspace_root_itself_accepted(self, workspace: str) -> None:
        """The workspace root itself is accepted (exact match)."""
        result = _validate_path(workspace, workspace)
        assert result == os.path.realpath(workspace)


# ===========================================================================
# Test: FilesystemMCPServer.__init__
# ===========================================================================


class TestFilesystemMCPServerInit:
    def test_accepts_absolute_workspace(self, workspace: str) -> None:
        """FilesystemMCPServer accepts an absolute workspace_root."""
        server = FilesystemMCPServer(workspace_root=workspace)
        assert server.workspace_root == workspace

    def test_rejects_relative_workspace(self) -> None:
        """FilesystemMCPServer rejects a relative workspace_root path."""
        with pytest.raises(MCPConnectionError):
            FilesystemMCPServer(workspace_root="relative/path")

    def test_workspace_root_property(self, workspace: str) -> None:
        """workspace_root property returns the configured root."""
        server = FilesystemMCPServer(workspace_root=workspace)
        assert server.workspace_root == workspace


# ===========================================================================
# Test: FilesystemMCPServer.read_file
# ===========================================================================


class TestFilesystemMCPServerReadFile:
    def test_reads_file_content(self, server: FilesystemMCPServer, workspace: str) -> None:
        """read_file() returns correct file content."""
        path = os.path.join(workspace, "test.csv")
        expected = "product_id,name\nP001,Widget\n"
        with open(path, "w", encoding="utf-8") as f:
            f.write(expected)
        assert server.read_file(path) == expected

    def test_raises_file_not_found(self, server: FilesystemMCPServer, workspace: str) -> None:
        """read_file() raises FileNotFoundError for missing files."""
        path = os.path.join(workspace, "nonexistent.csv")
        with pytest.raises(FileNotFoundError):
            server.read_file(path)

    def test_raises_on_path_traversal(self, server: FilesystemMCPServer, workspace: str) -> None:
        """read_file() raises PermissionViolationError on path traversal."""
        evil = os.path.join(workspace, "..", "etc", "passwd")
        with pytest.raises(PermissionViolationError):
            server.read_file(evil)

    def test_raises_on_oversized_file(
        self, server: FilesystemMCPServer, workspace: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """read_file() raises MCPConnectionError when file exceeds size limit."""
        path = os.path.join(workspace, "big.csv")
        with open(path, "w") as f:
            f.write("x")
        # Mock getsize to return a huge value
        monkeypatch.setattr(os.path, "getsize", lambda p: 999_999_999)
        with pytest.raises(MCPConnectionError, match="exceeds limit"):
            server.read_file(path)


# ===========================================================================
# Test: FilesystemMCPServer.write_file
# ===========================================================================


class TestFilesystemMCPServerWriteFile:
    def test_writes_file_content(self, server: FilesystemMCPServer, workspace: str) -> None:
        """write_file() writes and is readable afterward."""
        path = os.path.join(workspace, "report.md")
        content = "# Executive Report\n"
        result = server.write_file(path, content)
        assert result is True
        with open(path, encoding="utf-8") as f:
            assert f.read() == content

    def test_creates_parent_directories(
        self, server: FilesystemMCPServer, workspace: str
    ) -> None:
        """write_file() creates intermediate directories automatically."""
        path = os.path.join(workspace, "session", "subdir", "out.md")
        server.write_file(path, "content")
        assert os.path.isfile(path)

    def test_raises_on_path_traversal(
        self, server: FilesystemMCPServer, workspace: str
    ) -> None:
        """write_file() raises PermissionViolationError on path traversal."""
        evil = os.path.join(workspace, "..", "evil.txt")
        with pytest.raises(PermissionViolationError):
            server.write_file(evil, "malicious")


# ===========================================================================
# Test: FilesystemMCPServer.list_dir
# ===========================================================================


class TestFilesystemMCPServerListDir:
    def test_lists_files_in_directory(
        self, server: FilesystemMCPServer, workspace: str
    ) -> None:
        """list_dir() returns filenames in the directory."""
        session_dir = os.path.join(workspace, "session")
        os.makedirs(session_dir)
        for name in ["products.csv", "inventory.csv", "search_logs.csv", "promotions.csv"]:
            with open(os.path.join(session_dir, name), "w") as f:
                f.write("data")
        files = server.list_dir(session_dir)
        assert sorted(files) == ["inventory.csv", "products.csv", "promotions.csv", "search_logs.csv"]

    def test_raises_when_dir_not_found(
        self, server: FilesystemMCPServer, workspace: str
    ) -> None:
        """list_dir() raises FileNotFoundError for non-existent directories."""
        with pytest.raises(FileNotFoundError):
            server.list_dir(os.path.join(workspace, "nonexistent"))

    def test_raises_on_path_traversal(
        self, server: FilesystemMCPServer, workspace: str
    ) -> None:
        """list_dir() raises PermissionViolationError on path traversal."""
        with pytest.raises(PermissionViolationError):
            server.list_dir(os.path.join(workspace, "..", "other"))

    def test_returns_only_files_not_dirs(
        self, server: FilesystemMCPServer, workspace: str
    ) -> None:
        """list_dir() excludes subdirectories from results."""
        session_dir = os.path.join(workspace, "session2")
        os.makedirs(os.path.join(session_dir, "subdir"))
        with open(os.path.join(session_dir, "file.csv"), "w") as f:
            f.write("x")
        files = server.list_dir(session_dir)
        assert "subdir" not in files
        assert "file.csv" in files


# ===========================================================================
# Test: FilesystemMCPServer.ensure_session_dir
# ===========================================================================


class TestFilesystemMCPServerEnsureSessionDir:
    def test_creates_session_directory(
        self, server: FilesystemMCPServer, workspace: str
    ) -> None:
        """ensure_session_dir() creates the session directory."""
        session_id = "sess-test-001"
        result = server.ensure_session_dir(session_id)
        assert os.path.isdir(result)

    def test_returns_absolute_session_path(
        self, server: FilesystemMCPServer, workspace: str
    ) -> None:
        """ensure_session_dir() returns path within workspace_root."""
        session_id = "sess-test-002"
        result = server.ensure_session_dir(session_id)
        assert result.startswith(workspace)
        assert "sess-test-002" in result

    def test_idempotent_when_dir_exists(
        self, server: FilesystemMCPServer, workspace: str
    ) -> None:
        """ensure_session_dir() is safe to call twice (no error on existing dir)."""
        session_id = "sess-test-003"
        server.ensure_session_dir(session_id)
        result = server.ensure_session_dir(session_id)  # Second call — should not raise
        assert os.path.isdir(result)


# ===========================================================================
# Test: FilesystemMCPSkill (client wrapper)
# ===========================================================================


class TestFilesystemMCPSkillInit:
    def test_requires_non_none_server(self) -> None:
        """FilesystemMCPSkill raises MCPConnectionError when server is None."""
        with pytest.raises(MCPConnectionError):
            FilesystemMCPSkill(server=None)  # type: ignore[arg-type]

    def test_workspace_root_property(self, skill: FilesystemMCPSkill, workspace: str) -> None:
        """workspace_root property is forwarded from the underlying server."""
        assert skill.workspace_root == workspace


class TestFilesystemMCPSkillDelegation:
    def test_read_file_delegates(self, skill: FilesystemMCPSkill, workspace: str) -> None:
        """FilesystemMCPSkill.read_file() delegates to server correctly."""
        path = os.path.join(workspace, "test.csv")
        with open(path, "w", encoding="utf-8") as f:
            f.write("col1,col2\n1,2\n")
        result = skill.read_file(path)
        assert "col1" in result

    def test_write_file_delegates(self, skill: FilesystemMCPSkill, workspace: str) -> None:
        """FilesystemMCPSkill.write_file() delegates to server correctly."""
        path = os.path.join(workspace, "out.md")
        result = skill.write_file(path, "# Report")
        assert result is True
        assert os.path.isfile(path)

    def test_list_dir_delegates(self, skill: FilesystemMCPSkill, workspace: str) -> None:
        """FilesystemMCPSkill.list_dir() delegates to server correctly."""
        with open(os.path.join(workspace, "file.txt"), "w") as f:
            f.write("x")
        files = skill.list_dir(workspace)
        assert "file.txt" in files

    def test_ensure_session_dir_delegates(
        self, skill: FilesystemMCPSkill, workspace: str
    ) -> None:
        """FilesystemMCPSkill.ensure_session_dir() delegates to server."""
        result = skill.ensure_session_dir("sess-skill-001")
        assert os.path.isdir(result)

    def test_propagates_permission_violation(
        self, skill: FilesystemMCPSkill, workspace: str
    ) -> None:
        """FilesystemMCPSkill re-raises PermissionViolationError from server."""
        evil = os.path.join(workspace, "..", "evil.txt")
        with pytest.raises(PermissionViolationError):
            skill.read_file(evil)

    def test_propagates_file_not_found(
        self, skill: FilesystemMCPSkill, workspace: str
    ) -> None:
        """FilesystemMCPSkill re-raises FileNotFoundError from server."""
        with pytest.raises(FileNotFoundError):
            skill.read_file(os.path.join(workspace, "missing.csv"))
