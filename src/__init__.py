"""
Autonomous E-commerce Growth Advisor
=====================================
Google × Kaggle AI Agents Capstone

Package structure:
  src.core        — Cross-cutting infrastructure (settings, logging, exceptions, types)
  src.models      — Shared Pydantic data models
  src.config      — ModelProvider & agent configuration registry
  src.mcp         — Process-isolated Filesystem & SQLite MCP daemons
  src.skills      — Stateless, reusable capability modules
  src.agents      — First-class ADK Agent implementations
  src.workflow    — ADK Workflow graph & shared state
  src.ui          — Streamlit web interface

Ref: PROJECT_CONTEXT.md §2 Architecture Overview
"""
