"""
src.ui.dashboard — Main dashboard page layout and rendering routers.
"""

from __future__ import annotations

from typing import Any

import streamlit as st

from src.models.state import GrowthAdvisorState
from src.ui import components as comp
from src.ui.session import (
    KEY_HISTORY,
    KEY_IS_RUNNING,
    KEY_SELECTED_RUN_ID,
    KEY_WORKFLOW_RESULT,
)
from src.ui.sidebar import render_sidebar


def render_main(sqlite_skill: Any, run_workflow_fn: Any) -> None:
    """Render the main content area based on current session state and selected nav."""
    # Orchestrate sidebar layout first
    render_sidebar(run_workflow_fn)

    result = st.session_state.get(KEY_WORKFLOW_RESULT)
    is_running = st.session_state.get(KEY_IS_RUNNING, False)
    selected_run_id = st.session_state.get(KEY_SELECTED_RUN_ID)


    # ── History drill-down mode ──────────────────────────────────────────────
    if selected_run_id is not None and result is None:
        render_history_detail(selected_run_id, sqlite_skill)
        return

    # ── Running state ────────────────────────────────────────────────────────
    if is_running:
        st.info("⏳ Analysis pipeline running… This typically takes 20–50 seconds.", icon="🔄")
        return

    # Exception stored as result
    if result is not None and isinstance(result, Exception):
        st.error("Analysis stopped because uploaded files failed validation.")
        comp.render_error_panel(result)
        return

    # GrowthAdvisorState result if successful
    state = None
    if result is not None and not isinstance(result, Exception):
        state = result
        if state.workflow_status == "aborted":
            st.error("Analysis stopped because uploaded files failed validation.")
            comp.render_security_status(state.security_report)
            comp.render_aborted_panel(state)
            comp.render_progress_panel(state.node_trace)
            return

    # ── Routing ──
    if state is None:
        render_welcome()
    else:
        render_success(state)


def render_welcome() -> None:
    """Render the welcome / landing state with direct upload configurator."""
    st.header("🚀 Autonomous Growth Advisor Configurator")
    st.info(
        "To get started, upload the required CSV datasets for your selected analysis type below, "
        "and click **Run Analysis** in the sidebar."
    )

    # Render upload panel directly on welcome/landing screen!
    uploaded_files = comp.render_upload_panel()
    st.session_state["uploaded_files"] = uploaded_files

    st.divider()

    # Architecture diagram
    with st.expander("ℹ️ How It Works — 8-Node AI Pipeline", expanded=False):
        st.markdown(
            """
            | Node | Component | Description |
            |------|-----------|-------------|
            | 1 | 🔒 Trust & Security Advisor | Inbound security gate — validates CSVs, scans for injection |
            | 2 | 🔧 Data Pre-Aggregation | Deterministic schema resolution and file routing |
            | 3 | 🔍 Search Insights Advisor | Analyses search query performance (CTR, zero-results) |
            | 4 | 📦 Inventory Health Advisor | Identifies stockout risks and overstock waste |
            | 5 | 🎯 Promotion Advisor | Evaluates campaign ROI and discount effectiveness |
            | 6 | 🧠 Growth Strategist | Synthesizes cross-domain executive briefing |
            | 7 | 🔒 Outbound Security Gate | Scans AI output before display |
            | 8 | 💾 Persistence | Saves run record and briefing to SQLite |

            Each specialist agent calls **Gemini 2.5 Flash** via the Google ADK.
            All file I/O is sandboxed through the **FilesystemMCP** boundary.
            """
        )

    # Required CSV schemas
    with st.expander("📋 Required CSV Schemas", expanded=False):
        col1, col2 = st.columns(2)
        with col1:
            st.markdown("**products.csv**")
            st.code("product_id, name, category, price, cost", language="text")
            st.markdown("**inventory.csv**")
            st.code(
                "product_id, stock_level, reorder_point,\nlead_time_days, daily_sales_velocity",
                language="text",
            )
        with col2:
            st.markdown("**search_logs.csv**")
            st.code("query, results_count, clicks, conversions, date", language="text")
            st.markdown("**promotions.csv**")
            st.code(
                "promo_id, product_id, discount_pct,\nstart_date, end_date, sales_before, sales_during",
                language="text",
            )


