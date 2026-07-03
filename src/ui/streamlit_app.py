"""
src.ui.streamlit_app — Main Streamlit Application Entry Point
=============================================================
The single-page Growth Advisor web application. Orchestrates session
management, file uploads, workflow execution, and all UI sections.

Layout (single-page responsive):
  ┌───────────────────────────────────────────────────────────┐
  │                     Header / Masthead                      │
  ├──────────────────────────┬────────────────────────────────┤
  │  LEFT SIDEBAR            │  MAIN CONTENT AREA             │
  │  • Upload Panel          │  • Progress Panel (live)       │
  │  • Run Button            │  • Security Status             │
  │  • New Analysis button   │  • Recommendation Dashboard    │
  │  • History Panel         │  • Executive Briefing          │
  │                          │  • Execution Metrics           │
  └──────────────────────────┴────────────────────────────────┘

Architecture integration:
  - Reads settings from src.core.settings.get_settings()
  - Calls GrowthAdvisorWorkflow.run() for the full 8-node pipeline
  - Reads history from SQLiteMCPSkill.get_history()
  - All file I/O is sandboxed through FilesystemMCPServer

Running:
  streamlit run src/ui/streamlit_app.py
  # or via the project entry point:
  python -m streamlit run src/ui/streamlit_app.py

Ref: Engineering Plan S7.1–S7.3
     IMPLEMENTATION_PLAN.md §14 Day 4 (Streamlit UI)
     ADR-006 (Single growth manager session — no auth required)
     PROJECT_CONTEXT.md §4.2 (UI layer responsibilities)
"""

from __future__ import annotations

import logging
import os
from typing import Any

import streamlit as st

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Page config MUST be the first Streamlit call
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="AI Growth Advisor",
    page_icon="🚀",
    layout="wide",
    initial_sidebar_state="expanded",
    menu_items={
        "Get Help": "https://github.com/google/adk-python",
        "Report a bug": None,
        "About": (
            "**AI-Powered Autonomous E-commerce Growth Advisor**\n\n"
            "Built with Google ADK + Gemini 2.5 Flash.\n"
            "Google × Kaggle AI Agents Capstone 2025."
        ),
    },
)

# ---------------------------------------------------------------------------
# Internal imports (after page config)
# ---------------------------------------------------------------------------
from src.core.settings import get_settings
from src.mcp.filesystem_server import FilesystemMCPServer
from src.mcp.sqlite_server import SQLiteMCPServer
from src.models.state import GrowthAdvisorState
from src.skills.filesystem_mcp import FilesystemMCPSkill
from src.skills.sqlite_mcp import SQLiteMCPSkill
from src.ui import components as comp
from src.ui.session import (
    DATASET_KEYS,
    KEY_HISTORY,
    KEY_IS_RUNNING,
    KEY_SELECTED_RUN_ID,
    KEY_UPLOADED_PATHS,
    KEY_WORKFLOW_RESULT,
    any_analysis_files_uploaded,
    get_session_id,
    get_uploaded_file_paths,
    get_workspace_dir,
    init_session,
    reset_session,
    stage_uploaded_file,
)
from src.workflow.growth_workflow import GrowthAdvisorWorkflow

