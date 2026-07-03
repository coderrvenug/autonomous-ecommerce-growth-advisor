"""
src.agents — First-Class ADK Agent Implementations
====================================================
Each agent is a stateful ADK Agent with a system prompt and domain expertise.
Agents own business reasoning and synthesis; they delegate calculations and I/O
to skill modules.

Agent roster (Ref: PROJECT_CONTEXT.md §3 Agent Responsibility Matrix | ADR-001):
  TrustSecurityAdvisor  — Trust & Security Advisor (inbound + outbound gate)
  SearchInsightsAdvisor — Search Insights Advisor
  InventoryHealthAdvisor — Inventory Health Advisor
  PromotionAdvisor      — Promotion Advisor
  GrowthStrategist      — Growth Strategist

CONSTRAINT: All five agents use gemini-2.5-flash via ModelProvider (ADR-003).
CONSTRAINT: Agents MUST NOT perform KPI arithmetic — delegate to kpi_calculation.
CONSTRAINT: Agents MUST NOT call open() or sqlite3 directly (ADR-002, ADR-004).
"""

from src.agents.inventory_agent import InventoryHealthAdvisor
from src.agents.promotion_agent import PromotionAdvisor
from src.agents.search_agent import SearchInsightsAdvisor
from src.agents.security_agent import TrustSecurityAdvisor
from src.agents.strategist_agent import GrowthStrategist

__all__ = [
    "TrustSecurityAdvisor",
    "SearchInsightsAdvisor",
    "InventoryHealthAdvisor",
    "PromotionAdvisor",
    "GrowthStrategist",
]
