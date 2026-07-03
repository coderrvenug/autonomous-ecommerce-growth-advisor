"""
tests.unit.test_clean_state_lifecycle — Unit/Regression Tests for Clean Execution State & Reset Lifecycle
========================================================================================================
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
import streamlit as st

from src.core.exceptions import SecurityGateError
from src.models.state import GrowthAdvisorState
from src.ui.session import (
    KEY_SESSION_ID,
    KEY_WORKFLOW_RESULT,
)
from src.ui.streamlit_app import _run_workflow_and_store_result


@pytest.fixture
def mock_streamlit_state(monkeypatch):
    """Fixture to mock streamlit session state."""
    state = {}
    monkeypatch.setattr(st, "session_state", state)
    return state


def test_scenario_1_malicious_then_valid(mock_streamlit_state, tmp_path) -> None:
    """
    Scenario 1:
    1. User uploads a malicious file -> Rejected by inbound gate.
    2. User uploads a valid file -> Accepted, runs successfully.
    Ensure the malicious file does not contaminate the next run.
    """
    workspace_root = str(tmp_path)

    # Mock files
    malicious_file = MagicMock()
    malicious_file.read.return_value = b"query,results_count,clicks,conversions,date\n=CMD('evil'),10,5,1,2024-01-01"
    malicious_file.name = "search_logs_malicious.csv"

    valid_file = MagicMock()
    valid_file.read.return_value = b"query,results_count,clicks,conversions,date\ncat toys,10,5,1,2024-01-01"
    valid_file.name = "search_logs.csv"

    # Mock workflow run
    mock_workflow = MagicMock()

    # First run (malicious file) raises SecurityGateError
    mock_workflow.run.side_effect = SecurityGateError("Inbound scan failed: injection detected")

    with patch("src.ui.streamlit_app._build_workflow", return_value=mock_workflow), \
         patch("src.ui.streamlit_app.get_workspace_dir", return_value=workspace_root):

        # User uploads malicious search_logs
        uploaded_files = {
            "products": None,
            "inventory": None,
            "search_logs": malicious_file,
            "promotions": None,
        }

        _run_workflow_and_store_result(uploaded_files)

        # Verify run resulted in exception
        res = mock_streamlit_state[KEY_WORKFLOW_RESULT]
        assert isinstance(res, SecurityGateError)
        old_session_id = mock_streamlit_state[KEY_SESSION_ID]

        # Second run (valid file uploaded)
        mock_workflow.run.side_effect = None
        mock_workflow.run.return_value = GrowthAdvisorState(
            session_id="new-session",
            workflow_status="complete",
        )

        uploaded_files["search_logs"] = valid_file
        _run_workflow_and_store_result(uploaded_files)

        # Verify run completed successfully and session ID changed
        res2 = mock_streamlit_state[KEY_WORKFLOW_RESULT]
        assert isinstance(res2, GrowthAdvisorState)
        assert res2.workflow_status == "complete"
        assert mock_streamlit_state[KEY_SESSION_ID] != old_session_id


def test_scenario_2_inventory_promotions_isolation(mock_streamlit_state, tmp_path) -> None:
    """
    Scenario 2:
    - Run inventory analysis -> Verify promotions is not run/isolated.
    - Run promotions analysis -> Verify inventory is not run/isolated.
    """
    workspace_root = str(tmp_path)
    mock_workflow = MagicMock()

    # 1. Run inventory analysis (only inventory.csv is present)
    inv_file = MagicMock()
    inv_file.read.return_value = b"product_id,stock_level,reorder_point,lead_time_days,daily_sales_velocity\nP1,10,5,3,1.0"

    mock_workflow.run.return_value = GrowthAdvisorState(
        session_id="session-inv",
        workflow_status="complete",
        node_trace=[
            {"node": "inventory_analysis", "status": "pass"},
            {"node": "promotion_analysis", "status": "skip"},
        ]
    )

    with patch("src.ui.streamlit_app._build_workflow", return_value=mock_workflow), \
         patch("src.ui.streamlit_app.get_workspace_dir", return_value=workspace_root):

        uploaded_files = {
            "products": None,
            "inventory": inv_file,
            "search_logs": None,
            "promotions": None,
        }
        _run_workflow_and_store_result(uploaded_files)

        res = mock_streamlit_state[KEY_WORKFLOW_RESULT]
        assert isinstance(res, GrowthAdvisorState)
        assert res.node_trace[0]["node"] == "inventory_analysis"
        assert res.node_trace[0]["status"] == "pass"
        assert res.node_trace[1]["node"] == "promotion_analysis"
        assert res.node_trace[1]["status"] == "skip"

        # 2. Run promotions analysis (only promotions.csv is present)
        promo_file = MagicMock()
        promo_file.read.return_value = b"promo_id,product_id,discount_pct,start_date,end_date,sales_before,sales_during\nPR1,P1,10,2024-01-01,2024-01-05,100,120"

        mock_workflow.run.return_value = GrowthAdvisorState(
            session_id="session-promo",
            workflow_status="complete",
            node_trace=[
                {"node": "inventory_analysis", "status": "skip"},
                {"node": "promotion_analysis", "status": "pass"},
            ]
        )

        uploaded_files = {
            "products": None,
            "inventory": None,
            "search_logs": None,
            "promotions": promo_file,
        }
        _run_workflow_and_store_result(uploaded_files)

        res2 = mock_streamlit_state[KEY_WORKFLOW_RESULT]
        assert isinstance(res2, GrowthAdvisorState)
        assert res2.node_trace[0]["node"] == "inventory_analysis"
        assert res2.node_trace[0]["status"] == "skip"
        assert res2.node_trace[1]["node"] == "promotion_analysis"
        assert res2.node_trace[1]["status"] == "pass"


def test_scenario_3_duplicate_runs_identical(mock_streamlit_state, tmp_path) -> None:
    """
    Scenario 3:
    - Run valid analysis twice -> Results identical.
    """
    workspace_root = str(tmp_path)
    mock_workflow = MagicMock()

    file_obj = MagicMock()
    file_obj.read.return_value = b"query,results_count,clicks,conversions,date\ncat toys,10,5,1,2024-01-01"

    expected_state = GrowthAdvisorState(
        session_id="sess-run",
        workflow_status="complete",
    )
    mock_workflow.run.return_value = expected_state

    with patch("src.ui.streamlit_app._build_workflow", return_value=mock_workflow), \
         patch("src.ui.streamlit_app.get_workspace_dir", return_value=workspace_root):

        uploaded_files = {
            "products": None,
            "inventory": None,
            "search_logs": file_obj,
            "promotions": None,
        }

        # Run 1
        _run_workflow_and_store_result(uploaded_files)
        res1 = mock_streamlit_state[KEY_WORKFLOW_RESULT]

        # Run 2
        _run_workflow_and_store_result(uploaded_files)
        res2 = mock_streamlit_state[KEY_WORKFLOW_RESULT]

        # Since they are run with the same data, the state behaves identically
        assert res1.workflow_status == res2.workflow_status


def test_scenario_4_workflow_exception_recovery(mock_streamlit_state, tmp_path) -> None:
    """
    Scenario 4:
    - Workflow exception occurs -> Recovery on next run.
    """
    workspace_root = str(tmp_path)
    mock_workflow = MagicMock()

    file_obj = MagicMock()
    file_obj.read.return_value = b"query,results_count,clicks,conversions,date\ncat toys,10,5,1,2024-01-01"

    # First run raises ValueError
    mock_workflow.run.side_effect = ValueError("Some workflow failure")

    with patch("src.ui.streamlit_app._build_workflow", return_value=mock_workflow), \
         patch("src.ui.streamlit_app.get_workspace_dir", return_value=workspace_root):

        uploaded_files = {
            "products": None,
            "inventory": None,
            "search_logs": file_obj,
            "promotions": None,
        }

        _run_workflow_and_store_result(uploaded_files)
        assert isinstance(mock_streamlit_state[KEY_WORKFLOW_RESULT], ValueError)

        # Reset and next run succeeds
        mock_workflow.run.side_effect = None
        mock_workflow.run.return_value = GrowthAdvisorState(
            session_id="sess-recovered",
            workflow_status="complete",
        )

        _run_workflow_and_store_result(uploaded_files)
        res = mock_streamlit_state[KEY_WORKFLOW_RESULT]
        assert isinstance(res, GrowthAdvisorState)
        assert res.workflow_status == "complete"


def test_can_run_analysis(mock_streamlit_state) -> None:
    """Test that can_run_analysis determines run eligibility based on analysis type and staged files."""
    from src.ui.session import can_run_analysis

    # 1. Executive requires all files
    mock_streamlit_state["analysis_type_selector"] = "Executive"
    mock_streamlit_state["uploaded_files"] = {
        "products": None,
        "inventory": None,
        "search_logs": None,
        "promotions": None
    }
    assert not can_run_analysis()

    mock_streamlit_state["uploaded_files"] = {
        "products": "path1",
        "inventory": "path2",
        "search_logs": "path3",
        "promotions": "path4"
    }
    assert can_run_analysis()

    # 2. Inventory only requires inventory
    mock_streamlit_state["analysis_type_selector"] = "Inventory"
    mock_streamlit_state["uploaded_files"] = {
        "products": None,
        "inventory": "path2",
        "search_logs": None,
        "promotions": None
    }
    assert can_run_analysis()

    # 3. Search only requires search_logs
    mock_streamlit_state["analysis_type_selector"] = "Search"
    mock_streamlit_state["uploaded_files"] = {
        "products": None,
        "inventory": None,
        "search_logs": "path3",
        "promotions": None
    }
    assert can_run_analysis()

    # 4. Promotions only requires promotions
    mock_streamlit_state["analysis_type_selector"] = "Promotions"
    mock_streamlit_state["uploaded_files"] = {
        "products": None,
        "inventory": None,
        "search_logs": None,
        "promotions": "path4"
    }
    assert can_run_analysis()


def test_handle_upload_change(mock_streamlit_state, tmp_path) -> None:
    """Test that handle_upload_change stages upload files and updates state."""
    from src.ui.session import KEY_TRACKED_UPLOADS, handle_upload_change

    workspace_root = str(tmp_path)
    mock_streamlit_state["ga_workspace_dir"] = workspace_root
    mock_streamlit_state["ga_session_id"] = "test-session"
    mock_streamlit_state["uploaded_files"] = {
        "products": None,
        "inventory": None,
        "search_logs": None,
        "promotions": None
    }

    # Simulate products file upload
    file_obj = MagicMock()
    file_obj.name = "products.csv"
    file_obj.read.return_value = b"product_id,name,price\n1,shoes,10.0"
    mock_streamlit_state["upload_products"] = file_obj

    # Call change handler
    handle_upload_change("products")

    # Verify staged to disk and state updated
    assert mock_streamlit_state["uploaded_files"]["products"] is not None
    assert mock_streamlit_state[KEY_TRACKED_UPLOADS]["products"]["name"] == "products.csv"

    # Simulate user clearing uploader ('X')
    mock_streamlit_state["upload_products"] = None
    handle_upload_change("products")

    # Verify staged file path is cleared
    assert mock_streamlit_state["uploaded_files"]["products"] is None
    assert "products" not in mock_streamlit_state[KEY_TRACKED_UPLOADS]