# ---------------------------------------------------------------------------
# Global CSS (Stripe/Linear dark premium theme)
# ---------------------------------------------------------------------------
st.markdown(
    """
    <style>
    /* ── Global Typography ─────────────────────────────────────────── */
    @import url('https://fonts.googleapis.com/css2?family=Outfit:wght@300;400;500;600;700&display=swap');

    html, body, [class*="css"] {
        font-family: 'Outfit', -apple-system, BlinkMacSystemFont, sans-serif;
    }

    /* ── Premium Dark Background ───────────────────────────────────── */
    .stApp {
        background: #0B0F19;
        color: #F3F4F6;
    }

    /* ── Navigation Sidebar ────────────────────────────────────────── */
    [data-testid="stSidebar"] {
        background: #070A13;
        border-right: 1px solid #1F2937;
    }

    /* ── Cards / Containers ────────────────────────────────────────── */
    [data-testid="stExpander"], div[data-testid="stForm"] {
        background: #0E1322;
        border: 1px solid #1F2937;
        border-radius: 8px;
    }

    /* Custom container padding and alignment */
    .stElementContainer {
        margin-bottom: 1rem;
    }

    /* ── Action Buttons ────────────────────────────────────────────── */
    .stButton > button {
        border-radius: 6px;
        transition: all 0.2s ease-in-out;
    }
    .stButton > button[kind="primary"] {
        background: linear-gradient(135deg, #3B82F6 0%, #2563EB 100%);
        color: #FFFFFF;
        border: none;
        font-weight: 500;
        letter-spacing: 0.2px;
    }
    .stButton > button[kind="primary"]:hover {
        background: linear-gradient(135deg, #60A5FA 0%, #3B82F6 100%);
        transform: translateY(-1px);
        box-shadow: 0 4px 12px rgba(59,130,246,0.3);
    }
    .stButton > button[kind="secondary"] {
        background: #111827;
        color: #D1D5DB;
        border: 1px solid #1F2937;
    }
    .stButton > button[kind="secondary"]:hover {
        background: #1F2937;
        color: #FFFFFF;
    }

    /* ── Upload dropzone ───────────────────────────────────────────── */
    [data-testid="stFileUploaderDropzone"] {
        background: #0E1322;
        border: 2px dashed #1F2937;
        border-radius: 8px;
    }
    [data-testid="stFileUploaderDropzone"]:hover {
        border-color: #3B82F6;
    }

    /* ── Metrics Cards ─────────────────────────────────────────────── */
    [data-testid="stMetric"] {
        background: #0E1322;
        border: 1px solid #1F2937;
        border-radius: 8px;
        padding: 1rem;
    }
    [data-testid="stMetricValue"] {
        color: #F3F4F6;
        font-weight: 600;
    }

    /* ── Tabs ──────────────────────────────────────────────────────── */
    .stTabs [data-baseweb="tab-list"] {
        background: #0E1322;
        border-bottom: 1px solid #1F2937;
    }
    .stTabs [data-baseweb="tab"] {
        color: #9CA3AF;
        font-weight: 500;
    }
    .stTabs [aria-selected="true"] {
        color: #3B82F6;
    }

    /* ── Custom Progress Bars ───────────────────────────────────────── */
    [data-testid="stProgress"] > div > div {
        background: linear-gradient(90deg, #3B82F6, #60A5FA);
    }

    /* ── Custom Scrollbars ──────────────────────────────────────────── */
    ::-webkit-scrollbar {
        width: 6px;
    }
    ::-webkit-scrollbar-track {
        background: #070A13;
    }
    ::-webkit-scrollbar-thumb {
        background: #1F2937;
        border-radius: 3px;
    }
    ::-webkit-scrollbar-thumb:hover {
        background: #3B82F6;
    }

    /* ── Hide Streamlit development chrome ── */
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
    header {visibility: hidden;}
    [data-testid="stHeader"] {display: none;}
    [data-testid="stDecoration"] {display: none;}
    [data-testid="stToolbar"] {display: none;}
    [data-testid="stStatusWidget"] {display: none;}
    </style>
    """,
    unsafe_allow_html=True,
)


# ===========================================================================
# Infrastructure factory helpers
# ===========================================================================


@st.cache_resource  # type: ignore[untyped-decorator]
def _get_filesystem_skill() -> FilesystemMCPSkill:
    """
    Build and cache the FilesystemMCPSkill for the app lifetime.

    Uses st.cache_resource so a single server instance is shared across
    all Streamlit sessions in the process.
    """
    workspace = get_workspace_dir()
    server = FilesystemMCPServer(workspace_root=workspace)
    return FilesystemMCPSkill(server=server)


@st.cache_resource  # type: ignore[untyped-decorator]
def _get_sqlite_skill() -> SQLiteMCPSkill:
    """
    Build and cache the SQLiteMCPSkill for the app lifetime.

    Schema is initialised lazily on first construction.
    """
    try:
        settings = get_settings()
        db_path = settings.sqlite_db_path
    except Exception:
        # Fallback when GEMINI_API_KEY not set (e.g., history panel only)
        workspace = get_workspace_dir()
        db_path = os.path.join(workspace, "advisor.db")
    server = SQLiteMCPServer(db_path=db_path)
    return SQLiteMCPSkill(server=server)


def _build_workflow() -> GrowthAdvisorWorkflow:
    """
    Construct a GrowthAdvisorWorkflow with the current settings.

    A new workflow is constructed per run (not cached) to pick up any
    settings changes between runs.
    """
    from src.config.model_provider import ModelProvider

    settings = get_settings()
    model_provider = ModelProvider(
        api_key=settings.gemini_api_key,
        config_overrides=settings.parsed_model_overrides,
    )
    filesystem_skill = _get_filesystem_skill()
    sqlite_skill = _get_sqlite_skill()

    return GrowthAdvisorWorkflow(
        model_provider=model_provider,
        filesystem_mcp=filesystem_skill,
        sqlite_mcp=sqlite_skill,
        workspace_root=get_workspace_dir(),
    )


