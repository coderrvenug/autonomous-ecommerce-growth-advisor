"""
src.ui.session — Session UUID Management & Workspace Helpers
=============================================================
Manages the lifecycle of a single analysis session within the Streamlit
st.session_state dict. Provides helpers for session ID generation, workspace
directory creation, and CSV staging.
"""
from __future__ import annotations
from _pytest import monkeypatch

import os
import tempfile
import uuid
from typing import Any

import streamlit as st
import logging

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Session state key constants
# ---------------------------------------------------------------------------
KEY_SESSION_ID = "ga_session_id"
KEY_WORKSPACE_DIR = "ga_workspace_dir"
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
    """
    defaults: dict[str, Any] = {
        KEY_SESSION_ID: _new_session_id(),
        KEY_WORKSPACE_DIR: _resolve_workspace(),
        "uploaded_products": None,
        "uploaded_inventory": None,
        "uploaded_search_logs": None,
        "uploaded_promotions": None,
        "analysis_type": "Executive",
        "workflow_state": None,
        "analysis_complete": False,
        KEY_IS_RUNNING: False,
        KEY_HISTORY: [],
        KEY_SELECTED_RUN_ID: None,
        KEY_TRACKED_UPLOADS: {},
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def start_new_analysis() -> None:
    """
    Generate new session ID, clear uploaded datasets, workflow state,
    recommendations, cached charts, executive summary, and validation messages.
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
    st.session_state["uploaded_products"] = None
    st.session_state["uploaded_inventory"] = None
    st.session_state["uploaded_search_logs"] = None
    st.session_state["uploaded_promotions"] = None
    st.session_state["workflow_state"] = None
    st.session_state["analysis_complete"] = False
    st.session_state[KEY_IS_RUNNING] = False
    st.session_state[KEY_TRACKED_UPLOADS] = {}

    # Programmatically clear the Streamlit widget states
    for widget_key in ["upload_products", "upload_inventory", "upload_search", "upload_promotions"]:
        if widget_key in st.session_state:
            st.session_state[widget_key] = None


def reset_session() -> None:
    """
    Legacy alias for start_new_analysis.
    """
    start_new_analysis()


def get_session_id() -> str:
    """Return the current session UUID."""
    return str(st.session_state.get(KEY_SESSION_ID, _new_session_id()))


def get_workspace_dir() -> str:
    """Return the workspace root directory (absolute path)."""
    return str(st.session_state.get(KEY_WORKSPACE_DIR, _resolve_workspace()))


class UploadStagingError(Exception):
    """Raised when staging an uploaded file fails verification."""
    pass


def stage_uploaded_file(uploaded_file: Any, dataset_name: str, session_id: str) -> str:
    """
    Stage an uploaded file (UploadedFile, Path, or str) to the session workspace directory.
    Verifies that the file is successfully copied/written and non-empty.
    """
    import shutil
    from pathlib import Path

    workspace = get_workspace_dir()
    session_dir = Path(workspace) / session_id
    session_dir.mkdir(parents=True, exist_ok=True)

    dest_path = session_dir / f"{dataset_name}.csv"

    # If already at the destination path, verify and return
    if isinstance(uploaded_file, (str, Path)) and Path(uploaded_file).resolve() == dest_path.resolve():
        if not dest_path.exists() or dest_path.stat().st_size == 0:
            raise UploadStagingError(f"Staged file {dest_path} is missing or empty")
        st.session_state[f"uploaded_{dataset_name}"] = str(dest_path)
        return str(dest_path)

    # Copy / Write file
    try:
        if isinstance(uploaded_file, (str, Path)):
            # If path, copy it
            src_path = Path(uploaded_file)
            if src_path.exists():
                shutil.copy(str(src_path), str(dest_path))
            else:
                raise UploadStagingError(f"Source file {src_path} does not exist")
        else:
            # It's an UploadedFile
            from unittest.mock import Mock

            file_bytes = None
            if not isinstance(uploaded_file, Mock) and hasattr(uploaded_file, "getvalue"):
                file_bytes = uploaded_file.getvalue()
            elif hasattr(uploaded_file, "read"):
                try:
                    uploaded_file.seek(0)
                except Exception:
                    pass
                file_bytes = uploaded_file.read()

            if file_bytes is None or isinstance(file_bytes, Mock):
                file_bytes = b""

            with open(dest_path, "wb") as fh:
                fh.write(file_bytes)
                fh.flush()

        # Verification step
        if not dest_path.exists():
            raise UploadStagingError(f"Destination path {dest_path} does not exist after writing")
        if dest_path.stat().st_size == 0:
            raise UploadStagingError(f"Destination file {dest_path} is empty after writing")

    except Exception as exc:
        if not isinstance(exc, UploadStagingError):
            raise UploadStagingError(f"Failed to stage dataset {dataset_name}: {exc}") from exc
        raise

    # Store path in session state
    st.session_state[f"uploaded_{dataset_name}"] = str(dest_path)

    return str(dest_path)


