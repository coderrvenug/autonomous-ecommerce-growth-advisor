"""
tests.unit.test_permission_validation — Unit Tests for src.skills.permission_validation
========================================================================================
Tests the PermissionValidationSkill deterministic sandbox boundary enforcement.

Coverage targets:
  - validate_path_operation(): within workspace → allowed, outside → denied
  - Path traversal via ../ is blocked by realpath() resolution
  - validate_session_path(): session-scoped isolation
  - validate_runtime_privileges(): root/non-root detection
  - _is_within_workspace(): separator-aware prefix matching

Ref: Engineering Plan S3.6 | ADR-002 Skill 8
"""

from __future__ import annotations

import os
import sys
import tempfile

import pytest

from src.models.security import PermissionCheckResult
from src.skills.permission_validation import PermissionValidationSkill

# ===========================================================================
# Fixtures
# ===========================================================================

_TMP = tempfile.gettempdir()
_WORKSPACE = os.path.join(_TMP, "ga-permission-test-workspace")


@pytest.fixture
def skill() -> PermissionValidationSkill:
    """Return a PermissionValidationSkill with a temp workspace root."""
    return PermissionValidationSkill(workspace_root=_WORKSPACE)


# ===========================================================================
# Test: validate_path_operation — happy path
# ===========================================================================


class TestValidatePathOperation:
    """Tests for PermissionValidationSkill.validate_path_operation()."""

    def test_path_within_workspace_is_allowed(
        self, skill: PermissionValidationSkill
    ) -> None:
        """A path inside the workspace returns allowed=True."""
        path = os.path.join(_WORKSPACE, "session1", "products.csv")
        result = skill.validate_path_operation(path, "read")
        assert result.allowed is True
        assert isinstance(result, PermissionCheckResult)

    def test_path_outside_workspace_is_denied(
        self, skill: PermissionValidationSkill
    ) -> None:
        """A path outside the workspace returns allowed=False."""
        result = skill.validate_path_operation(
            os.path.join(_TMP, "outside", "secrets.txt"), "read"
        )
        assert result.allowed is False

    def test_path_to_sensitive_file_is_denied(
        self, skill: PermissionValidationSkill
    ) -> None:
        """A path to a system file outside workspace is denied."""
        if sys.platform != "win32":
            result = skill.validate_path_operation("/etc/passwd", "read")
            assert result.allowed is False
        else:
            result = skill.validate_path_operation("C:\\Windows\\System32\\cmd.exe", "read")
            assert result.allowed is False

    def test_write_operation_is_checked(
        self, skill: PermissionValidationSkill
    ) -> None:
        """Write operations are also boundary-checked."""
        path = os.path.join(_WORKSPACE, "output.json")
        result = skill.validate_path_operation(path, "write")
        assert result.allowed is True
        assert result.operation == "write"

    def test_result_contains_resolved_path(
        self, skill: PermissionValidationSkill
    ) -> None:
        """PermissionCheckResult.checked_path is the resolved path."""
        path = os.path.join(_WORKSPACE, "data.csv")
        result = skill.validate_path_operation(path, "read")
        assert os.path.isabs(result.checked_path)

    def test_result_contains_operation_field(
        self, skill: PermissionValidationSkill
    ) -> None:
        """PermissionCheckResult.operation matches the requested operation."""
        result = skill.validate_path_operation(
            os.path.join(_WORKSPACE, "f.csv"), "read"
        )
        assert result.operation == "read"

    def test_denial_reason_mentions_boundary(
        self, skill: PermissionValidationSkill
    ) -> None:
        """Denied result reason mentions workspace boundary."""
        result = skill.validate_path_operation("/tmp/evil/path", "read")
        if not result.allowed:
            assert "workspace" in result.reason.lower() or "outside" in result.reason.lower()


# ===========================================================================
# Test: Path traversal attack prevention
# ===========================================================================


class TestPathTraversalPrevention:
    """Tests that path traversal attacks (../) are blocked."""

    def test_path_traversal_is_blocked(
        self, skill: PermissionValidationSkill
    ) -> None:
        """../../ traversal that escapes workspace is blocked."""
        # Build a path that looks like it's inside workspace but traverses out
        traversal = os.path.join(_WORKSPACE, "session1", "..", "..", "..", "etc", "passwd")
        result = skill.validate_path_operation(traversal, "read")
        # os.path.realpath() resolves the ../ so this resolves to /etc/passwd
        assert result.allowed is False

    def test_workspace_subdir_path_is_allowed(
        self, skill: PermissionValidationSkill
    ) -> None:
        """Deep subdirectory inside workspace is allowed."""
        deep = os.path.join(_WORKSPACE, "a", "b", "c", "d", "file.csv")
        result = skill.validate_path_operation(deep, "read")
        assert result.allowed is True


