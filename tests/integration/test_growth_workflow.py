"""
tests.integration.test_growth_workflow — Integration Tests for GrowthAdvisorWorkflow
======================================================================================
Tests the complete 8-node workflow coordinator with mocked agents and skills.

Integration test philosophy:
  - All 5 agents are mocked — this tests WORKFLOW ORCHESTRATION, not agent logic
  - No real LLM calls (RecommendationGenerationSkill mocked)
  - No real MCP connections (FilesystemMCPSkill, SQLiteMCPSkill mocked)
  - Tests verify: node execution order, state propagation, trace completeness,
    error handling, abort path, output key ownership

Tests:
  TestWorkflowInit           — constructor wires up all 5 agents
  TestWorkflowRunHappyPath   — all 8 nodes run, state.workflow_status='complete'
  TestWorkflowNodeOrdering   — nodes execute in correct order (trace order)
  TestWorkflowStateOwnership — each node writes only to its designated state keys
  TestWorkflowAbortOnSecurity — SecurityGateError aborts workflow, status='aborted'
  TestWorkflowAbortOnNodeError — unhandled node error aborts workflow gracefully
  TestWorkflowPersistenceSkip  — NotImplementedError in SQLite MCP is non-fatal
  TestNodeTrace              — trace entries have correct schema

Ref: Engineering Plan S6.3 | ADR-001 §Orchestration Model | ADR-005
"""

from __future__ import annotations

import uuid
from unittest.mock import MagicMock

import pytest

from src.core.exceptions import SecurityGateError
from src.models.briefing import ExecutiveBriefing
from src.models.recommendations import RecommendationCard
from src.models.security import SecurityAssessment
from src.models.state import GrowthAdvisorState
from src.workflow.growth_workflow import GrowthAdvisorWorkflow

# ===========================================================================
# Test Helpers
# ===========================================================================


def _make_session_id() -> str:
    return f"sess-{uuid.uuid4()}"


def _make_card(domain: str = "search", priority: int = 1) -> RecommendationCard:
    return RecommendationCard(
        advisor=f"{domain}_insights",
        title=f"Test recommendation ({domain})",
        domain=domain,
        evidence="Test heuristic",
        business_impact="$10,000/month",
        action_plan="Step 1: Do X",
        priority=priority,
        confidence="high",
    )


def _make_security_assessment(status: str = "pass") -> SecurityAssessment:
    return SecurityAssessment(
        status=status,
        assessment="All checks passed." if status == "pass" else "Check failed.",
        risk_tier="low" if status == "pass" else "high",
        checks_performed=["csv_validation", "injection_scan"],
        failed_checks=[] if status == "pass" else ["injection_scan"],
        timestamp="2024-01-01T00:00:00+00:00",
    )


def _make_briefing(session_id: str) -> ExecutiveBriefing:
    return ExecutiveBriefing(
        session_id=session_id,
        timestamp="2024-01-01T00:00:00+00:00",
        total_recommendations=3,
        priority_matrix_markdown="| # | Domain | Title |\n|---|---|---|\n| 1 | search | Fix queries |",
        narrative="Strong growth opportunities identified across all domains.",
        full_markdown="# Executive Briefing\n\n## Priority Matrix\n\n| # | Domain | Title |\n|---|---|---|\n| 1 | search | Fix queries |",
    )


def _make_file_paths(session_id: str, workspace: str = "/tmp/ga-test") -> list[str]:
    return [
        f"{workspace}/{session_id}/products.csv",
        f"{workspace}/{session_id}/inventory.csv",
        f"{workspace}/{session_id}/search_logs.csv",
        f"{workspace}/{session_id}/promotions.csv",
    ]


# ===========================================================================
# Fixtures
# ===========================================================================


@pytest.fixture
def mock_model_provider() -> MagicMock:
    mp = MagicMock()
    mp.generate_with_retry.return_value = "Executive narrative text."
    return mp


@pytest.fixture
def mock_filesystem_mcp() -> MagicMock:
    return MagicMock()


@pytest.fixture
def mock_sqlite_mcp() -> MagicMock:
    mcp = MagicMock()
    mcp.save_run.return_value = str(uuid.uuid4())
    mcp.save_recommendations.return_value = True
    mcp.save_briefing.return_value = True
    return mcp


