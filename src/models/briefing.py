"""
src.models.briefing — Executive Briefing Pydantic Model
=========================================================
Defines the ExecutiveBriefing model produced by the Growth Strategist agent
as the final synthesized output of the workflow.

Ref: Engineering Plan S5.5
     PROJECT_CONTEXT.md §3 Agent Matrix (Growth Strategist output format)
     ADR-004 (Persisted: generated Markdown executive summaries)
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class ExecutiveBriefing(BaseModel):
    """
    The final synthesized Executive Growth Briefing produced by the Growth Strategist.

    Produced by: GrowthStrategist.synthesize()
    Consumed by:
      - GrowthAdvisorState.executive_briefing
      - SQLiteMCPSkill.save_briefing() (persisted to database)
      - Streamlit UI briefing renderer

    Ref: Engineering Plan S5.5 | ADR-004 (Persistence Scope)
    """

    session_id: str = Field(
        description="The unique session ID for this analysis run."
    )
    timestamp: str = Field(
        description="ISO 8601 timestamp of when the briefing was generated."
    )
    total_recommendations: int = Field(
        ge=0,
        description="Total number of recommendation cards across all three domains.",
    )
    priority_matrix_markdown: str = Field(
        description=(
            "Markdown-formatted prioritization matrix table produced by ReportFormattingSkill. "
            "Columns: Priority | Domain | Title | Est. Impact | Confidence"
        )
    )
    narrative: str = Field(
        description=(
            "LLM-authored executive narrative synthesizing the growth opportunities "
            "and strategic context. Produced by the Growth Strategist's Gemini call."
        )
    )
    full_markdown: str = Field(
        description=(
            "Complete Markdown briefing document combining the priority matrix "
            "and narrative. This is the content persisted to SQLite and rendered in the UI."
        )
    )
