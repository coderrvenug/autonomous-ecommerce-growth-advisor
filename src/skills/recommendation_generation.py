"""
src.skills.recommendation_generation — Recommendation Generation Skill
=======================================================================
The ONLY skill that calls the LLM. Converts structured KPI anomaly data
dictionaries produced by specialist advisors into formatted RecommendationCard
instances.

Design:
  - Takes structured anomaly_data dicts (not raw DataFrames) to keep prompts concise
  - Uses a strict JSON-structured prompt to force consistent card format
  - Parses LLM JSON output and validates each card against RecommendationCard schema
  - On malformed LLM responses: logs warning, returns empty list (graceful degradation)
  - Priority is assigned by the LLM based on estimated business impact

Constraint:
  - This is the ONLY skill in src.skills that calls ModelProvider.
  - All other skills are deterministic (no LLM).

Owner: Search Insights Advisor, Inventory Health Advisor, Promotion Advisor
Consumers: All three specialist ADK agents post-KPI-analysis

Ref: Engineering Plan S3.7
     PROJECT_CONTEXT.md §4 Skill Matrix (Recommendation Generation)
     PROJECT_CONTEXT.md §1.4 Success Criteria (Actionability format)
     ADR-002 Skill 3 | IMPLEMENTATION_PLAN.md §5.5
"""

from __future__ import annotations

import json
import logging
import uuid
from typing import TYPE_CHECKING, Any, Literal

from pydantic import ValidationError

from src.models.recommendations import RecommendationCard

if TYPE_CHECKING:
    from src.config.model_provider import ModelProvider

logger = logging.getLogger(__name__)

# Agent IDs mapped to each specialist domain
_DOMAIN_AGENT_IDS: dict[str, str] = {
    "search": "search_insights",
    "inventory": "inventory_health",
    "promotion": "promotion_advisor",
}

# ---------------------------------------------------------------------------
# LLM prompt template
# ---------------------------------------------------------------------------
_PROMPT_TEMPLATE = """\
You are an expert e-commerce growth advisor. Your task is to analyse the following \
{domain} KPI anomaly data and produce actionable business recommendations.

ANOMALY DATA:
{anomaly_json}

INSTRUCTIONS:
1. Generate up to {max_recommendations} recommendations based on the anomaly data.
2. Each recommendation must follow the exact JSON schema below.
3. Sort recommendations by estimated business impact (highest first, priority=1).
4. Be specific — include concrete numbers from the anomaly data where available.
5. Keep action_plan steps brief (2–4 bullet points).

OUTPUT FORMAT — respond with ONLY a JSON array, no other text:
[
  {{
    "recommendation_id": "UUID-like string",
    "advisor": "{advisor}",
    "title": "Short headline (max 10 words)",
    "domain": "{domain}",
    "evidence": "The identified pattern or problem (1 sentence)",
    "business_impact": "Quantified business impact (e.g. '$12,400/month revenue at risk')",
    "action_plan": "Step 1: ...\\nStep 2: ...\\nStep 3: ...",
    "priority": 1,
    "confidence": "high"
  }}
]

Valid confidence values: "high", "medium", "low"
Valid domain values: "search", "inventory", "promotion"
"""


