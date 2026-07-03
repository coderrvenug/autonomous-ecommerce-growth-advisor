"""
tests.unit.test_exceptions — Unit Tests for src.core.exceptions
================================================================
Verifies that every exception class in the hierarchy:
  - Is constructable with its expected parameters
  - Inherits from the correct parent class
  - Stores domain-specific attributes correctly
  - Can be caught by the base GrowthAdvisorError handler

Ref: Engineering Plan S1.1 | src.core.exceptions
"""

from __future__ import annotations

import pytest

from src.core.exceptions import (
    ConfigurationError,
    CSVInjectionError,
    CSVSchemaError,
    GrowthAdvisorError,
    MCPConnectionError,
    ModelProviderError,
    PermissionViolationError,
    PersistenceError,
    PromptInjectionError,
    SecurityViolationError,
    WorkflowAbortError,
)


class TestGrowthAdvisorError:
    """Tests for the base exception class."""

    def test_basic_construction(self) -> None:
        """GrowthAdvisorError constructs with a message."""
        exc = GrowthAdvisorError("test message")
        assert str(exc) == "test message"
        assert exc.message == "test message"
        assert exc.context == {}

    def test_with_context(self) -> None:
        """GrowthAdvisorError stores context dict."""
        ctx = {"key": "value", "count": 42}
        exc = GrowthAdvisorError("test", context=ctx)
        assert exc.context == ctx

    def test_is_exception(self) -> None:
        """GrowthAdvisorError is a proper Exception subclass."""
        exc = GrowthAdvisorError("test")
        assert isinstance(exc, Exception)

    def test_repr(self) -> None:
        """__repr__ includes class name and message."""
        exc = GrowthAdvisorError("test message")
        assert "GrowthAdvisorError" in repr(exc)
        assert "test message" in repr(exc)

    def test_can_be_raised_and_caught(self) -> None:
        """GrowthAdvisorError can be raised and caught normally."""
        with pytest.raises(GrowthAdvisorError, match="test message"):
            raise GrowthAdvisorError("test message")


class TestConfigurationError:
    """Tests for ConfigurationError."""

    def test_inherits_from_base(self) -> None:
        """ConfigurationError is a GrowthAdvisorError."""
        exc = ConfigurationError("bad config")
        assert isinstance(exc, GrowthAdvisorError)

    def test_caught_by_base_handler(self) -> None:
        """ConfigurationError is caught by a GrowthAdvisorError handler."""
        with pytest.raises(GrowthAdvisorError):
            raise ConfigurationError("bad config")


class TestSecurityViolationError:
    """Tests for SecurityViolationError and its subclasses."""

    def test_security_violation_has_risk_tier(self) -> None:
        """SecurityViolationError stores risk_tier."""
        exc = SecurityViolationError("violation", risk_tier="high")
        assert exc.risk_tier == "high"

    def test_default_risk_tier_is_high(self) -> None:
        """Default risk_tier is 'high'."""
        exc = SecurityViolationError("violation")
        assert exc.risk_tier == "high"

    def test_inherits_from_base(self) -> None:
        """SecurityViolationError is a GrowthAdvisorError."""
        assert isinstance(SecurityViolationError("v"), GrowthAdvisorError)

    # --- PromptInjectionError ---

    def test_prompt_injection_attributes(self) -> None:
        """PromptInjectionError stores scan_context and detected_pattern."""
        exc = PromptInjectionError(
            "injection detected",
            scan_context="inbound",
            detected_pattern="ignore all instructions",
        )
        assert exc.scan_context == "inbound"
        assert exc.detected_pattern == "ignore all instructions"
        assert exc.risk_tier == "high"

    def test_prompt_injection_inherits_security(self) -> None:
        """PromptInjectionError is a SecurityViolationError."""
        assert isinstance(PromptInjectionError("x"), SecurityViolationError)

    def test_prompt_injection_caught_by_base(self) -> None:
        """PromptInjectionError is caught by GrowthAdvisorError handler."""
        with pytest.raises(GrowthAdvisorError):
            raise PromptInjectionError("injection")

    # --- CSVInjectionError ---

    def test_csv_injection_attributes(self) -> None:
        """CSVInjectionError stores column and row_index."""
        exc = CSVInjectionError("formula found", column="query", row_index=5)
        assert exc.column == "query"
        assert exc.row_index == 5
        assert exc.risk_tier == "medium"

    def test_csv_injection_default_attributes(self) -> None:
        """CSVInjectionError has safe defaults for optional attributes."""
        exc = CSVInjectionError("formula found")
        assert exc.column == ""
        assert exc.row_index == -1

    # --- PermissionViolationError ---

    def test_permission_violation_attributes(self) -> None:
        """PermissionViolationError stores attempted_path and operation."""
        exc = PermissionViolationError(
            "path outside sandbox",
            attempted_path="/etc/passwd",
            operation="read",
        )
        assert exc.attempted_path == "/etc/passwd"
        assert exc.operation == "read"
        assert exc.risk_tier == "critical"

    def test_permission_violation_is_critical(self) -> None:
        """PermissionViolationError always has risk_tier='critical'."""
        exc = PermissionViolationError("violation")
        assert exc.risk_tier == "critical"