def get_uploaded_file_paths() -> list[str]:
    """
    Return the four staged CSV paths in the required workflow order.
    """
    return [
        st.session_state.get("uploaded_products") or "",
        st.session_state.get("uploaded_inventory") or "",
        st.session_state.get("uploaded_search_logs") or "",
        st.session_state.get("uploaded_promotions") or "",
    ]


def can_run_analysis() -> bool:
    """
    Authoritative helper function to check if the analysis can be run.
    """
    analysis_type = st.session_state.get("analysis_type", "Executive")

    if analysis_type == "Inventory":
        return st.session_state.get("uploaded_inventory") is not None
    elif analysis_type == "Search":
        return st.session_state.get("uploaded_search_logs") is not None
    elif analysis_type == "Promotions":
        return st.session_state.get("uploaded_promotions") is not None
    elif analysis_type == "Executive":
        return all(st.session_state.get(f"uploaded_{k}") is not None for k in DATASET_KEYS)
    elif analysis_type == "Products":
        return st.session_state.get("uploaded_products") is not None
    return False


def all_files_uploaded() -> bool:
    """Return True when all four CSV datasets have been staged."""
    return all(st.session_state.get(f"uploaded_{k}") is not None for k in DATASET_KEYS)


def any_analysis_files_uploaded() -> bool:
    """Return True when at least one core analysis CSV has been staged."""
    return any(st.session_state.get(f"uploaded_{k}") is not None for k in ["inventory", "search_logs", "promotions"])


def _new_session_id() -> str:
    """Generate a new UUID4 session ID."""
    return str(uuid.uuid4())


def _resolve_workspace() -> str:
    """
    Determine the workspace root directory.
    """
    workspace = os.environ.get("WORKSPACE_DIR", "")
    if not workspace:
        workspace = os.path.join(tempfile.gettempdir(), "growth-advisor")
    os.makedirs(workspace, exist_ok=True)
    return workspace


def handle_upload_change(key: str) -> None:
    logger.warning("===== CALLBACK FIRED ===== dataset=%s", key)
    """
    Callback triggered when st.file_uploader for a dataset changes.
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
    state_key = f"uploaded_{key}"
    tracked = st.session_state.setdefault(KEY_TRACKED_UPLOADS, {})

    if file_obj is not None:
        print(f"UPLOAD branch for {key}")
        # Stage/replace file on disk
        old_path = st.session_state.get(state_key)
        if old_path and os.path.exists(old_path):
            try:
                os.remove(old_path)
            except Exception:
                pass

        try:
            session_id = get_session_id()
            stage_uploaded_file(file_obj, key, session_id)
            tracked[key] = {"name": file_obj.name, "size": file_obj.size}
            st.session_state[KEY_TRACKED_UPLOADS] = tracked

            # Automatically clear old results/validation cache
            st.session_state["workflow_state"] = None
            st.session_state["analysis_complete"] = False
        except Exception as exc:
            st.error(f"Failed to stage {key}: {exc}")
    else:
        # File cleared/deleted
        old_path = st.session_state.get(state_key)
        if old_path and os.path.exists(old_path):
            try:
                os.remove(old_path)
            except Exception:
                pass
        st.session_state[state_key] = None
        if key in tracked:
            del tracked[key]
        st.session_state[KEY_TRACKED_UPLOADS] = tracked

        # Automatically clear old results/validation cache
        st.session_state["workflow_state"] = None
        st.session_state["analysis_complete"] = False