class RecommendationGenerationSkill:
    """
    LLM-powered business advisory card generator.

    Takes KPI anomaly data from specialist agents and calls Gemini to author
    natural-language advisory action cards in a consistent validated JSON format.

    Usage:
        skill = RecommendationGenerationSkill(model_provider=provider)
        cards = skill.generate(domain="search", anomaly_data={...})

    Ref: Engineering Plan S3.7 | ADR-002 Skill 3
    """

    def __init__(self, model_provider: "ModelProvider") -> None:
        """
        Args:
            model_provider: ModelProvider for Gemini model access.
                            This is the ONLY skill that uses ModelProvider.
        """
        self._model_provider = model_provider

    def generate(
        self,
        domain: Literal["search", "inventory", "promotion"],
        anomaly_data: dict[str, Any],
        max_recommendations: int = 5,
    ) -> list[RecommendationCard]:
        """
        Generate advisory recommendation cards from KPI anomaly data.

        Args:
            domain:              The e-commerce analysis domain.
            anomaly_data:        Structured dict of KPI findings from specialist analysis.
                                 Example:
                                   {
                                     "zero_results_queries": ["yoga mat organic", ...],
                                     "low_ctr_count": 24,
                                     "top_missed_searches": [...],
                                   }
            max_recommendations: Maximum number of cards to generate. Default 5.

        Returns:
            List of validated RecommendationCard instances sorted by priority.
            Returns empty list if the LLM response cannot be parsed.

        Ref: Engineering Plan S3.7 | PROJECT_CONTEXT.md §1.4 (actionability format)
        """
        if not anomaly_data:
            logger.warning(
                "Empty anomaly_data for domain '%s' — skipping LLM generation.", domain
            )
            return []

        prompt = self._build_prompt(domain, anomaly_data, max_recommendations)
        agent_id = _DOMAIN_AGENT_IDS.get(domain, "growth_strategist")

        logger.info(
            "Generating recommendations. domain=%s agent_id=%s max=%d",
            domain,
            agent_id,
            max_recommendations,
        )

        try:
            raw_response = self._model_provider.generate_with_retry(
                agent_id=agent_id,
                prompt=prompt,
            )
        except Exception as exc:
            logger.error(
                "LLM generation failed for domain '%s': %s. Returning empty list.",
                domain,
                exc,
            )
            return []

        cards = self._parse_response(raw_response, domain)
        logger.info(
            "Recommendation generation complete. domain=%s cards_generated=%d",
            domain,
            len(cards),
        )
        return cards

    def _build_prompt(
        self,
        domain: str,
        anomaly_data: dict[str, Any],
        max_recommendations: int = 5,
    ) -> str:
        """
        Build the structured LLM prompt from domain context and anomaly data.

        Serialises anomaly_data as pretty-printed JSON for readability.
        Falls back to repr() if anomaly_data cannot be JSON-serialised.

        Args:
            domain:              E-commerce domain name.
            anomaly_data:        KPI anomaly dict to serialise into the prompt.
            max_recommendations: Max cards to request.

        Returns:
            Complete prompt string ready to send to the LLM.
        """
        try:
            anomaly_json = json.dumps(anomaly_data, indent=2, default=str)
        except (TypeError, ValueError):
            anomaly_json = repr(anomaly_data)

        advisor = _DOMAIN_AGENT_IDS.get(domain, "unknown")

        return _PROMPT_TEMPLATE.format(
            domain=domain,
            advisor=advisor,
            anomaly_json=anomaly_json,
            max_recommendations=max_recommendations,
        )

    def _parse_response(
        self,
        raw_response: str,
        domain: str,
    ) -> list[RecommendationCard]:
        """
        Parse and validate LLM JSON response into RecommendationCard instances.

        Handles malformed LLM responses gracefully:
          - Strips markdown code fences (```json ... ```)
          - Validates each item against RecommendationCard Pydantic schema
          - Skips invalid items with a warning instead of raising
          - Returns empty list if the JSON structure cannot be parsed at all

        Args:
            raw_response: Raw string from the LLM.
            domain:       Expected domain — used to fill in missing domain field.

        Returns:
            List of validated RecommendationCard instances, sorted by priority.
        """
        # Strip markdown code fences if the LLM wrapped output
        cleaned = raw_response.strip()
        if cleaned.startswith("```"):
            lines = cleaned.splitlines()
            # Remove first line (``` or ```json) and last line (```)
            cleaned = "\n".join(lines[1:-1]).strip()

        # Locate the JSON array in the response
        start = cleaned.find("[")
        end = cleaned.rfind("]")
        if start == -1 or end == -1:
            logger.warning(
                "LLM response does not contain a JSON array. domain=%s response=%r",
                domain,
                raw_response[:200],
            )
            return []

        json_str = cleaned[start : end + 1]

        try:
            items: list[dict[str, Any]] = json.loads(json_str)
        except json.JSONDecodeError as exc:
            logger.warning(
                "Failed to parse LLM JSON response. domain=%s error=%s response=%r",
                domain,
                exc,
                json_str[:200],
            )
            return []

        if not isinstance(items, list):
            logger.warning(
                "LLM response JSON is not a list. domain=%s type=%s",
                domain,
                type(items).__name__,
            )
            return []

        cards: list[RecommendationCard] = []
        for i, item in enumerate(items):
            if not isinstance(item, dict):
                logger.warning("Item %d is not a dict — skipping. domain=%s", i, domain)
                continue
            # Force domain to match the originating domain (LLM may omit or hallucinate it)
            item["domain"] = domain
            # Force advisor to match the expected agent ID
            item["advisor"] = _DOMAIN_AGENT_IDS.get(domain, "unknown")
            # Ensure unique ID exists
            if "recommendation_id" not in item:
                item["recommendation_id"] = str(uuid.uuid4())

            # Map old keys to new keys for backward compatibility / LLM deviations
            if "heuristic" in item and "evidence" not in item:
                item["evidence"] = item["heuristic"]
            if "estimated_impact" in item and "business_impact" not in item:
                item["business_impact"] = item["estimated_impact"]

            try:
                card = RecommendationCard(**item)
                cards.append(card)
            except (ValidationError, TypeError) as exc:
                logger.warning(
                    "Invalid recommendation card at index %d — skipping. domain=%s error=%s",
                    i,
                    domain,
                    exc,
                )

        # Sort by priority ascending (1 = highest priority first)
        cards.sort(key=lambda c: c.priority)
        return cards