class TestCSVSchemaError:
    """Tests for CSVSchemaError."""

    def test_attributes(self) -> None:
        """CSVSchemaError stores dataset_name and missing_columns."""
        exc = CSVSchemaError(
            "missing columns",
            dataset_name="inventory",
            missing_columns=["stock_level", "lead_time_days"],
        )
        assert exc.dataset_name == "inventory"
        assert exc.missing_columns == ["stock_level", "lead_time_days"]

    def test_missing_columns_defaults_to_empty_list(self) -> None:
        """missing_columns defaults to an empty list."""
        exc = CSVSchemaError("error")
        assert exc.missing_columns == []

    def test_inherits_from_base(self) -> None:
        assert isinstance(CSVSchemaError("x"), GrowthAdvisorError)


class TestModelProviderError:
    """Tests for ModelProviderError."""

    def test_attributes(self) -> None:
        """ModelProviderError stores agent_id and model_id."""
        exc = ModelProviderError(
            "LLM failed",
            agent_id="search_insights",
            model_id="gemini-2.5-flash",
        )
        assert exc.agent_id == "search_insights"
        assert exc.model_id == "gemini-2.5-flash"

    def test_default_attributes(self) -> None:
        """agent_id and model_id default to empty strings."""
        exc = ModelProviderError("failed")
        assert exc.agent_id == ""
        assert exc.model_id == ""

    def test_inherits_from_base(self) -> None:
        assert isinstance(ModelProviderError("x"), GrowthAdvisorError)


class TestMCPConnectionError:
    """Tests for MCPConnectionError."""

    def test_attributes(self) -> None:
        """MCPConnectionError stores server_name and tool_name."""
        exc = MCPConnectionError(
            "connection refused",
            server_name="filesystem",
            tool_name="read_file",
        )
        assert exc.server_name == "filesystem"
        assert exc.tool_name == "read_file"

    def test_inherits_from_base(self) -> None:
        assert isinstance(MCPConnectionError("x"), GrowthAdvisorError)


class TestPersistenceError:
    """Tests for PersistenceError."""

    def test_attributes(self) -> None:
        """PersistenceError stores operation and table."""
        exc = PersistenceError("insert failed", operation="insert", table="analysis_runs")
        assert exc.operation == "insert"
        assert exc.table == "analysis_runs"

    def test_default_attributes(self) -> None:
        exc = PersistenceError("failed")
        assert exc.operation == ""
        assert exc.table == ""


class TestWorkflowAbortError:
    """Tests for WorkflowAbortError."""

    def test_attributes(self) -> None:
        """WorkflowAbortError stores failed_node and cause."""
        cause = ValueError("original error")
        exc = WorkflowAbortError(
            "workflow aborted",
            failed_node="inbound_security",
            cause=cause,
        )
        assert exc.failed_node == "inbound_security"
        assert exc.cause is cause

    def test_default_attributes(self) -> None:
        exc = WorkflowAbortError("aborted")
        assert exc.failed_node == ""
        assert exc.cause is None

    def test_inherits_from_base(self) -> None:
        assert isinstance(WorkflowAbortError("x"), GrowthAdvisorError)

    def test_caught_as_growth_advisor_error(self) -> None:
        """WorkflowAbortError is catchable as the base exception."""
        with pytest.raises(GrowthAdvisorError):
            raise WorkflowAbortError("abort")