# ===========================================================================
# Workflow runner (called from the main button handler)
# ===========================================================================


def _run_workflow_and_store_result(uploaded_files: dict[str, Any]) -> None:
    """
    Execute the GrowthAdvisorWorkflow and store the result in session state.
    Generates a new session ID and stages files dynamically to ensure clean state.
    """
    # Grab old paths first (e.g. demo data)
    old_paths = st.session_state.get(KEY_UPLOADED_PATHS, {})

    # 1. Create a brand-new session ID and clean up old workflow results/states
    reset_session()

    # 2. Stage only the currently uploaded files under the new session ID
    for key, file_obj in uploaded_files.items():
        if file_obj is not None:
            try:
                stage_uploaded_file(key, file_obj)
            except Exception as exc:
                logger.error("Failed to stage %s for new run: %s", key, exc)

    # 3. If no files were staged from uploader, copy old staged paths (demo data)
    new_paths = st.session_state.get(KEY_UPLOADED_PATHS, {})
    if not new_paths and old_paths:
        import shutil
        session_id = get_session_id()
        workspace = get_workspace_dir()
        session_dir = os.path.join(workspace, session_id)
        os.makedirs(session_dir, exist_ok=True)
        for key, old_path in old_paths.items():
            if old_path and os.path.exists(old_path):
                dest_path = os.path.join(session_dir, f"{key}.csv")
                try:
                    shutil.copy(old_path, dest_path)
                    new_paths[key] = dest_path
                except Exception as exc:
                    logger.error("Failed to copy old path %s: %s", old_path, exc)
        st.session_state[KEY_UPLOADED_PATHS] = new_paths

    # 4. Retrieve the clean workspace staged file paths
    session_id = get_session_id()
    file_paths = get_uploaded_file_paths()

    st.session_state[KEY_IS_RUNNING] = True
    st.session_state[KEY_WORKFLOW_RESULT] = None

    try:
        workflow = _build_workflow()
        result: GrowthAdvisorState = workflow.run(session_id, file_paths)
        st.session_state[KEY_WORKFLOW_RESULT] = result
    except Exception as exc:
        st.session_state[KEY_WORKFLOW_RESULT] = exc
    finally:
        st.session_state[KEY_IS_RUNNING] = False


    # Refresh history after successful run
    try:
        skill = _get_sqlite_skill()
        st.session_state[KEY_HISTORY] = skill.get_history(limit=20)
    except Exception:
        pass  # History refresh is non-fatal


# ===========================================================================
# Sidebar
# ===========================================================================


def _load_demo_data() -> None:
    """Load sample CSV files directly from data/sample/ into the staged workspace."""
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
            paths = st.session_state.get(KEY_UPLOADED_PATHS, {})
            paths[key] = dest_file
            st.session_state[KEY_UPLOADED_PATHS] = paths


