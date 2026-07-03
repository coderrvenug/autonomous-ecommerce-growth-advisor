"""
src.workflow — ADK Workflow Graph & Shared State
=================================================
Contains the deterministic 8-node sequential ADK Workflow that orchestrates
the five specialist agents and enforces all routing rules.

Modules:
  growth_workflow  — GrowthAdvisorWorkflow (complete 8-node coordinator)

Node sequence (Ref: PROJECT_CONTEXT.md §5 Execution Sequence):
  Node 1: Inbound Security Gate    (Trust & Security Advisor)
  Node 2: Data Pre-Aggregation     (Deterministic Pandas)
  Node 3: Search Analysis          (Search Insights Advisor)
  Node 4: Inventory Analysis       (Inventory Health Advisor)
  Node 5: Promotion Analysis       (Promotion Advisor)
  Node 6: Strategic Synthesis      (Growth Strategist)
  Node 7: Outbound Security Gate   (Trust & Security Advisor)
  Node 8: Persistence              (SQLite MCP)

Ref: ADR-001 (Programmatic Coordinator)
     IMPLEMENTATION_PLAN.md §8 Workflow Implementation Plan
"""

from src.workflow.growth_workflow import GrowthAdvisorWorkflow

__all__ = ["GrowthAdvisorWorkflow"]
