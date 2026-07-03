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
from src.ui.dashboard import render_main
from src.ui.session import (
    KEY_HISTORY,
    KEY_IS_RUNNING,
    KEY_UPLOADED_PATHS,
    KEY_WORKFLOW_RESULT,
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
# Application entry point
# ===========================================================================


def main() -> None:
    """
    Main Streamlit application entry point.

    Call order:
      1. init_session()        — ensure all session state keys exist
      2. render_sidebar()      — file uploads + run button + history
      3. render_main()         — analysis results / welcome

    Ref: Engineering Plan S7.1–S7.3
    """
    # 1. Initialise session state
    init_session()

    # 2. Main content area
    sqlite_skill = _get_sqlite_skill()
    render_main(sqlite_skill, _run_workflow_and_store_result)


# Run when invoked directly or via `streamlit run`
main()
