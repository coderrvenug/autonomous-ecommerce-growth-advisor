"""
tests.unit.test_recommendation_generation — Unit Tests for src.skills.recommendation_generation
================================================================================================
Tests RecommendationGenerationSkill with mocked ModelProvider.

Coverage targets:
  - generate(): happy path, empty anomaly_data early return, LLM error → empty list
  - _build_prompt(): domain + anomaly_data serialisation in prompt
  - _parse_response(): valid JSON, markdown-fenced JSON, malformed JSON,
                       non-list JSON, invalid card schema, domain injection

Ref: Engineering Plan S3.7 | ADR-002 Skill 3
"""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest

from src.models.recommendations import RecommendationCard
from src.skills.recommendation_generation import RecommendationGenerationSkill

# ===========================================================================
# Fixtures
# ===========================================================================


@pytest.fixture
def mock_model_provider() -> MagicMock:
    return MagicMock()


@pytest.fixture
def skill(mock_model_provider: MagicMock) -> RecommendationGenerationSkill:
    return RecommendationGenerationSkill(model_provider=mock_model_provider)


# Sample valid LLM response JSON
VALID_CARD_JSON = [
    {
        "title": "Fix zero-results search queries",
        "domain": "search",
        "heuristic": "24 queries return zero results representing catalogue gaps",
        "estimated_impact": "$8,400/month estimated revenue recovery",
        "action_plan": "Step 1: Review zero-results queries\nStep 2: Add missing products",
        "priority": 1,
        "confidence": "high",
    },
    {
        "title": "Improve low-CTR search rankings",
        "domain": "search",
        "heuristic": "18 queries have CTR below 1% threshold",
        "estimated_impact": "Estimated 15% improvement in search revenue",
        "action_plan": "Step 1: Audit relevance\nStep 2: Update rankings",
        "priority": 2,
        "confidence": "medium",
    },
]


# ===========================================================================
# Test: generate()
# ===========================================================================


class TestGenerate:
    """Tests for RecommendationGenerationSkill.generate()."""

    def test_returns_recommendation_card_list(
        self, skill: RecommendationGenerationSkill, mock_model_provider: MagicMock
    ) -> None:
        """generate() returns a list of RecommendationCard instances."""
        mock_model_provider.generate_with_retry.return_value = json.dumps(VALID_CARD_JSON)
        cards = skill.generate(domain="search", anomaly_data={"zero_results": 24})
        assert isinstance(cards, list)
        assert len(cards) == 2
        assert all(isinstance(c, RecommendationCard) for c in cards)

    def test_cards_are_sorted_by_priority(
        self, skill: RecommendationGenerationSkill, mock_model_provider: MagicMock
    ) -> None:
        """Returned cards are sorted by priority ascending."""
        # Reverse the order in the LLM response
        reversed_cards = list(reversed(VALID_CARD_JSON))
        mock_model_provider.generate_with_retry.return_value = json.dumps(reversed_cards)
        cards = skill.generate(domain="search", anomaly_data={"zero_results": 24})
        priorities = [c.priority for c in cards]
        assert priorities == sorted(priorities)

    def test_empty_anomaly_data_returns_empty_list(
        self, skill: RecommendationGenerationSkill, mock_model_provider: MagicMock
    ) -> None:
        """Empty anomaly_data dict returns [] without calling the LLM."""
        cards = skill.generate(domain="search", anomaly_data={})
        mock_model_provider.generate_with_retry.assert_not_called()
        assert cards == []

    def test_llm_error_returns_empty_list(
        self, skill: RecommendationGenerationSkill, mock_model_provider: MagicMock
    ) -> None:
        """LLM API error returns empty list without re-raising."""
        mock_model_provider.generate_with_retry.side_effect = RuntimeError("API error")
        cards = skill.generate(domain="inventory", anomaly_data={"stockouts": 5})
        assert cards == []

    def test_uses_correct_agent_id_for_search(
        self, skill: RecommendationGenerationSkill, mock_model_provider: MagicMock
    ) -> None:
        """Search domain uses 'search_insights' agent_id."""
        mock_model_provider.generate_with_retry.return_value = "[]"
        skill.generate(domain="search", anomaly_data={"zero_results": 1})
        call_kwargs = mock_model_provider.generate_with_retry.call_args[1]
        assert call_kwargs["agent_id"] == "search_insights"

    def test_uses_correct_agent_id_for_inventory(
        self, skill: RecommendationGenerationSkill, mock_model_provider: MagicMock
    ) -> None:
        """Inventory domain uses 'inventory_health' agent_id."""
        mock_model_provider.generate_with_retry.return_value = "[]"
        skill.generate(domain="inventory", anomaly_data={"stockouts": 3})
        call_kwargs = mock_model_provider.generate_with_retry.call_args[1]
        assert call_kwargs["agent_id"] == "inventory_health"


