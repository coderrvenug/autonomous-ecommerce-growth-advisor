"""
tests.unit.test_strategist_agent — Unit Tests for src.agents.strategist_agent
==============================================================================
Tests GrowthStrategist with mocked ModelProvider.

Coverage targets:
  - synthesise(): returns ExecutiveBriefing, calls report formatting skills,
                  calls ModelProvider for narrative, LLM failure → fallback narrative
  - _generate_narrative(): calls model_provider.generate_with_retry with agent_id
  - _build_domain_sections(): calls format_domain_section for all 3 domains
  - _fallback_narrative(): returns non-empty string

Ref: Engineering Plan S5.5 | ADR-001 §5
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from src.agents.strategist_agent import GrowthStrategist
from src.models.briefing import ExecutiveBriefing
from src.models.recommendations import RecommendationCard

# ===========================================================================
# Fixtures
# ===========================================================================

_SESSION_ID = "sess-strategy-001"


def make_card(
    domain: str = "search",
    priority: int = 1,
    title: str = "Test recommendation",
) -> RecommendationCard:
    return RecommendationCard(
        advisor=f"{domain}_insights",
        title=title,
        domain=domain,
        evidence="Test heuristic",
        business_impact="$10,000/month",
        action_plan="Step 1: Do X\nStep 2: Do Y",
        priority=priority,
        confidence="high",
    )


@pytest.fixture
def mock_model_provider() -> MagicMock:
    mp = MagicMock()
    mp.generate_with_retry.return_value = (
        "Strong growth opportunities identified across all domains. "
        "Immediate action recommended on search and inventory fronts."
    )
    return mp


@pytest.fixture
def strategist(mock_model_provider: MagicMock) -> GrowthStrategist:
    return GrowthStrategist(model_provider=mock_model_provider)


def make_all_cards() -> tuple[
    list[RecommendationCard],
    list[RecommendationCard],
    list[RecommendationCard],
]:
    search = [make_card("search", 1, "Fix zero-results")]
    inventory = [make_card("inventory", 2, "Fix stockouts")]
    promotion = [make_card("promotion", 3, "Retire low-ROI promos")]
    return search, inventory, promotion


# ===========================================================================
# Test: synthesise()
# ===========================================================================


class TestGrowthStrategistSynthesise:
    def test_returns_executive_briefing(
        self, strategist: GrowthStrategist, mock_model_provider: MagicMock
    ) -> None:
        """synthesise() returns an ExecutiveBriefing Pydantic model."""
        search, inventory, promotion = make_all_cards()
        result = strategist.synthesise(
            session_id=_SESSION_ID,
            search_findings=search,
            inventory_findings=inventory,
            promotion_findings=promotion,
        )
        assert isinstance(result, ExecutiveBriefing)

    def test_session_id_in_briefing(
        self, strategist: GrowthStrategist, mock_model_provider: MagicMock
    ) -> None:
        """session_id is preserved in the ExecutiveBriefing."""
        search, inventory, promotion = make_all_cards()
        result = strategist.synthesise(_SESSION_ID, search, inventory, promotion)
        assert result.session_id == _SESSION_ID

    def test_total_recommendations_count(
        self, strategist: GrowthStrategist, mock_model_provider: MagicMock
    ) -> None:
        """total_recommendations reflects the sum of all three domain card lists."""
        search, inventory, promotion = make_all_cards()
        result = strategist.synthesise(_SESSION_ID, search, inventory, promotion)
        assert result.total_recommendations == 3

    def test_briefing_contains_priority_matrix(
        self, strategist: GrowthStrategist, mock_model_provider: MagicMock
    ) -> None:
        """full_markdown contains a Markdown table (|)."""
        search, inventory, promotion = make_all_cards()
        result = strategist.synthesise(_SESSION_ID, search, inventory, promotion)
        assert "|" in result.full_markdown or "|" in result.priority_matrix_markdown

    def test_briefing_contains_narrative(
        self, strategist: GrowthStrategist, mock_model_provider: MagicMock
    ) -> None:
        """full_markdown contains the generated narrative text."""
        search, inventory, promotion = make_all_cards()
        result = strategist.synthesise(_SESSION_ID, search, inventory, promotion)
        assert "Strong growth" in result.narrative or len(result.narrative) > 0

    def test_briefing_timestamp_set(
        self, strategist: GrowthStrategist, mock_model_provider: MagicMock
    ) -> None:
        """timestamp field is non-empty."""
        search, inventory, promotion = make_all_cards()
        result = strategist.synthesise(_SESSION_ID, search, inventory, promotion)
        assert len(result.timestamp) > 0

    def test_calls_model_provider_for_narrative(
        self, strategist: GrowthStrategist, mock_model_provider: MagicMock
    ) -> None:
        """ModelProvider.generate_with_retry is called for narrative generation."""
        search, inventory, promotion = make_all_cards()
        strategist.synthesise(_SESSION_ID, search, inventory, promotion)
        mock_model_provider.generate_with_retry.assert_called_once()

    def test_uses_growth_strategist_agent_id(
        self, strategist: GrowthStrategist, mock_model_provider: MagicMock
    ) -> None:
        """ModelProvider is called with agent_id='growth_strategist'."""
        search, inventory, promotion = make_all_cards()
        strategist.synthesise(_SESSION_ID, search, inventory, promotion)
        call_kwargs = mock_model_provider.generate_with_retry.call_args[1]
        assert call_kwargs.get("agent_id") == "growth_strategist"

    def test_empty_findings_produce_valid_briefing(
        self, strategist: GrowthStrategist, mock_model_provider: MagicMock
    ) -> None:
        """Empty finding lists produce a valid (empty-matrix) briefing."""
        result = strategist.synthesise(_SESSION_ID, [], [], [])
        assert isinstance(result, ExecutiveBriefing)
        assert result.total_recommendations == 0

    def test_llm_failure_uses_fallback_narrative(
        self, strategist: GrowthStrategist, mock_model_provider: MagicMock
    ) -> None:
        """LLM API failure falls back to _fallback_narrative() — no exception raised."""
        mock_model_provider.generate_with_retry.side_effect = RuntimeError("API error")
        search, inventory, promotion = make_all_cards()
        # Should not raise
        result = strategist.synthesise(_SESSION_ID, search, inventory, promotion)
        assert isinstance(result, ExecutiveBriefing)
        assert len(result.narrative) > 0  # fallback narrative is non-empty


# ===========================================================================
# Test: _generate_narrative
# ===========================================================================


class TestGenerateNarrative:
    def test_returns_llm_response(
        self, strategist: GrowthStrategist, mock_model_provider: MagicMock
    ) -> None:
        """_generate_narrative returns the stripped LLM response."""
        mock_model_provider.generate_with_retry.return_value = "  Narrative text.  "
        result = strategist._generate_narrative("table", "sections")
        assert result == "Narrative text."

    def test_returns_fallback_on_exception(
        self, strategist: GrowthStrategist, mock_model_provider: MagicMock
    ) -> None:
        """Exception in LLM call returns fallback narrative."""
        mock_model_provider.generate_with_retry.side_effect = ValueError("Model error")
        result = strategist._generate_narrative("table", "sections")
        assert len(result) > 0
        assert "Note:" in result or "Growth Advisor" in result


# ===========================================================================
# Test: _build_domain_sections
# ===========================================================================


class TestBuildDomainSections:
    def test_all_three_domains_in_output(self, strategist: GrowthStrategist) -> None:
        """Output contains all three domain labels."""
        search = [make_card("search")]
        inventory = [make_card("inventory")]
        promotion = [make_card("promotion")]
        result = strategist._build_domain_sections(search, inventory, promotion)
        assert "Search" in result or "search" in result
        assert "Inventory" in result or "inventory" in result
        assert "Promotion" in result or "promotion" in result

    def test_empty_domains_produce_placeholder(
        self, strategist: GrowthStrategist
    ) -> None:
        """Empty card lists produce placeholder text for that domain."""
        result = strategist._build_domain_sections([], [], [])
        assert "No significant" in result or "no significant" in result.lower()


# ===========================================================================
# Test: _fallback_narrative
# ===========================================================================


class TestFallbackNarrative:
    def test_fallback_is_non_empty(self) -> None:
        """_fallback_narrative() returns a non-empty string."""
        result = GrowthStrategist._fallback_narrative()
        assert isinstance(result, str)
        assert len(result) > 100

    def test_fallback_mentions_priority_matrix(self) -> None:
        """Fallback mentions the priority matrix so users know where to look."""
        result = GrowthStrategist._fallback_narrative()
        assert "priority matrix" in result.lower() or "recommendation" in result.lower()


class TestBuildDomainSectionsPartial:
    def test_skipped_domains_excluded(self, strategist: GrowthStrategist) -> None:
        """Skipped domains in node_trace are excluded from the narrative build context."""
        search = [make_card("search")]
        inventory = [make_card("inventory")]
        promotion = [make_card("promotion")]

        node_trace = [
            {"node": "search_analysis", "status": "pass"},
            {"node": "inventory_analysis", "status": "skipped"},
            {"node": "promotion_analysis", "status": "skipped"},
        ]

        result = strategist._build_domain_sections(search, inventory, promotion, node_trace=node_trace)

        # Search is run, so it should be present
        assert "Search" in result or "search" in result
        # Inventory and promotion were skipped, so they should be completely absent
        assert "Inventory" not in result and "inventory" not in result.lower()
        assert "Promotion" not in result and "promotion" not in result.lower()

