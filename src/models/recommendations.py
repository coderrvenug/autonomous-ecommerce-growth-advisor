"""
src.models.recommendations — Recommendation Card Pydantic Model
================================================================
Defines the RecommendationCard model that all three specialist advisors
(Search, Inventory, Promotion) produce as their primary output.

The card format enforces the PROJECT_CONTEXT.md §1.4 Success Criteria requirement:
  "100% of outputs are presented as concrete business cases
   (Heuristic Opportunity → Estimated Impact → Action Plan)"

Ref: Engineering Plan S3.7
     PROJECT_CONTEXT.md §3 Agent Matrix (output format for specialist agents)
     ADR-002 (Skill 3 — Recommendation Generation)
"""

from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field


class RecommendationCard(BaseModel):
    """
    A structured advisory action card produced by the Recommendation Generation skill.

    Produced by: RecommendationGenerationSkill.generate()
    Consumed by:
      - GrowthAdvisorState.search_findings / inventory_findings / promotion_findings
      - GrowthStrategist.synthesize()
      - ReportFormattingSkill.format_priority_matrix()
      - Streamlit UI recommendation card renderer

    Ref: Engineering Plan S3.7
    """

    recommendation_id: str = Field(
        default_factory=lambda: str(uuid.uuid4()),
        description="Unique identifier for the recommendation card."
    )
    advisor: str = Field(
        description="The name/id of the advisor that generated the recommendation."
    )
    title: str = Field(
        description="Short headline describing the identified growth opportunity."
    )
    domain: Literal["search", "inventory", "promotion"] = Field(
        description="The e-commerce domain this recommendation belongs to."
    )
    evidence: str = Field(
        description=(
            "The identified business problem or pattern detected. "
            "Maps to 'Heuristic Opportunity' in the success criteria format."
        )
    )
    business_impact: str = Field(
        description=(
            "Financial or operational impact estimate expressed in natural language. "
            "Example: 'Estimated $12,400 monthly revenue recovery'."
        )
    )
    action_plan: str = Field(
        description=(
            "Concrete, ordered steps for the growth manager to act on this opportunity. "
            "Maps to 'Action Plan' in the success criteria format."
        )
    )
    priority: int = Field(
        ge=1,
        description=(
            "Priority ranking within the domain. 1 = highest priority. "
            "Used by the Growth Strategist to build the prioritization matrix."
        ),
    )
    confidence: Literal["high", "medium", "low"] = Field(
        description=(
            "LLM confidence in this recommendation based on available data quality. "
            "Displayed in the priority matrix table."
        )
    )

