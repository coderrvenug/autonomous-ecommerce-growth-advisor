"""
src.ui.sidebar — SaaS navigation and sidebar layout logic.
"""

from __future__ import annotations

from typing import Any

import streamlit as st

from src.ui.session import (
    DATASET_KEYS,
    KEY_IS_RUNNING,
    KEY_WORKFLOW_RESULT,
    can_run_analysis,
    get_session_id,
    get_workspace_dir,
    reset_session,
)


def load_demo_data() -> None:
    """Load sample CSV files directly from data/sample/ into the staged workspace."""
    import os
    import shutil
    session_id = get_session_id()
    workspace = get_workspace_dir()
    session_dir = os.path.join(workspace, session_id)
    os.makedirs(session_dir, exist_ok=True)
    demo_dir = os.path.join("data", "sample")

    for key in DATASET_KEYS:
        src_file = os.path.join(demo_dir, f"{key}.csv")
        if os.path.exists(src_file):
            dest_file = os.path.join(session_dir, f"{key}.csv")
            shutil.copy(src_file, dest_file)
            paths = st.session_state.get("uploaded_files", {})
            paths[key] = dest_file
            st.session_state["uploaded_files"] = paths


def render_sidebar(run_workflow_fn: Any) -> None:
    """Render the left sidebar, containing only analysis selectors, file status, and control actions."""
    with st.sidebar:
        # 1. Header
        st.subheader("Autonomous Growth Advisor")

        st.divider()

        # 2. Analysis Type Radio Selector
        st.caption("ANALYSIS TYPE")
        st.radio(
            "Select Analysis Scope",
            options=["Executive", "Inventory", "Search", "Promotions", "Products"],
            key="analysis_type_selector",
            label_visibility="collapsed"
        )

        st.divider()

        # 3. Dataset Status Section
        st.subheader("Dataset Status")
        uploaded = st.session_state.setdefault("uploaded_files", {
            "products": None,
            "inventory": None,
            "search_logs": None,
            "promotions": None
        })

        datasets = [
            ("Products", "products"),
            ("Inventory", "inventory"),
            ("Search Logs", "search_logs"),
            ("Promotions", "promotions")
        ]

        for label, key in datasets:
            is_uploaded = uploaded.get(key) is not None
            with st.container(border=True):
                c1, c2 = st.columns([1, 1])
                c1.write(f"**{label}**")
                if is_uploaded:
                    c2.write("✅ Uploaded")
                else:
                    c2.write("❌ Missing")

        st.divider()

        # 4. Control Buttons Section
        st.subheader("Buttons")
        is_running = st.session_state.get(KEY_IS_RUNNING, False)
        disabled_run = not can_run_analysis() or is_running

        if st.button(
            "Run Analysis",
            width="stretch",
            key="action_run",
            disabled=disabled_run
        ):
            run_workflow_fn(uploaded)
            st.session_state["nav"] = "Dashboard"
            st.rerun()

        if st.button("Load Demo Data", width="stretch", key="action_demo"):
            try:
                load_demo_data()
                st.toast("✅ Demo data loaded successfully", icon="✅")
                st.rerun()
            except Exception as exc:
                st.error(f"Failed to load demo data: {exc}", icon="🚨")

        if st.button("Clear Session", width="stretch", key="action_clear"):
            reset_session()
            st.session_state["nav"] = "Dashboard"
            st.rerun()

        st.divider()

        # 5. System Section
        st.subheader("System")
        result = st.session_state.get(KEY_WORKFLOW_RESULT)
        status_str = "Running" if is_running else ("Success" if result is not None and not isinstance(result, Exception) else "Idle")

        st.text("Current Model: Gemini 2.5 Flash")
        st.text(f"Workflow Status: {status_str}")
