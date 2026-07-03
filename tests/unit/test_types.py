"""
tests.unit.test_types — Unit Tests for src.core.types
======================================================
Verifies that NewType constructors work correctly and that Literal type
aliases have the expected values.

Ref: Engineering Plan S1.1 | src.core.types
"""

from __future__ import annotations

from src.core.types import (
    AgentId,
    ConfidenceLevel,
    DomainName,
    FilePath,
    ModelId,
    RiskTier,
    ROIClassification,
    RunId,
    ScanContext,
    SecurityStatus,
    SessionId,
    WorkflowStatus,
)


class TestNewTypeConstructors:
    """Tests that NewType types are constructable and behave as their base type."""

    def test_session_id_is_string(self) -> None:
        """SessionId is a string at runtime."""
        sid = SessionId("test-uuid-1234")
        assert isinstance(sid, str)
        assert sid == "test-uuid-1234"

    def test_run_id_is_string(self) -> None:
        """RunId is a string at runtime."""
        rid = RunId("run-uuid-5678")
        assert isinstance(rid, str)

    def test_file_path_is_string(self) -> None:
        """FilePath is a string at runtime."""
        fp = FilePath("/tmp/workspace/session/products.csv")
        assert isinstance(fp, str)

    def test_session_id_supports_string_operations(self) -> None:
        """SessionId supports normal string operations."""
        sid = SessionId("test-session-abc")
        assert sid.startswith("test")
        assert len(sid) > 0
        assert "abc" in sid


class TestLiteralTypeAliases:
    """
    Tests that Literal aliases contain the expected set of valid values.
    These are static type checks confirmed at test time via value inspection.
    """

    def test_domain_name_values(self) -> None:
        """DomainName literal includes all three e-commerce domains."""
        # Literal types store their values in __args__
        expected = {"search", "inventory", "promotion"}
        assert set(DomainName.__args__) == expected  # type: ignore[attr-defined]

    def test_agent_id_values(self) -> None:
        """AgentId literal includes all five agent identifiers."""
        expected = {
            "trust_security",
            "search_insights",
            "inventory_health",
            "promotion_advisor",
            "growth_strategist",
        }
        assert set(AgentId.__args__) == expected  # type: ignore[attr-defined]

    def test_model_id_values(self) -> None:
        """ModelId literal includes approved Gemini model identifiers."""
        args = set(ModelId.__args__)  # type: ignore[attr-defined]
        assert "gemini-2.5-flash" in args
        assert "gemini-2.5-pro" in args

    def test_security_status_values(self) -> None:
        """SecurityStatus literal is exactly {'pass', 'fail'}."""
        assert set(SecurityStatus.__args__) == {"pass", "fail"}  # type: ignore[attr-defined]

    def test_workflow_status_values(self) -> None:
        """WorkflowStatus literal covers all three lifecycle states."""
        assert set(WorkflowStatus.__args__) == {"running", "aborted", "complete"}  # type: ignore[attr-defined]

    def test_risk_tier_values(self) -> None:
        """RiskTier literal includes all four risk levels."""
        expected = {"low", "medium", "high", "critical"}
        assert set(RiskTier.__args__) == expected  # type: ignore[attr-defined]

    def test_confidence_level_values(self) -> None:
        """ConfidenceLevel literal covers three levels."""
        expected = {"high", "medium", "low"}
        assert set(ConfidenceLevel.__args__) == expected  # type: ignore[attr-defined]

    def test_roi_classification_values(self) -> None:
        """ROIClassification literal covers three strategic actions."""
        expected = {"Scale", "Maintain", "Retire"}
        assert set(ROIClassification.__args__) == expected  # type: ignore[attr-defined]

    def test_scan_context_values(self) -> None:
        """ScanContext literal covers inbound and outbound."""
        assert set(ScanContext.__args__) == {"inbound", "outbound"}  # type: ignore[attr-defined]