def _render_sidebar() -> None:
    """Render the professional SaaS navigation sidebar."""
    with st.sidebar:
        # 1. Logo / Branding
        st.markdown("<h2 style='margin-bottom: 0px;'>AI Growth Advisor</h2>", unsafe_allow_html=True)
        st.markdown("<p style='font-size: 0.85rem; color: #8892B0; margin-top: 0px; margin-bottom: 20px;'>Google × Kaggle AI Agents Capstone</p>", unsafe_allow_html=True)

        st.divider()

        # 2. Navigation
        st.markdown("<h4 style='font-size: 0.9rem; letter-spacing: 0.5px; color: #8892B0;'>NAVIGATION</h4>", unsafe_allow_html=True)
        if "nav" not in st.session_state:
            st.session_state["nav"] = "Dashboard"

        nav_items = [
            ("Dashboard", "🏠"),
            ("Growth Analysis", "📈"),
            ("Inventory", "📦"),
            ("Search", "🔍"),
            ("Promotions", "🎯"),
            ("Executive Report", "📄"),
            ("Analysis History", "🕒"),
            ("System Status", "⚙")
        ]

        for label, icon in nav_items:
            is_selected = st.session_state["nav"] == label
            if st.button(
                f"{icon}  {label}",
                key=f"nav_btn_{label}",
                use_container_width=True,
                type="primary" if is_selected else "secondary"
            ):
                st.session_state["nav"] = label
                # Exit drilldown mode when clicking other tabs
                if label != "Analysis History":
                    st.session_state[KEY_SELECTED_RUN_ID] = None
                st.rerun()

        st.divider()

        # 3. Quick Actions
        st.markdown("<h4 style='font-size: 0.9rem; letter-spacing: 0.5px; color: #8892B0;'>QUICK ACTIONS</h4>", unsafe_allow_html=True)

        # Upload CSV action
        if st.button("📤 Upload CSV", use_container_width=True, key="action_upload"):
            st.session_state["nav"] = "Growth Analysis"
            st.rerun()

        # Run Analysis action
        any_up = any_analysis_files_uploaded()
        is_running = st.session_state.get(KEY_IS_RUNNING, False)
        if st.button("▶️ Run Analysis", use_container_width=True, key="action_run", disabled=not any_up or is_running):
            uploaded_files = st.session_state.get("uploaded_files", {})
            _run_workflow_and_store_result(uploaded_files)
            st.session_state["nav"] = "Dashboard"
            st.rerun()

        # Clear Session action
        if st.button("🧹 Clear Session", use_container_width=True, key="action_clear"):
            reset_session()
            st.session_state["nav"] = "Growth Analysis"
            st.rerun()

        st.divider()

        # 4. System Info
        st.markdown("<h4 style='font-size: 0.9rem; letter-spacing: 0.5px; color: #8892B0;'>SYSTEM</h4>", unsafe_allow_html=True)
        result = st.session_state.get(KEY_WORKFLOW_RESULT)
        status_str = "Running" if is_running else ("Success" if result is not None and not isinstance(result, Exception) else "Idle")

        col1, col2 = st.columns(2)
        with col1:
            st.markdown("<p style='font-size: 0.8rem; margin: 0px; color: #8892B0;'>Gemini Model:</p>", unsafe_allow_html=True)
            st.markdown("<p style='font-size: 0.8rem; margin: 0px; color: #8892B0;'>Database:</p>", unsafe_allow_html=True)
            st.markdown("<p style='font-size: 0.8rem; margin: 0px; color: #8892B0;'>Status:</p>", unsafe_allow_html=True)
            st.markdown("<p style='font-size: 0.8rem; margin: 0px; color: #8892B0;'>Version:</p>", unsafe_allow_html=True)
        with col2:
            st.markdown("<p style='font-size: 0.8rem; margin: 0px; font-weight: bold;'>Gemini 2.5 Flash</p>", unsafe_allow_html=True)
            st.markdown("<p style='font-size: 0.8rem; margin: 0px; font-weight: bold;'>Connected (SQLite)</p>", unsafe_allow_html=True)
            st.markdown(f"<p style='font-size: 0.8rem; margin: 0px; font-weight: bold;'>{status_str}</p>", unsafe_allow_html=True)
            st.markdown("<p style='font-size: 0.8rem; margin: 0px; font-weight: bold;'>v1.2.0</p>", unsafe_allow_html=True)


# ===========================================================================
# Main content area
# ===========================================================================


