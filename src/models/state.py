"""
src.models.state — Workflow Shared State Model
================================================
Defines GrowthAdvisorState — the central data container passed between all
8 nodes of the ADK Workflow graph. Every state key is owned by exactly one
producing node and read by downstream nodes.

State key ownership:
  session_id             → Set by workflow entry (Node 0 — initialization)
  uploaded_file_paths    → Set by workflow entry
  security_report        → Node 1: Trust & Security Advisor (inbound)
  search_findings        → Node 3: Search Insights Advisor
  inventory_findings     → Node 4: Inventory Health Advisor
  promotion_findings     → Node 5: Promotion Advisor
  executive_summary      → Node 6: Growth Strategist
  persistence_result     → Node 8: Persistence (SQLite MCP returns UUID)
  workflow_status        → Set by _abort() or final Node 8
  node_trace             → Appended by every node (observability)

Ref: Engineering Plan S6.1
     IMPLEMENTATION_PLAN.md §8.1 State Definition
     PROJECT_CONTEXT.md §2 Architecture Overview
     ADR-001 (shared state keys: state.search_findings etc.)
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from src.models.briefing import ExecutiveBriefing
from src.models.recommendations import RecommendationCard
from src.models.security import SecurityAssessment


class GrowthAdvisorState(BaseModel):
    """
    Shared state container for the ADK Workflow graph.

    Passed sequentially through all 8 workflow nodes. Each node reads its
    required inputs from state keys produced by earlier nodes and writes its
    outputs to designated state keys.

    The node_trace list enables the Streamlit observability side-panel
    (TSK-4.2) to display per-node execution details.

    Ref: Engineering Plan S6.1 | IMPLEMENTATION_PLAN.md §8.1 | ADR-001
    """

    # ---------------------------------------------------------------------------
    # Session Identity (set at workflow initialization)
    # ---------------------------------------------------------------------------
    session_id: str = Field(
        description="UUID identifying the current analysis session."
    )
    uploaded_file_paths: list[str] = Field(
        default_factory=list,
        description="Absolute paths to the four uploaded CSV files within the workspace.",
    )

    # ---------------------------------------------------------------------------
    # Node 1 Output: Trust & Security Advisor (Inbound Gate)
    # ---------------------------------------------------------------------------
    security_report: SecurityAssessment | None = Field(
        default=None,
        description="Security report from the inbound gate. None until Node 1 completes.",
    )

    # ---------------------------------------------------------------------------
    # Node 3 Output: Search Insights Advisor
    # ---------------------------------------------------------------------------
    search_findings: list[RecommendationCard] = Field(
        default_factory=list,
        description="Search opportunity recommendation cards. Empty until Node 3 completes.",
    )
    search_health_score: int | None = Field(
        default=None,
        description="Search health score calculated from search logs."
    )
    search_analysed_queries: int | None = Field(
        default=None,
        description="Total search queries analysed."
    )
    search_average_ctr: float | None = Field(
        default=None,
        description="Average CTR of search queries."
    )
    search_average_conversion: float | None = Field(
        default=None,
        description="Average conversion rate of search queries."
    )
    search_top_queries: list[str] = Field(
        default_factory=list,
        description="Top-performing search queries."
    )

    # ---------------------------------------------------------------------------
    # Node 4 Output: Inventory Health Advisor
    # ---------------------------------------------------------------------------
    inventory_findings: list[RecommendationCard] = Field(
        default_factory=list,
        description="Inventory health recommendation cards. Empty until Node 4 completes.",
    )

    # ---------------------------------------------------------------------------
    # Node 5 Output: Promotion Advisor
    # ---------------------------------------------------------------------------
    promotion_findings: list[RecommendationCard] = Field(
        default_factory=list,
        description="Promotion ROI recommendation cards. Empty until Node 5 completes.",
    )

    # ---------------------------------------------------------------------------
    # Node 6 Output: Growth Strategist
    # ---------------------------------------------------------------------------
    executive_summary: ExecutiveBriefing | None = Field(
        default=None,
        description="Synthesized executive summary. None until Node 6 completes.",
    )

    # ---------------------------------------------------------------------------
    # Node 8 Output: Persistence
    # ---------------------------------------------------------------------------
    persistence_result: str | None = Field(
        default=None,
        description="SQLite run ID returned after persistence. None until Node 8 completes.",
    )

    # ---------------------------------------------------------------------------
    # Workflow Control
    # ---------------------------------------------------------------------------
    workflow_status: Literal["running", "aborted", "complete"] = Field(
        default="running",
        description=(
            "'running' during execution, 'aborted' if any security gate fails, "
            "'complete' after successful Node 8 persistence."
        ),
    )

    # ---------------------------------------------------------------------------
    # Observability Trace (Ref: TSK-4.2, IMPLEMENTATION_PLAN.md §8.3)
    # ---------------------------------------------------------------------------
    node_trace: list[dict[str, Any]] = Field(
        default_factory=list,
        description=(
            "Execution trace entries appended by each node. "
            "Schema per entry: {node, agent, status, duration_ms, input_keys, output_keys}. "
            "Consumed by the Streamlit agent trace visualization panel."
        ),
    )
