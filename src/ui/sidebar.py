from __future__ import annotations

from typing import Any

import streamlit as st

from src.ui.session import (
    DATASET_KEYS,
    KEY_IS_RUNNING,
    can_run_analysis,
    get_session_id,
    get_workspace_dir,
    start_new_analysis,
)


def load_demo_data() -> None:
    """Load sample CSV files directly from data/sample/ into the staged workspace based on current analysis type."""
    import os
    import shutil
    session_id = get_session_id()
    workspace = get_workspace_dir()
    session_dir = os.path.join(workspace, session_id)
    os.makedirs(session_dir, exist_ok=True)
    demo_dir = os.path.join("data", "sample")

    analysis_type = st.session_state.get("analysis_type", "Executive")
    if analysis_type == "Inventory":
        keys_to_load = ["products", "inventory"]
    elif analysis_type == "Search":
        keys_to_load = ["products", "search_logs"]
    elif analysis_type == "Promotions":
        keys_to_load = ["products", "promotions"]
    else:  # Executive
        keys_to_load = ["products", "inventory", "search_logs", "promotions"]

    for key in DATASET_KEYS:
        if key in keys_to_load:
            src_file = os.path.join(demo_dir, f"{key}.csv")
            if os.path.exists(src_file):
                dest_file = os.path.join(session_dir, f"{key}.csv")
                shutil.copy(src_file, dest_file)
                st.session_state[f"uploaded_{key}"] = dest_file
        else:
            # Clear files and state not required by the active analysis
            st.session_state[f"uploaded_{key}"] = None
            dest_file = os.path.join(session_dir, f"{key}.csv")
            if os.path.exists(dest_file):
                try:
                    os.remove(dest_file)
                except Exception:
                    pass


def render_sidebar(run_workflow_fn: Any) -> None:
    """Render the simplified left sidebar control panel."""
    with st.sidebar:
        # Section 1: Header
        st.subheader("📊 Growth Advisor")
        st.caption("AI-powered Retail Insights")

        st.divider()

        # Section 2: Analysis Type Selection
        options = ["Executive", "Inventory", "Search", "Promotions"]
        st.selectbox(
            "Analysis Type",
            options=options,
            key="analysis_type"
        )

        # Section 3: Primary Action (immediately below selector)
        is_running = st.session_state.get(KEY_IS_RUNNING, False)
        disabled_run = not can_run_analysis() or is_running

        if st.button(
            "Run Analysis",
            key="action_run",
            disabled=disabled_run,
            type="primary",
            use_container_width=True
        ):
            run_workflow_fn()
            st.session_state["nav"] = "Dashboard"
            st.rerun()

        # Section 4: Secondary Actions
        if st.button("Load Sample Data", key="action_demo", use_container_width=True):
            try:
                load_demo_data()
                st.toast("✅ Demo data loaded successfully", icon="✅")
                st.rerun()
            except Exception as exc:
                st.error(f"Failed to load demo data: {exc}", icon="🚨")

        if st.button("Start New Analysis", key="action_clear", use_container_width=True):
            st.session_state["nav"] = "Dashboard"
            start_new_analysis()
