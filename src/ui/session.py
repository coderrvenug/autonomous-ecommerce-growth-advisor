"""
src.ui.session — Session UUID Management & Workspace Helpers
=============================================================
Manages the lifecycle of a single analysis session within the Streamlit
st.session_state dict. Provides helpers for session ID generation, workspace
directory creation, and CSV staging.

A "session" is the unit of work for one analysis run:
  - Identified by a UUID (session_id)
  - Has a session-scoped directory inside workspace_root
  - Holds the four uploaded CSV file paths

Ref: Engineering Plan S7.1
     PROJECT_CONTEXT.md §6.1 Filesystem MCP (session subdirectory model)
     ADR-006 (Single growth manager session — no auth required)
"""

from __future__ import annotations

import os
import tempfile
import uuid
from typing import Any

import streamlit as st

# ---------------------------------------------------------------------------
# Session state key constants
# ---------------------------------------------------------------------------
KEY_SESSION_ID = "ga_session_id"
KEY_WORKSPACE_DIR = "ga_workspace_dir"
KEY_UPLOADED_PATHS = "uploaded_files"   # dict[str, str]: dataset→path
KEY_WORKFLOW_RESULT = "ga_workflow_result"  # GrowthAdvisorState | None
KEY_IS_RUNNING = "ga_is_running"
KEY_HISTORY = "ga_history"                 # list[dict] from SQLite
KEY_SELECTED_RUN_ID = "ga_selected_run_id"
KEY_TRACKED_UPLOADS = "ga_tracked_uploads"  # dict[str, dict]

# Dataset ordering required by GrowthAdvisorWorkflow
DATASET_KEYS = ["products", "inventory", "search_logs", "promotions"]
DATASET_LABELS = {
    "products":   "📦 Products CSV",
    "inventory":  "🏭 Inventory CSV",
    "search_logs": "🔍 Search Logs CSV",
    "promotions": "🎯 Promotions CSV",
}