def render_success(state: GrowthAdvisorState) -> None:
    """Render the redesigned growth manager executive dashboard."""
    # Top status banner
    comp.render_security_status(state.security_report)

    # ── FIRST SECTION: Top Metrics & Executive Summary ───────────────────────────
    st.markdown("### Executive Performance")
    comp.render_top_metrics(state)

    # ── SECOND SECTION: Three KPI Cards ───────────────────────────────────────────
    st.markdown("### Domain KPI Health")
    comp.render_kpi_cards(state)

    # ── THIRD SECTION: Flat Tab Layout ────────────────────────────────────────────
    st.markdown("### Strategic Drill-down")
    tab_summary, tab_inv, tab_search, tab_promo, tab_history, tab_system = st.tabs([
        "Executive Summary",
        "Inventory Health",
        "Search Performance",
        "Promotion ROI",
        "Analysis History",
        "System Status"
    ])

    with tab_summary:
        if state.executive_summary:
            comp.render_briefing_viewer(state.executive_summary, state)
        else:
            st.info("No executive briefing was generated for this run.")

    with tab_inv:
        st.markdown("#### Inventory Health Recommendations")
        comp.render_domain_findings(state, "inventory", key_prefix="dashboard_inventory")

    with tab_search:
        st.markdown("#### Search Performance Recommendations")
        comp.render_domain_findings(state, "search", key_prefix="dashboard_search")

    with tab_promo:
        st.markdown("#### Promotion ROI Recommendations")
        comp.render_domain_findings(state, "promotion", key_prefix="dashboard_promotion")

    with tab_history:
        history = st.session_state.get(KEY_HISTORY, [])
        comp.render_tab_history(history, key_prefix="dashboard_history")

    with tab_system:
        st.markdown("#### System Status")
        comp.render_system_status_page(state)


def render_history_detail(run_id: str, sqlite_skill: Any) -> None:
    """Render the drill-down view for a selected historical run."""
    col_back, col_title = st.columns([1, 8])
    with col_back:
        if st.button("← Back", key="history_back"):
            st.session_state[KEY_SELECTED_RUN_ID] = None
            st.rerun()
    with col_title:
        st.subheader(f"📚 Historical Run: {run_id[:8]}…")

    try:
        run_data = sqlite_skill.get_run_with_briefing(run_id)
        recs = sqlite_skill.get_recommendations_for_run(run_id)
    except Exception as exc:
        comp.render_error_panel(exc)
        return

    if run_data is None:
        st.warning(f"Run `{run_id}` not found in the database.", icon="⚠️")
        return

    # Run metadata
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Status", run_data.get("status", "").capitalize())
    c2.metric("Duration", f"{run_data.get('duration_seconds', 0):.1f}s")
    c3.metric("Safety", run_data.get("safety_status", "N/A").upper())
    c4.metric("Date", (run_data.get("timestamp", ""))[:10])

    st.divider()

    tab_brief, tab_recs = st.tabs(["📄 Briefing", "💡 Recommendations"])

    with tab_brief:
        briefing_md = run_data.get("briefing_markdown") or ""
        if briefing_md:
            st.markdown(briefing_md)
            st.download_button(
                "⬇️ Download Briefing",
                data=briefing_md.encode("utf-8"),
                file_name=f"briefing_{run_id[:8]}.md",
                mime="text/markdown",
                key="history_detail_download_briefing"
            )
        else:
            st.info("No briefing was persisted for this run.")

    with tab_recs:
        if recs:
            import json as _json

            import pandas as pd
            rows = []
            for r in recs:
                try:
                    card = _json.loads(r["opportunity_json"])
                except Exception:
                    card = {"title": r.get("opportunity_json", "")}
                rows.append({
                    "Priority": r.get("priority", ""),
                    "Domain": r.get("domain", "").capitalize(),
                    "Title": card.get("title", ""),
                    "Business Impact": card.get("business_impact", card.get("estimated_impact", "")),
                    "Confidence": card.get("confidence", ""),
                })
            df = pd.DataFrame(rows).sort_values("Priority")
            st.dataframe(df, width="stretch", hide_index=True, key="history_detail_recs_dataframe")
        else:
            st.info("No recommendations were persisted for this run.")