# ===========================================================================
# Test: _is_within_workspace — separator-aware prefix matching
# ===========================================================================


class TestIsWithinWorkspace:
    """Tests for PermissionValidationSkill._is_within_workspace()."""

    def test_exact_workspace_root_is_within(
        self, skill: PermissionValidationSkill
    ) -> None:
        """The workspace root itself is within."""
        # Use skill's resolved workspace root
        resolved = os.path.realpath(_WORKSPACE)
        assert skill._is_within_workspace(resolved) is True

    def test_subdirectory_is_within(self, skill: PermissionValidationSkill) -> None:
        """A subdirectory of workspace is within."""
        subdir = os.path.realpath(os.path.join(_WORKSPACE, "session1"))
        assert skill._is_within_workspace(subdir) is True

    def test_sibling_directory_is_not_within(
        self, skill: PermissionValidationSkill
    ) -> None:
        """A directory that is a prefix match but different path is NOT within.

        Example: /tmp/growth-advisor-backup should NOT be within /tmp/growth-advisor
        """
        workspace = os.path.realpath(_WORKSPACE)
        sibling = workspace + "-backup"  # Same prefix, different directory
        assert skill._is_within_workspace(sibling) is False

    def test_parent_directory_is_not_within(
        self, skill: PermissionValidationSkill
    ) -> None:
        """Parent directory of workspace is NOT within."""
        parent = os.path.realpath(os.path.join(_WORKSPACE, ".."))
        assert skill._is_within_workspace(parent) is False


# ===========================================================================
# Test: validate_session_path
# ===========================================================================


class TestValidateSessionPath:
    """Tests for PermissionValidationSkill.validate_session_path()."""

    def test_path_within_session_is_allowed(
        self, skill: PermissionValidationSkill
    ) -> None:
        """Path within the specified session directory is allowed."""
        session_id = "session-abc123"
        path = os.path.join(_WORKSPACE, session_id, "products.csv")
        result = skill.validate_session_path(path, session_id)
        assert result.allowed is True

    def test_path_in_different_session_is_denied(
        self, skill: PermissionValidationSkill
    ) -> None:
        """Path in a different session's directory is denied."""
        result = skill.validate_session_path(
            os.path.join(_WORKSPACE, "session-xyz999", "data.csv"),
            session_id="session-abc123",
        )
        assert result.allowed is False

    def test_workspace_root_path_is_denied(
        self, skill: PermissionValidationSkill
    ) -> None:
        """A path at workspace root (not in a session dir) is denied."""
        result = skill.validate_session_path(
            os.path.join(_WORKSPACE, "products.csv"),
            session_id="session-abc123",
        )
        assert result.allowed is False


# ===========================================================================
# Test: validate_runtime_privileges
# ===========================================================================


class TestValidateRuntimePrivileges:
    """Tests for PermissionValidationSkill.validate_runtime_privileges()."""

    def test_returns_permission_check_result(
        self, skill: PermissionValidationSkill
    ) -> None:
        """validate_runtime_privileges() returns a PermissionCheckResult."""
        result = skill.validate_runtime_privileges()
        assert isinstance(result, PermissionCheckResult)
        assert result.operation == "privilege_check"
        assert result.checked_path == "<runtime>"

    def test_non_root_is_allowed(self, skill: PermissionValidationSkill) -> None:
        """Non-root processes return allowed=True."""
        # This test will pass if not running as root/admin
        from src.skills.permission_validation import PermissionValidationSkill as PVS
        is_root = PVS._check_is_root()
        result = skill.validate_runtime_privileges()
        if not is_root:
            assert result.allowed is True
        else:
            # If running as root/admin (e.g. in Docker as root), allowed=False is correct
            assert result.allowed is False

    def test_result_has_reason(self, skill: PermissionValidationSkill) -> None:
        """Result always has a non-empty reason."""
        result = skill.validate_runtime_privileges()
        assert len(result.reason) > 0
