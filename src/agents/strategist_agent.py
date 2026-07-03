"""
src.agents.strategist_agent — Growth Strategist
================================================
First-class ADK Agent that synthesises the outputs of all three specialist
advisors into a single prioritised executive briefing.

Responsibilities:
  1. Receive all RecommendationCards from search_findings, inventory_findings,
     and promotion_findings via the workflow state
  2. Use ReportFormattingSkill to build the priority matrix table (deterministic)
  3. Call Gemini via ModelProvider to generate the executive narrative
  4. Assemble the complete ExecutiveBriefing via ReportFormattingSkill.format_executive_briefing_scaffold
  5. Return the completed ExecutiveBriefing for state.executive_briefing

CONSTRAINT: This agent MUST NOT perform KPI arithmetic.
CONSTRAINT: Deterministic formatting MUST use ReportFormattingSkill — never inline Markdown.
CONSTRAINT: The narrative is the ONLY LLM call this agent makes directly.

Owner: Node 6 of the workflow graph
Consumers: GrowthAdvisorWorkflow (workflow.py)

Ref: Engineering Plan S5.5
     PROJECT_CONTEXT.md §3 Agent Matrix (Growth Strategist)
     ADR-001 §5 (agent roster)
     ADR-002 §4 (Report Formatting skill)
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from src.models.briefing import ExecutiveBriefing
from src.models.recommendations import RecommendationCard
from src.skills.report_formatting import ReportFormattingSkill

if TYPE_CHECKING:
    from src.config.model_provider import ModelProvider

logger = logging.getLogger(__name__)

_AGENT_ID = "growth_strategist"

_SYSTEM_PROMPT = (
    "You are the Chief Growth Officer. Your role is to synthesise findings from three specialist "
    "advisors — Inventory Advisor, Search Advisor, and Promotion Advisor — into a single coherent "
    "executive growth briefing suitable for a CEO. You must remove duplicate recommendations, "
    "prioritise recommendations, and identify cross-domain opportunities. Follow these rules:\n"
    "1. Concise, executive, and business-focused tone.\n"
    "2. Never repeat information.\n"
    "3. Maximum 1000 words.\n"
    "4. Required output format. The briefing must include precisely these sections:\n"
    "- Executive Summary\n"
    "- Top 5 Priorities\n"
    "- Quick Wins\n"
    "- High ROI Opportunities\n"
    "- Risks\n"
    "- 30-Day Action Plan\n"
    "- 90-Day Roadmap"
)

# LLM narrative prompt template
_NARRATIVE_PROMPT = """\
You are the Growth Strategist. Synthesise the following prioritised growth opportunities into a \
concise executive briefing narrative (300-500 words).

PRIORITY OPPORTUNITY MATRIX:
{priority_table}

DOMAIN DETAILS:
{domain_sections}

INSTRUCTIONS:
1. Open with the single most important cross-domain growth opportunity.
2. Provide one strategic paragraph per domain (Search, Inventory, Promotions).
3. Identify any cross-domain patterns (e.g., out-of-stock products also missing from search).
4. Close with a 90-day priority action summary (3 bullet points maximum).
5. Write in professional business language — precise, confident, and actionable.
6. Do NOT repeat data verbatim from the table; provide synthesis and strategic context.

