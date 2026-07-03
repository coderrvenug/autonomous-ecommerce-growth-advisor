"""
src.models — Shared Pydantic Data Models
=========================================
Central location for all shared data contracts used across agents, skills,
and the workflow graph. Importing from this package guarantees type consistency.

Modules:
  security         — SecurityAssessment, InjectionScanResult, PermissionCheckResult
  recommendations  — RecommendationCard
  briefing         — ExecutiveBriefing
  state            — GrowthAdvisorState (workflow shared state)

Ref: Engineering Plan §Appendix B (Pydantic Model Dependency Graph)
"""

from src.models.briefing import ExecutiveBriefing
from src.models.recommendations import RecommendationCard
from src.models.security import (
    InjectionScanResult,
    PermissionCheckResult,
    SecurityAssessment,
)
from src.models.state import GrowthAdvisorState

__all__ = [
    "ExecutiveBriefing",
    "GrowthAdvisorState",
    "InjectionScanResult",
    "PermissionCheckResult",
    "RecommendationCard",
    "SecurityAssessment",
]