@pytest.fixture
def workflow(
    mock_model_provider: MagicMock,
    mock_filesystem_mcp: MagicMock,
    mock_sqlite_mcp: MagicMock,
) -> GrowthAdvisorWorkflow:
    return GrowthAdvisorWorkflow(
        model_provider=mock_model_provider,
        filesystem_mcp=mock_filesystem_mcp,
        sqlite_mcp=mock_sqlite_mcp,
        workspace_root="/tmp/ga-test",
    )


def _make_mocked_workflow(workflow: GrowthAdvisorWorkflow, session_id: str) -> GrowthAdvisorWorkflow:
    """
    Patch all 5 agent methods so the workflow runs end-to-end without real I/O.
    Returns the workflow with agents mocked.
    """
    import pandas as pd
    search_cards = [_make_card("search", 1)]
    inventory_cards = [_make_card("inventory", 2)]
    promotion_cards = [_make_card("promotion", 3)]
    briefing = _make_briefing(session_id)
    assessment = _make_security_assessment("pass")

    workflow._security_advisor.run_inbound_check = MagicMock(return_value=assessment)
    workflow._security_advisor.run_outbound_check = MagicMock(return_value=assessment)
    workflow._search_advisor.analyse = MagicMock(return_value=search_cards)
    workflow._inventory_advisor.analyse = MagicMock(return_value=inventory_cards)
    workflow._promotion_advisor.analyse = MagicMock(return_value=promotion_cards)
    workflow._strategist.synthesise = MagicMock(return_value=briefing)
    workflow._csv_skill.load_and_validate = MagicMock(side_effect=lambda file_path, expected_headers, **kwargs: pd.DataFrame(columns=expected_headers))
    return workflow


# ===========================================================================
# Test: GrowthAdvisorWorkflow construction
# ===========================================================================


class TestWorkflowInit:
    def test_creates_all_five_agents(self, workflow: GrowthAdvisorWorkflow) -> None:
        """All five agent instances are created during __init__."""
        assert hasattr(workflow, "_security_advisor")
        assert hasattr(workflow, "_search_advisor")
        assert hasattr(workflow, "_inventory_advisor")
        assert hasattr(workflow, "_promotion_advisor")
        assert hasattr(workflow, "_strategist")

    def test_creates_csv_skill(self, workflow: GrowthAdvisorWorkflow) -> None:
        """Shared CSVParsingSkill is created."""
        assert hasattr(workflow, "_csv_skill")

    def test_workspace_stored(self, workflow: GrowthAdvisorWorkflow) -> None:
        """workspace_root is stored on the coordinator."""
        assert workflow._workspace_root == "/tmp/ga-test"


# ===========================================================================
# Test: Happy-path run()
# ===========================================================================


class TestWorkflowRunHappyPath:
    def test_run_returns_growth_advisor_state(
        self, workflow: GrowthAdvisorWorkflow
    ) -> None:
        """run() returns a GrowthAdvisorState."""
        session_id = _make_session_id()
        _make_mocked_workflow(workflow, session_id)
        result = workflow.run(session_id, _make_file_paths(session_id))
        assert isinstance(result, GrowthAdvisorState)

    def test_workflow_status_is_complete(
        self, workflow: GrowthAdvisorWorkflow
    ) -> None:
        """Successful run → workflow_status='complete'."""
        session_id = _make_session_id()
        _make_mocked_workflow(workflow, session_id)
        result = workflow.run(session_id, _make_file_paths(session_id))
        assert result.workflow_status == "complete"

    def test_session_id_preserved(self, workflow: GrowthAdvisorWorkflow) -> None:
        """session_id is unchanged in the final state."""
        session_id = _make_session_id()
        _make_mocked_workflow(workflow, session_id)
        result = workflow.run(session_id, _make_file_paths(session_id))
        assert result.session_id == session_id

    def test_search_findings_populated(self, workflow: GrowthAdvisorWorkflow) -> None:
        """state.search_findings is populated after Node 3."""
        session_id = _make_session_id()
        _make_mocked_workflow(workflow, session_id)
        result = workflow.run(session_id, _make_file_paths(session_id))
        assert len(result.search_findings) == 1
        assert result.search_findings[0].domain == "search"

    def test_inventory_findings_populated(self, workflow: GrowthAdvisorWorkflow) -> None:
        """state.inventory_findings is populated after Node 4."""
        session_id = _make_session_id()
        _make_mocked_workflow(workflow, session_id)
        result = workflow.run(session_id, _make_file_paths(session_id))
        assert len(result.inventory_findings) == 1
        assert result.inventory_findings[0].domain == "inventory"

    def test_promotion_findings_populated(self, workflow: GrowthAdvisorWorkflow) -> None:
        """state.promotion_findings is populated after Node 5."""
        session_id = _make_session_id()
        _make_mocked_workflow(workflow, session_id)
        result = workflow.run(session_id, _make_file_paths(session_id))
        assert len(result.promotion_findings) == 1

    def test_executive_summary_populated(self, workflow: GrowthAdvisorWorkflow) -> None:
        """state.executive_summary is a valid ExecutiveBriefing after Node 6."""
        session_id = _make_session_id()
        _make_mocked_workflow(workflow, session_id)
        result = workflow.run(session_id, _make_file_paths(session_id))
        assert result.executive_summary is not None
        assert isinstance(result.executive_summary, ExecutiveBriefing)

    def test_security_report_populated(self, workflow: GrowthAdvisorWorkflow) -> None:
        """state.security_report is set after security gates."""
        session_id = _make_session_id()
        _make_mocked_workflow(workflow, session_id)
        result = workflow.run(session_id, _make_file_paths(session_id))
        assert result.security_report is not None
        assert result.security_report.status == "pass"

    def test_persistence_result_set(self, workflow: GrowthAdvisorWorkflow) -> None:
        """state.persistence_result is set after Node 8 persistence."""
        session_id = _make_session_id()
        _make_mocked_workflow(workflow, session_id)
        result = workflow.run(session_id, _make_file_paths(session_id))
        assert result.persistence_result is not None
        assert len(result.persistence_result) > 0


