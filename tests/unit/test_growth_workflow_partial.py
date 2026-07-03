"""
tests.unit.test_growth_workflow_partial — Unit Tests for Partial Analysis in GrowthAdvisorWorkflow
=================================================================================================
"""

from __future__ import annotations

from unittest.mock import MagicMock

from src.ui.session import any_analysis_files_uploaded, get_uploaded_file_paths
from src.workflow.growth_workflow import GrowthAdvisorWorkflow


def test_any_analysis_files_uploaded(monkeypatch) -> None:
    """Proves that any_analysis_files_uploaded behaves correctly based on session_state."""
    import streamlit as st

    from src.ui.session import KEY_UPLOADED_PATHS

    # 1. Empty state
    monkeypatch.setattr(st, "session_state", {})
    assert not any_analysis_files_uploaded()

    # 2. Only products uploaded (not a core analysis file)
    monkeypatch.setattr(st, "session_state", {KEY_UPLOADED_PATHS: {"products": "/path/to/products.csv"}})
    assert not any_analysis_files_uploaded()

    # 3. Core analysis file uploaded
    monkeypatch.setattr(st, "session_state", {KEY_UPLOADED_PATHS: {"search_logs": "/path/to/search_logs.csv"}})
    assert any_analysis_files_uploaded()


def test_get_uploaded_file_paths(monkeypatch) -> None:
    """Proves that get_uploaded_file_paths returns a list of 4 elements with empty strings for missing files."""
    import streamlit as st

    from src.ui.session import KEY_UPLOADED_PATHS

    monkeypatch.setattr(st, "session_state", {
        KEY_UPLOADED_PATHS: {
            "products": "/path/to/products.csv",
            "search_logs": "/path/to/search_logs.csv"
        }
    })

    paths = get_uploaded_file_paths()
    assert len(paths) == 4
    assert paths[0] == "/path/to/products.csv"
    assert paths[1] == ""  # inventory missing
    assert paths[2] == "/path/to/search_logs.csv"
    assert paths[3] == ""  # promotions missing


def test_workflow_runs_partial_analysis() -> None:
    """Proves that GrowthAdvisorWorkflow runs only executed nodes and marks skipped ones in the trace."""
    # Mock dependencies
    model_provider = MagicMock()
    filesystem_mcp = MagicMock()
    sqlite_mcp = MagicMock()
    workspace_root = "/fake/workspace"

    workflow = GrowthAdvisorWorkflow(
        model_provider=model_provider,
        filesystem_mcp=filesystem_mcp,
        sqlite_mcp=sqlite_mcp,
        workspace_root=workspace_root,
    )

    # Mock advisor analyze and security gate checks
    workflow._security_advisor.run_inbound_check = MagicMock()
    workflow._security_advisor.run_outbound_check = MagicMock()
    workflow._search_advisor.analyse = MagicMock(return_value=[])
    workflow._inventory_advisor.analyse = MagicMock()
    workflow._promotion_advisor.analyse = MagicMock()

    # Mock strategist synthesise
    mock_briefing = MagicMock()
    mock_briefing.total_recommendations = 0
    workflow._strategist.synthesise = MagicMock(return_value=mock_briefing)

    # Set up file paths where search_logs is present, others are empty/missing
    uploaded_file_paths = ["/fake/products.csv", "", "/fake/search_logs.csv", ""]

    # Run workflow
    state = workflow.run(
        session_id="sess-partial-test-123",
        uploaded_file_paths=uploaded_file_paths,
    )

    # Assert search analysis was run, inventory and promotions were skipped
    assert state.workflow_status == "complete"

    # Check trace
    search_trace = next((t for t in state.node_trace if t["node"] == "search_analysis"), None)
    inv_trace = next((t for t in state.node_trace if t["node"] == "inventory_analysis"), None)
    promo_trace = next((t for t in state.node_trace if t["node"] == "promotion_analysis"), None)

    assert search_trace is not None
    assert search_trace["status"] == "pass"

    assert inv_trace is not None
    assert inv_trace["status"] == "skipped"

    assert promo_trace is not None
    assert promo_trace["status"] == "skipped"

    # Verify advisors were called / not called
    workflow._search_advisor.analyse.assert_called_once()
    workflow._inventory_advisor.analyse.assert_not_called()
    workflow._promotion_advisor.analyse.assert_not_called()