# ===========================================================================
# Test: _build_prompt
# ===========================================================================


class TestBuildPrompt:
    """Tests for RecommendationGenerationSkill._build_prompt()."""

    def test_prompt_contains_domain(
        self, skill: RecommendationGenerationSkill
    ) -> None:
        """Domain name appears in the generated prompt."""
        prompt = skill._build_prompt("inventory", {"stockouts": 12})
        assert "inventory" in prompt

    def test_prompt_contains_anomaly_data(
        self, skill: RecommendationGenerationSkill
    ) -> None:
        """Anomaly data is serialised into the prompt."""
        anomaly = {"zero_results_count": 24, "low_ctr_queries": 18}
        prompt = skill._build_prompt("search", anomaly)
        assert "24" in prompt
        assert "zero_results_count" in prompt

    def test_prompt_instructs_json_output(
        self, skill: RecommendationGenerationSkill
    ) -> None:
        """Prompt instructs LLM to return JSON array."""
        prompt = skill._build_prompt("search", {"x": 1})
        assert "JSON" in prompt or "json" in prompt

    def test_non_serialisable_data_handled(
        self, skill: RecommendationGenerationSkill
    ) -> None:
        """Non-JSON-serialisable anomaly_data falls back to repr()."""
        # Set with non-serialisable values
        import pandas as pd

        anomaly = {"df": pd.DataFrame({"a": [1]})}  # DataFrames are not JSON-serialisable
        prompt = skill._build_prompt("search", anomaly)
        assert len(prompt) > 0  # Should not raise


# ===========================================================================
# Test: _parse_response
# ===========================================================================


class TestParseResponse:
    """Tests for RecommendationGenerationSkill._parse_response()."""

    def test_parses_valid_json_array(
        self, skill: RecommendationGenerationSkill
    ) -> None:
        """Valid JSON array is parsed into RecommendationCard instances."""
        raw = json.dumps(VALID_CARD_JSON)
        cards = skill._parse_response(raw, "search")
        assert len(cards) == 2
        assert cards[0].title == "Fix zero-results search queries"

    def test_parses_markdown_fenced_json(
        self, skill: RecommendationGenerationSkill
    ) -> None:
        """JSON wrapped in ```json ... ``` markdown fences is parsed correctly."""
        raw = f"```json\n{json.dumps(VALID_CARD_JSON)}\n```"
        cards = skill._parse_response(raw, "search")
        assert len(cards) == 2

    def test_malformed_json_returns_empty_list(
        self, skill: RecommendationGenerationSkill
    ) -> None:
        """Malformed JSON returns empty list (graceful degradation)."""
        cards = skill._parse_response("not valid json at all", "search")
        assert cards == []

    def test_non_list_json_returns_empty_list(
        self, skill: RecommendationGenerationSkill
    ) -> None:
        """JSON object (not array) returns empty list."""
        cards = skill._parse_response('{"key": "value"}', "search")
        assert cards == []

    def test_invalid_card_schema_is_skipped(
        self, skill: RecommendationGenerationSkill
    ) -> None:
        """Items that don't match RecommendationCard schema are skipped."""
        mixed = [
            VALID_CARD_JSON[0],
            {"invalid": "structure", "missing_required_fields": True},
        ]
        cards = skill._parse_response(json.dumps(mixed), "search")
        assert len(cards) == 1  # Only valid card

    def test_domain_defaulted_when_missing(
        self, skill: RecommendationGenerationSkill
    ) -> None:
        """Missing 'domain' field in card is defaulted from the domain parameter."""
        cards_without_domain = [{k: v for k, v in VALID_CARD_JSON[0].items() if k != "domain"}]
        cards = skill._parse_response(json.dumps(cards_without_domain), "inventory")
        assert len(cards) == 1
        assert cards[0].domain == "inventory"

    def test_empty_json_array_returns_empty_list(
        self, skill: RecommendationGenerationSkill
    ) -> None:
        """Empty JSON array returns empty list."""
        cards = skill._parse_response("[]", "search")
        assert cards == []

    def test_response_sorted_by_priority(
        self, skill: RecommendationGenerationSkill
    ) -> None:
        """Cards are sorted by priority ascending regardless of response order."""
        reversed_response = list(reversed(VALID_CARD_JSON))
        cards = skill._parse_response(json.dumps(reversed_response), "search")
        assert cards[0].priority == 1
        assert cards[1].priority == 2