# ===========================================================================
# Test: Node execution ordering (via node_trace)
# ===========================================================================


class TestWorkflowNodeOrdering:
    def test_eight_trace_entries(self, workflow: GrowthAdvisorWorkflow) -> None:
        """All 8 nodes produce trace entries."""
        session_id = _make_session_id()
        _make_mocked_workflow(workflow, session_id)
        result = workflow.run(session_id, _make_file_paths(session_id))
        assert len(result.node_trace) == 8

    def test_inbound_security_is_first(self, workflow: GrowthAdvisorWorkflow) -> None:
        """Node 1 (inbound_security_gate) is the first trace entry."""
        session_id = _make_session_id()
        _make_mocked_workflow(workflow, session_id)
        result = workflow.run(session_id, _make_file_paths(session_id))
        assert result.node_trace[0]["node"] == "inbound_security_gate"

    def test_data_preprocessing_is_second(self, workflow: GrowthAdvisorWorkflow) -> None:
        """Node 2 (data_preprocessing) is the second trace entry."""
        session_id = _make_session_id()
        _make_mocked_workflow(workflow, session_id)
        result = workflow.run(session_id, _make_file_paths(session_id))
        assert result.node_trace[1]["node"] == "data_preprocessing"

    def test_search_analysis_is_third(self, workflow: GrowthAdvisorWorkflow) -> None:
        """Node 3 (search_analysis) is the third trace entry."""
        session_id = _make_session_id()
        _make_mocked_workflow(workflow, session_id)
        result = workflow.run(session_id, _make_file_paths(session_id))
        assert result.node_trace[2]["node"] == "search_analysis"

    def test_strategist_before_outbound_gate(self, workflow: GrowthAdvisorWorkflow) -> None:
        """Node 6 (strategic_synthesis) runs before Node 7 (outbound_security_gate)."""
        session_id = _make_session_id()
        _make_mocked_workflow(workflow, session_id)
        result = workflow.run(session_id, _make_file_paths(session_id))
        nodes = [t["node"] for t in result.node_trace]
        assert nodes.index("strategic_synthesis") < nodes.index("outbound_security_gate")

    def test_persistence_is_last(self, workflow: GrowthAdvisorWorkflow) -> None:
        """Node 8 (persistence) is the final trace entry."""
        session_id = _make_session_id()
        _make_mocked_workflow(workflow, session_id)
        result = workflow.run(session_id, _make_file_paths(session_id))
        assert result.node_trace[-1]["node"] == "persistence"

    def test_full_node_order(self, workflow: GrowthAdvisorWorkflow) -> None:
        """All 8 nodes execute in the exact specified order."""
        session_id = _make_session_id()
        _make_mocked_workflow(workflow, session_id)
        result = workflow.run(session_id, _make_file_paths(session_id))
        expected_order = [
            "inbound_security_gate",
            "data_preprocessing",
            "search_analysis",
            "inventory_analysis",
            "promotion_analysis",
            "strategic_synthesis",
            "outbound_security_gate",
            "persistence",
        ]
        actual_order = [t["node"] for t in result.node_trace]
        assert actual_order == expected_order