def _render_main() -> None:
    """Render the main content area based on current session state and selected nav."""
    result = st.session_state.get(KEY_WORKFLOW_RESULT)
    is_running = st.session_state.get(KEY_IS_RUNNING, False)
    selected_run_id = st.session_state.get(KEY_SELECTED_RUN_ID)
    nav = st.session_state.get("nav", "Dashboard")

    # ── History drill-down mode ──────────────────────────────────────────────
    if selected_run_id is not None and result is None:
        _render_history_detail(selected_run_id)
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

    # ── Routing based on navigation selection ──
    if nav == "Dashboard":
        if state is None:
            _render_welcome()
        else:
            _render_success(state)

    elif nav == "Growth Analysis":
        st.subheader("📈 Growth Analysis Configurator")
        st.markdown(
            "Upload your store datasets below to execute the AI analysis pipeline. "
            "Once all CSV files are uploaded, click **Run Analysis** in the sidebar."
        )

        # Upload panel
        uploaded_files = comp.render_upload_panel()
        st.session_state["uploaded_files"] = uploaded_files

        # Load Demo Data option
        if st.button("📂 Load Demo Data", help="Quickly load sample files for demonstration", use_container_width=True):
            try:
                _load_demo_data()
                st.toast("✅ Demo data loaded successfully", icon="✅")
                st.rerun()
            except Exception as exc:
                st.error(f"Failed to load demo data: {exc}", icon="🚨")

        # Stage newly uploaded files
        for key, file_obj in uploaded_files.items():
            if file_obj is not None:
                existing = st.session_state.get(KEY_UPLOADED_PATHS, {})
                if key not in existing:
                    try:
                        stage_uploaded_file(key, file_obj)
                        st.toast(f"✅ {key.replace('_', ' ').title()} staged", icon="✅")
                    except Exception as exc:
                        st.error(f"Failed to stage {key}: {exc}", icon="🚨")

    elif nav == "Inventory":
        if state is not None:
            st.subheader("📦 Inventory Health Recommendations")
            comp.render_domain_findings(state, "inventory")
        else:
            st.warning("Please upload datasets and run analysis first to view Inventory findings.")

    elif nav == "Search":
        if state is not None:
            st.subheader("🔍 Search Performance Recommendations")
            comp.render_domain_findings(state, "search")
        else:
            st.warning("Please upload datasets and run analysis first to view Search findings.")

    elif nav == "Promotions":
        if state is not None:
            st.subheader("🎯 Promotion ROI Recommendations")
            comp.render_domain_findings(state, "promotion")
        else:
            st.warning("Please upload datasets and run analysis first to view Promotion findings.")

    elif nav == "Executive Report":
        if state is not None:
            comp.render_executive_report_page(state.executive_summary, state)
        else:
            st.warning("Please upload datasets and run analysis first to view the Executive Report.")

    elif nav == "Analysis History":
        history = st.session_state.get(KEY_HISTORY, [])
        if not history:
            try:
                skill = _get_sqlite_skill()
                history = skill.get_history(limit=20)
                st.session_state[KEY_HISTORY] = history
            except Exception:
                pass
        comp.render_tab_history(history)

    elif nav == "System Status":
        comp.render_system_status_page(state)


def _render_welcome() -> None:
    """Render the welcome / landing state (no analysis yet)."""
    st.header("🚀 Ready to Analyse Your Store")
    st.info(
        "To get started, go to **Growth Analysis** in the navigation menu to upload your store datasets "
        "or load sample demo data, then click **Run Analysis**."
    )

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


def _render_success(state: GrowthAdvisorState) -> None:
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
    tab_summary, tab_inv, tab_search, tab_promo, tab_history = st.tabs([
        "Executive Summary",
        "Inventory Health",
        "Search Performance",
        "Promotion ROI",
        "Analysis History"
    ])

    with tab_summary:
        if state.executive_summary:
            comp.render_briefing_viewer(state.executive_summary, state)
        else:
            st.info("No executive briefing was generated for this run.")

    with tab_inv:
        st.markdown("#### Inventory Health Recommendations")
        comp.render_domain_findings(state, "inventory")

    with tab_search:
        st.markdown("#### Search Performance Recommendations")
        comp.render_domain_findings(state, "search")

    with tab_promo:
        st.markdown("#### Promotion ROI Recommendations")
        comp.render_domain_findings(state, "promotion")

    with tab_history:
        history = st.session_state.get(KEY_HISTORY, [])
        comp.render_tab_history(history)




def _render_history_detail(run_id: str) -> None:
    """Render the drill-down view for a selected historical run."""
    col_back, col_title = st.columns([1, 8])
    with col_back:
        if st.button("← Back", key="history_back"):
            st.session_state[KEY_SELECTED_RUN_ID] = None
            st.rerun()
    with col_title:
        st.subheader(f"📚 Historical Run: {run_id[:8]}…")

    try:
        skill = _get_sqlite_skill()
        run_data = skill.get_run_with_briefing(run_id)
        recs = skill.get_recommendations_for_run(run_id)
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
            st.dataframe(df, use_container_width=True, hide_index=True)
        else:
            st.info("No recommendations were persisted for this run.")


# ===========================================================================
# Application entry point
# ===========================================================================


def main() -> None:
    """
    Main Streamlit application entry point.

    Call order:
      1. init_session()        — ensure all session state keys exist
      2. render_header()       — masthead
      3. _render_sidebar()     — file uploads + run button + history
      4. _render_main()        — analysis results / welcome

    Ref: Engineering Plan S7.1–S7.3
    """
    # 1. Initialise session state
    init_session()

    # 3. Sidebar (uploads, run, history)
    _render_sidebar()

    # 4. Main content area
    _render_main()


# Run when invoked directly or via `streamlit run`
main()
