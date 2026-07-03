"""
src.core.types — Domain-Specific Type Aliases
=============================================
Named type aliases that improve function signature clarity and enable
meaningful Mypy error messages.

All aliases are defined using Python 3.11's type system.

Usage:
    from src.core.types import SessionId, RunId, AgentId

Ref: PROJECT_CONTEXT.md §8 Typing (strict Mypy enforcement)
"""

from __future__ import annotations

from typing import Literal, NewType

# ===========================================================================
# Identity types
# Using NewType creates a distinct type that Mypy treats as incompatible with
# the underlying str, preventing accidental ID mix-ups.
# ===========================================================================

SessionId = NewType("SessionId", str)
"""UUID string identifying a single user analysis session."""

RunId = NewType("RunId", str)
"""UUID string identifying a persisted analysis run in SQLite."""

FilePath = NewType("FilePath", str)
"""Absolute path string within the sandboxed workspace directory."""

# ===========================================================================
# Domain literals
# ===========================================================================

DomainName = Literal["search", "inventory", "promotion"]
"""The three e-commerce analysis domains."""

AgentId = Literal[
    "trust_security",
    "search_insights",
    "inventory_health",
    "promotion_advisor",
    "growth_strategist",
]
"""Valid agent identifier strings. Must match agent_config.py constants."""

ModelId = Literal["gemini-2.5-flash", "gemini-2.5-pro"]
"""Approved Gemini model identifiers. Ref: ADR-003."""

SecurityStatus = Literal["pass", "fail"]
"""Security gate assessment result. 'fail' aborts the workflow."""

WorkflowStatus = Literal["running", "aborted", "complete"]
"""Lifecycle status of a workflow execution run."""

RiskTier = Literal["low", "medium", "high", "critical"]
"""Security risk severity classification."""

ConfidenceLevel = Literal["high", "medium", "low"]
"""LLM confidence in a generated recommendation card."""

ROIClassification = Literal["Scale", "Maintain", "Retire"]
"""Promotion ROI strategic action classification. Ref: Engineering Plan S3.4."""

ScanContext = Literal["inbound", "outbound"]
"""
Prompt injection scan context.
'inbound'  — scanning user CSV content before business logic.
'outbound' — scanning generated executive briefing before display.
Ref: ADR-005 Core Security Checks §1 & §2.
"""