Respond with the narrative only. No headers, no markdown — just flowing professional prose.
"""


class GrowthStrategist:
    """
    Growth Strategist — executive synthesis and narrative agent.

    Takes all RecommendationCards from the three specialist agents and produces
    the final ExecutiveBriefing combining a priority matrix and LLM narrative.

    Usage:
        strategist = GrowthStrategist(model_provider=provider)
        briefing = strategist.synthesise(
            session_id=state.session_id,
            search_findings=state.search_findings,
            inventory_findings=state.inventory_findings,
            promotion_findings=state.promotion_findings,
        )

    Ref: Engineering Plan S5.5 | ADR-001 §5 | ADR-002 §4
    """

    def __init__(self, model_provider: "ModelProvider") -> None:
        """
        Args:
            model_provider: ModelProvider for generating the executive narrative.
        """
        self._model_provider = model_provider
        logger.info("GrowthStrategist initialised.")

    # -------------------------------------------------------------------------
    # Public API
    # -------------------------------------------------------------------------

    def synthesise(
        self,
        session_id: str,
        search_findings: list[RecommendationCard],
        inventory_findings: list[RecommendationCard],
        promotion_findings: list[RecommendationCard],
        node_trace: list[dict[str, Any]] | None = None,
    ) -> ExecutiveBriefing:
        """
        Synthesise all domain findings into a complete ExecutiveBriefing.

        Pipeline:
          1. Combine all RecommendationCards and sort by priority
          2. Build priority matrix table via ReportFormattingSkill (deterministic)
          3. Build per-domain sections via ReportFormattingSkill (deterministic)
          4. Generate executive narrative via ModelProvider LLM call
          5. Assemble full Markdown via ReportFormattingSkill.format_executive_briefing_scaffold
          6. Return ExecutiveBriefing Pydantic model

        Args:
          session_id:          Current analysis session UUID.
          search_findings:     RecommendationCards from SearchInsightsAdvisor.
          inventory_findings:  RecommendationCards from InventoryHealthAdvisor.
          promotion_findings:  RecommendationCards from PromotionAdvisor.
          node_trace:          Optional execution trace to detect skipped nodes.

        Returns:
          Fully assembled ExecutiveBriefing model ready for persistence.

        Ref: Engineering Plan S5.5
        """
        all_recommendations = search_findings + inventory_findings + promotion_findings
        total = len(all_recommendations)

        logger.info(
            "GrowthStrategist.synthesise() started. session=%s total_cards=%d "
            "(search=%d inventory=%d promotion=%d)",
            session_id,
            total,
            len(search_findings),
            len(inventory_findings),
            len(promotion_findings),
        )

        timestamp = ReportFormattingSkill.current_iso_timestamp()

        # Step 2: Build deterministic priority matrix table
        priority_table = ReportFormattingSkill.format_priority_matrix(all_recommendations)

        # Step 3: Build per-domain sections for LLM context
        domain_sections = self._build_domain_sections(
            search_findings, inventory_findings, promotion_findings, node_trace
        )

        # Step 4: Generate executive narrative (LLM call)
        narrative = self._generate_narrative(priority_table, domain_sections)

        # Step 5: Assemble full Markdown briefing
        full_markdown = ReportFormattingSkill.format_executive_briefing_scaffold(
            session_id=session_id,
            timestamp=timestamp,
            priority_table=priority_table,
            narrative=narrative,
        )

        briefing = ExecutiveBriefing(
            session_id=session_id,
            timestamp=timestamp,
            total_recommendations=total,
            priority_matrix_markdown=priority_table,
            narrative=narrative,
            full_markdown=full_markdown,
        )

        logger.info(
            "GrowthStrategist.synthesise() complete. session=%s total_recommendations=%d",
            session_id,
            total,
        )
        return briefing

    # -------------------------------------------------------------------------
    # Private: narrative generation and domain section building
    # -------------------------------------------------------------------------

    def _generate_narrative(
        self,
        priority_table: str,
        domain_sections: str,
    ) -> str:
        """
        Generate the LLM executive narrative from the priority matrix and domain details.

        This is the ONLY direct ModelProvider call made by this agent.

        Args:
            priority_table:  Markdown table from ReportFormattingSkill.
            domain_sections: Formatted per-domain sections from _build_domain_sections().

        Returns:
            Executive narrative text. Falls back to a placeholder if LLM call fails.
        """
        prompt = _NARRATIVE_PROMPT.format(
            priority_table=priority_table,
            domain_sections=domain_sections,
        )

        try:
            narrative = self._model_provider.generate_with_retry(
                agent_id=_AGENT_ID,
                prompt=prompt,
            )
            logger.debug(
                "GrowthStrategist narrative generated. length=%d chars", len(narrative)
            )
            return narrative.strip()
        except Exception as exc:
            logger.error(
                "GrowthStrategist: LLM narrative generation failed: %s. Using fallback.",
                exc,
            )
            return self._fallback_narrative()

    def _build_domain_sections(
        self,
        search_findings: list[RecommendationCard],
        inventory_findings: list[RecommendationCard],
        promotion_findings: list[RecommendationCard],
        node_trace: list[dict[str, Any]] | None = None,
    ) -> str:
        """
        Build formatted domain sections for injection into the LLM narrative prompt.

        Uses ReportFormattingSkill.format_domain_section() for each domain.
        Result is concatenated into a single multi-section string.

        Args:
            search_findings:    Search recommendation cards.
            inventory_findings: Inventory recommendation cards.
            promotion_findings: Promotion recommendation cards.
            node_trace:          Optional execution trace to detect skipped nodes.

        Returns:
            Multi-section Markdown string with executed domain sections.
        """
        search_skipped = False
        inv_skipped = False
        promo_skipped = False

        if node_trace:
            for t in node_trace:
                if t.get("node") == "search_analysis" and t.get("status") == "skipped":
                    search_skipped = True
                elif t.get("node") == "inventory_analysis" and t.get("status") == "skipped":
                    inv_skipped = True
                elif t.get("node") == "promotion_analysis" and t.get("status") == "skipped":
                    promo_skipped = True

        sections = []
        if not search_skipped:
            sections.append(ReportFormattingSkill.format_domain_section("search", search_findings))
        if not inv_skipped:
            sections.append(ReportFormattingSkill.format_domain_section("inventory", inventory_findings))
        if not promo_skipped:
            sections.append(ReportFormattingSkill.format_domain_section("promotion", promotion_findings))

        return "\n\n".join(sections)

    @staticmethod
    def _fallback_narrative() -> str:
        """
        Return a structured fallback narrative when the LLM call fails.

        Ensures the ExecutiveBriefing is always populated, even during
        transient API failures.

        Returns:
            Fallback narrative text string.
        """
        return (
            "The Growth Advisor has completed its analysis and identified several growth opportunities "
            "across search, inventory, and promotional domains. "
            "Please review the priority matrix above for the full list of recommendations, "
            "ranked by estimated business impact and confidence level. "
            "Each recommendation includes a concrete action plan for implementation.\n\n"
            "Note: The detailed narrative could not be generated during this session due to a "
            "transient model availability issue. The priority matrix and individual recommendation "
            "cards remain fully available above."
        )