def init_session() -> None:
    """
    Initialise all session state keys if not already present.

    Safe to call on every Streamlit script re-run — keys are only set
    if they do not already exist (idempotent).

    Called at the top of every page render in streamlit_app.py.
    """
    defaults: dict[str, Any] = {
        KEY_SESSION_ID: _new_session_id(),
        KEY_WORKSPACE_DIR: _resolve_workspace(),
        KEY_UPLOADED_PATHS: {},
        KEY_WORKFLOW_RESULT: None,
        KEY_IS_RUNNING: False,
        KEY_HISTORY: [],
        KEY_SELECTED_RUN_ID: None,
        KEY_TRACKED_UPLOADS: {},
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def reset_session() -> None:
    """
    Reset the session to begin a new analysis run.

    Clears workflow results and uploaded paths and cleans up the temporary workspace
    directory on disk. Generates a fresh session_id for the new run.
    """
    # 1. Clean up temporary files on disk
    try:
        import shutil
        workspace = get_workspace_dir()
        if os.path.exists(workspace):
            for item in os.listdir(workspace):
                path = os.path.join(workspace, item)
                if os.path.isdir(path):
                    shutil.rmtree(path)
                else:
                    os.remove(path)
    except Exception:
        pass

    st.session_state[KEY_SESSION_ID] = _new_session_id()
    st.session_state[KEY_UPLOADED_PATHS] = {}
    st.session_state[KEY_WORKFLOW_RESULT] = None
    st.session_state[KEY_IS_RUNNING] = False
    st.session_state[KEY_TRACKED_UPLOADS] = {}
    st.session_state["uploader_version"] = st.session_state.get("uploader_version", 0) + 1


def get_session_id() -> str:
    """Return the current session UUID."""
    return str(st.session_state.get(KEY_SESSION_ID, _new_session_id()))


def get_workspace_dir() -> str:
    """Return the workspace root directory (absolute path)."""
    return str(st.session_state.get(KEY_WORKSPACE_DIR, _resolve_workspace()))


def stage_uploaded_file(dataset_key: str, uploaded_file: Any) -> str:
    """
    Write a Streamlit UploadedFile to the session workspace directory.

    Creates the session subdirectory if needed and writes the file bytes
    to: <workspace_dir>/<session_id>/<dataset_key>.csv

    Args:
        dataset_key:   One of 'products', 'inventory', 'search_logs', 'promotions'.
        uploaded_file: Streamlit UploadedFile object.

    Returns:
        Absolute path to the staged file.
    """
    session_id = get_session_id()
    workspace = get_workspace_dir()
    session_dir = os.path.join(workspace, session_id)
    os.makedirs(session_dir, exist_ok=True)

    dest_path = os.path.join(session_dir, f"{dataset_key}.csv")
    try:
        uploaded_file.seek(0)
    except Exception:
        pass
    file_bytes = uploaded_file.read()
    with open(dest_path, "wb") as fh:
        fh.write(file_bytes)

    # Track in session state
    paths = st.session_state.get(KEY_UPLOADED_PATHS, {})
    paths[dataset_key] = dest_path
    st.session_state[KEY_UPLOADED_PATHS] = paths

    return dest_path


def get_uploaded_file_paths() -> list[str]:
    """
    Return the four staged CSV paths in the required workflow order.

    Order: [products, inventory, search_logs, promotions]
    This matches GrowthAdvisorWorkflow._get_file_path() index expectations.

    Returns:
        List of 4 absolute paths (empty string for files not uploaded yet).
    """
    paths = st.session_state.get(KEY_UPLOADED_PATHS, {})
    return [paths.get(k, "") for k in DATASET_KEYS]


def can_run_analysis() -> bool:
    """
    Authoritative helper function to check if the analysis can be run
    based on the selected analysis type and uploaded files.
    """
    analysis_type = st.session_state.get("analysis_type_selector", "Executive")
    uploaded = st.session_state.get("uploaded_files", {})

    if analysis_type == "Inventory":
        return uploaded.get("inventory") is not None
    elif analysis_type == "Search":
        return uploaded.get("search_logs") is not None
    elif analysis_type == "Promotions":
        return uploaded.get("promotions") is not None
    elif analysis_type == "Executive":
        return all(uploaded.get(k) is not None for k in ["products", "inventory", "search_logs", "promotions"])
    return False


def all_files_uploaded() -> bool:
    """Return True when all four CSV datasets have been staged."""
    uploaded = st.session_state.get("uploaded_files", {})
    return all(uploaded.get(k) is not None for k in DATASET_KEYS)


def any_analysis_files_uploaded() -> bool:
    """Return True when at least one core analysis CSV has been staged."""
    uploaded = st.session_state.get("uploaded_files", {})
    return any(uploaded.get(k) is not None for k in ["inventory", "search_logs", "promotions"])


def _new_session_id() -> str:
    """Generate a new UUID4 session ID."""
    return str(uuid.uuid4())


def _resolve_workspace() -> str:
    """
    Determine the workspace root directory.

    Priority order:
      1. WORKSPACE_DIR env var (set via Settings)
      2. /tmp/growth-advisor (default per settings.py)
      3. System temp directory fallback

    The directory is created if it doesn't exist.
    """
    workspace = os.environ.get("WORKSPACE_DIR", "")
    if not workspace:
        workspace = os.path.join(tempfile.gettempdir(), "growth-advisor")
    os.makedirs(workspace, exist_ok=True)
    return workspace


def handle_upload_change(key: str) -> None:
    """
    Callback triggered when st.file_uploader for a dataset changes.
    Stages the new upload or deletes the staged file on deletion.
    """
    import os
    widget_map = {
        "products": "upload_products",
        "inventory": "upload_inventory",
        "search_logs": "upload_search",
        "promotions": "upload_promotions"
    }
    widget_key = widget_map.get(key)
    if not widget_key or widget_key not in st.session_state:
        return

    file_obj = st.session_state[widget_key]
    uploaded_files = st.session_state.setdefault("uploaded_files", {
        "products": None,
        "inventory": None,
        "search_logs": None,
        "promotions": None
    })
    tracked = st.session_state.setdefault(KEY_TRACKED_UPLOADS, {})

    if file_obj is not None:
        # Stage/replace file on disk
        old_path = uploaded_files.get(key)
        if old_path and os.path.exists(old_path):
            try:
                os.remove(old_path)
            except Exception:
                pass

        try:
            session_id = get_session_id()
            workspace = get_workspace_dir()
            session_dir = os.path.join(workspace, session_id)
            os.makedirs(session_dir, exist_ok=True)
            dest_path = os.path.join(session_dir, f"{key}.csv")

            file_obj.seek(0)
            file_bytes = file_obj.read()
            with open(dest_path, "wb") as fh:
                fh.write(file_bytes)

            uploaded_files[key] = dest_path
            tracked[key] = {"name": file_obj.name, "size": file_obj.size}
            st.session_state[KEY_TRACKED_UPLOADS] = tracked

            # Automatically clear old results/validation cache
            st.session_state[KEY_WORKFLOW_RESULT] = None
        except Exception as exc:
            st.error(f"Failed to stage {key}: {exc}")
    else:
        # File cleared/deleted
        old_path = uploaded_files.get(key)
        if old_path and os.path.exists(old_path):
            try:
                os.remove(old_path)
            except Exception:
                pass
        uploaded_files[key] = None
        if key in tracked:
            del tracked[key]
        st.session_state[KEY_TRACKED_UPLOADS] = tracked

        # Automatically clear old results/validation cache
        st.session_state[KEY_WORKFLOW_RESULT] = None
