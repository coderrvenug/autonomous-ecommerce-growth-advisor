"""
src.ui — Streamlit Web Interface
==================================
Contains the Streamlit application, session manager, and reusable component
renderers for the Growth Advisor web UI.

Modules:
  streamlit_app  — Main Streamlit entry point (file upload + workflow trigger)
  session        — Session UUID management and workspace path helpers
  components     — Reusable Streamlit component renderers (all 12 sections)

Running:
    streamlit run src/ui/streamlit_app.py

Ref: Engineering Plan S7.1 – S7.3
     IMPLEMENTATION_PLAN.md §14 Day 4
     ADR-006 (Single growth manager session — no auth required)
"""