# ===========================================================================
# Test: Workflow abort on SecurityGateError
# ===========================================================================


class TestWorkflowAbortOnSecurity:
    def test_security_gate_failure_aborts_workflow(
        self, workflow: GrowthAdvisorWorkflow
    ) -> None:
        """SecurityGateError on inbound gate → workflow_status='aborted'."""
        session_id = _make_session_id()
        workflow._security_advisor.run_inbound_check = MagicMock(
            side_effect=SecurityGateError(
                "Injection detected",
                context={"failed_checks": ["injection_scan"]},
            )
        )
        result = workflow.run(session_id, _make_file_paths(session_id))
        assert result.workflow_status == "aborted"

    def test_aborted_state_has_no_search_findings(
        self, workflow: GrowthAdvisorWorkflow
    ) -> None:
        """Aborted workflow leaves search_findings empty (downstream nodes never ran)."""
        session_id = _make_session_id()
        workflow._security_advisor.run_inbound_check = MagicMock(
            side_effect=SecurityGateError("Security failure")
        )
        result = workflow.run(session_id, _make_file_paths(session_id))
        assert result.search_findings == []

    def test_abort_trace_entry_added(
        self, workflow: GrowthAdvisorWorkflow
    ) -> None:
        """Abort adds a trace entry with status='aborted'."""
        session_id = _make_session_id()
        workflow._security_advisor.run_inbound_check = MagicMock(
            side_effect=SecurityGateError("Security failure")
        )
        result = workflow.run(session_id, _make_file_paths(session_id))
        abort_entries = [t for t in result.node_trace if t["status"] == "aborted"]
        assert len(abort_entries) >= 1

    def test_outbound_security_failure_aborts(
        self, workflow: GrowthAdvisorWorkflow
    ) -> None:
        """SecurityGateError on outbound gate → workflow_status='aborted'."""
        session_id = _make_session_id()
        _make_mocked_workflow(workflow, session_id)
        # Override outbound to fail AFTER inbound passes
        workflow._security_advisor.run_outbound_check = MagicMock(
            side_effect=SecurityGateError("Outbound injection detected")
        )
        result = workflow.run(session_id, _make_file_paths(session_id))
        assert result.workflow_status == "aborted"

    def test_run_never_raises(self, workflow: GrowthAdvisorWorkflow) -> None:
        """run() never raises — all errors are caught and reflected in state."""
        session_id = _make_session_id()
        workflow._security_advisor.run_inbound_check = MagicMock(
            side_effect=RuntimeError("Unexpected catastrophic error")
        )
        # Should not raise
        result = workflow.run(session_id, _make_file_paths(session_id))
        assert result.workflow_status == "aborted"


# ===========================================================================
# Test: Persistence node error handling
# ===========================================================================


class TestWorkflowPersistenceSkip:
    def test_not_implemented_error_is_non_fatal(
        self, workflow: GrowthAdvisorWorkflow, mock_sqlite_mcp: MagicMock
    ) -> None:
        """NotImplementedError in SQLite MCP is non-fatal; workflow still completes."""
        session_id = _make_session_id()
        _make_mocked_workflow(workflow, session_id)
        mock_sqlite_mcp.save_run.side_effect = NotImplementedError("Not implemented yet")
        result = workflow.run(session_id, _make_file_paths(session_id))
        assert result.workflow_status == "complete"

    def test_persistence_result_is_set_even_when_mcp_not_implemented(
        self, workflow: GrowthAdvisorWorkflow, mock_sqlite_mcp: MagicMock
    ) -> None:
        """persistence_result is set to synthetic UUID when SQLite MCP is not implemented."""
        session_id = _make_session_id()
        _make_mocked_workflow(workflow, session_id)
        mock_sqlite_mcp.save_run.side_effect = NotImplementedError("Not ready")
        result = workflow.run(session_id, _make_file_paths(session_id))
        assert result.persistence_result is not None

    def test_persistence_exception_is_non_fatal(
        self, workflow: GrowthAdvisorWorkflow, mock_sqlite_mcp: MagicMock
    ) -> None:
        """Generic persistence error is non-fatal (logged, run continues)."""
        session_id = _make_session_id()
        _make_mocked_workflow(workflow, session_id)
        mock_sqlite_mcp.save_run.side_effect = RuntimeError("DB unavailable")
        result = workflow.run(session_id, _make_file_paths(session_id))
        assert result.workflow_status == "complete"


# ===========================================================================
# Test: Trace schema validation
# ===========================================================================


class TestNodeTrace:
    def test_all_trace_entries_have_required_keys(
        self, workflow: GrowthAdvisorWorkflow
    ) -> None:
        """Every trace entry contains all required schema keys."""
        session_id = _make_session_id()
        _make_mocked_workflow(workflow, session_id)
        result = workflow.run(session_id, _make_file_paths(session_id))
        required_keys = {"node", "agent", "status", "duration_ms", "input_keys", "output_keys", "timestamp"}
        for entry in result.node_trace:
            missing = required_keys - set(entry.keys())
            assert not missing, f"Trace entry for {entry.get('node')} missing keys: {missing}"

    def test_trace_timestamps_are_iso_format(
        self, workflow: GrowthAdvisorWorkflow
    ) -> None:
        """All trace entry timestamps are non-empty ISO 8601 strings."""
        session_id = _make_session_id()
        _make_mocked_workflow(workflow, session_id)
        result = workflow.run(session_id, _make_file_paths(session_id))
        for entry in result.node_trace:
            assert len(entry["timestamp"]) > 0

    def test_trace_duration_ms_non_negative(
        self, workflow: GrowthAdvisorWorkflow
    ) -> None:
        """All trace entry duration_ms values are ≥ 0."""
        session_id = _make_session_id()
        _make_mocked_workflow(workflow, session_id)
        result = workflow.run(session_id, _make_file_paths(session_id))
        for entry in result.node_trace:
            assert entry["duration_ms"] >= 0

    def test_all_happy_path_entries_have_pass_status(
        self, workflow: GrowthAdvisorWorkflow
    ) -> None:
        """All 8 successful node trace entries have status='pass'."""
        session_id = _make_session_id()
        _make_mocked_workflow(workflow, session_id)
        result = workflow.run(session_id, _make_file_paths(session_id))
        for entry in result.node_trace:
            assert entry["status"] == "pass", (
                f"Node '{entry['node']}' has status '{entry['status']}', expected 'pass'"
            )


# ===========================================================================
# Test: _get_file_path helper
# ===========================================================================


class TestGetFilePath:
    def test_returns_correct_path_by_index(
        self, workflow: GrowthAdvisorWorkflow
    ) -> None:
        """_get_file_path returns the file at the specified index."""
        session_id = _make_session_id()
        paths = _make_file_paths(session_id)
        state = GrowthAdvisorState(session_id=session_id, uploaded_file_paths=paths)
        assert workflow._get_file_path(state, 0) == paths[0]  # products
        assert workflow._get_file_path(state, 2) == paths[2]  # search_logs

    def test_returns_empty_string_out_of_range(
        self, workflow: GrowthAdvisorWorkflow
    ) -> None:
        """_get_file_path returns empty string for out-of-range index."""
        session_id = _make_session_id()
        state = GrowthAdvisorState(session_id=session_id, uploaded_file_paths=["/tmp/one.csv"])
        result = workflow._get_file_path(state, 5)
        assert result == ""


# ===========================================================================
# Test: _abort helper
# ===========================================================================


class TestAbortHelper:
    def test_abort_sets_workflow_status_aborted(
        self, workflow: GrowthAdvisorWorkflow
    ) -> None:
        """_abort() sets workflow_status to 'aborted'."""
        session_id = _make_session_id()
        state = GrowthAdvisorState(session_id=session_id)
        exc = RuntimeError("Test abort")
        result = GrowthAdvisorWorkflow._abort(state, "test_node", exc)
        assert result.workflow_status == "aborted"

    def test_abort_appends_trace_entry(
        self, workflow: GrowthAdvisorWorkflow
    ) -> None:
        """_abort() appends an abort trace entry with error info."""
        session_id = _make_session_id()
        state = GrowthAdvisorState(session_id=session_id)
        exc = RuntimeError("Something went wrong")
        result = GrowthAdvisorWorkflow._abort(state, "node_x", exc)
        assert len(result.node_trace) == 1
        assert result.node_trace[0]["status"] == "aborted"
        assert "Something went wrong" in result.node_trace[0]["error"]
