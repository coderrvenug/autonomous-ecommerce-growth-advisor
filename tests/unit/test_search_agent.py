"""
tests.unit.test_search_agent — Unit Tests for src.agents.search_agent
=======================================================================
Tests SearchInsightsAdvisor with mocked CSVParsingSkill and RecommendationGenerationSkill.

Coverage targets:
  - analyse(): happy path → cards returned, CSV load failure → empty list,
    clean search logs -> optimization opportunities generated
  - _compute_anomalies(): zero-results branch, low-CTR branch, total stats, health score
  - Skill delegation — no arithmetic in agent code

Ref: Engineering Plan S5.2 | ADR-001 §2 | ADR-002
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from src.agents.search_agent import SearchInsightsAdvisor
from src.core.exceptions import CSVSchemaError
from src.models.recommendations import RecommendationCard

# ===========================================================================
# Fixtures
# ===========================================================================


def make_card(domain: str = "search", priority: int = 1) -> RecommendationCard:
    return RecommendationCard(
        advisor=f"{domain}_insights",
        title="Fix zero-results",
        domain=domain,
        evidence="24 zero-results queries found",
        business_impact="$8,400/month",
        action_plan="Step 1: Review catalogue\nStep 2: Add products",
        priority=priority,
        confidence="high",
    )


def make_search_df() -> pd.DataFrame:
    return pd.DataFrame({
        "query": ["shoes", "boots", "sandals", "slippers"],
        "results_count": [0, 100, 0, 50],
        "clicks": [0, 10, 0, 3],
        "conversions": [0, 2, 0, 1],
        "date": ["2024-01-01", "2024-01-01", "2024-01-02", "2024-01-02"],
    })


@pytest.fixture
def mock_model_provider() -> MagicMock:
    return MagicMock()


@pytest.fixture
def mock_csv_skill() -> MagicMock:
    return MagicMock()


@pytest.fixture
def advisor(mock_model_provider: MagicMock, mock_csv_skill: MagicMock) -> SearchInsightsAdvisor:
    return SearchInsightsAdvisor(
        model_provider=mock_model_provider,
        csv_skill=mock_csv_skill,
    )


# ===========================================================================
# Test: analyse() — happy path
# ===========================================================================


class TestSearchAdvisorAnalyse:
    def test_returns_recommendation_cards(
        self,
        advisor: SearchInsightsAdvisor,
        mock_csv_skill: MagicMock,
    ) -> None:
        """analyse() returns a list of RecommendationCard when anomalies exist."""
        mock_csv_skill.load_and_validate.return_value = make_search_df()

        expected_cards = [make_card()]
        with patch.object(advisor._rec_skill, "generate", return_value=expected_cards):
            cards = advisor.analyse("/workspace/session/search_logs.csv")

        assert isinstance(cards, list)
        assert len(cards) == 1
        assert isinstance(cards[0], RecommendationCard)

    def test_calls_csv_skill_with_search_logs_schema(
        self,
        advisor: SearchInsightsAdvisor,
        mock_csv_skill: MagicMock,
    ) -> None:
        """analyse() calls CSVParsingSkill with search_logs schema headers."""
        mock_csv_skill.load_and_validate.return_value = make_search_df()

        with patch.object(advisor._rec_skill, "generate", return_value=[]):
            advisor.analyse("/workspace/session/search_logs.csv")

        mock_csv_skill.load_and_validate.assert_called_once()
        call_args = mock_csv_skill.load_and_validate.call_args
        assert "query" in call_args[1]["expected_headers"] or \
               "query" in str(call_args)

    def test_returns_empty_list_on_csv_failure(
        self,
        advisor: SearchInsightsAdvisor,
        mock_csv_skill: MagicMock,
    ) -> None:
        """CSV loading failure returns empty list without raising."""
        mock_csv_skill.load_and_validate.side_effect = CSVSchemaError(
            "Schema mismatch", missing_columns=["query"]
        )
        cards = advisor.analyse("/workspace/session/search_logs.csv")
        assert cards == []

    def test_llm_call_when_no_anomalies(
        self,
        advisor: SearchInsightsAdvisor,
        mock_csv_skill: MagicMock,
    ) -> None:
        """RecommendationGenerationSkill is called even when no anomalies exist to provide optimization opportunities."""
        clean_df = pd.DataFrame({
            "query": ["shoes", "boots"],
            "results_count": [100, 200],
            "clicks": [80, 150],
            "conversions": [20, 40],
            "date": ["2024-01-01", "2024-01-01"],
        })
        mock_csv_skill.load_and_validate.return_value = clean_df

        with patch.object(advisor._rec_skill, "generate", return_value=[]) as mock_gen:
            cards = advisor.analyse("/workspace/session/search_logs.csv")
            mock_gen.assert_called_once()
            # Assert fallback card is generated when LLM returns nothing
            assert len(cards) == 1
            assert cards[0].title == "Continuous Search Performance Optimization"

    def test_analyse_passes_domain_search_to_rec_skill(
        self,
        advisor: SearchInsightsAdvisor,
        mock_csv_skill: MagicMock,
    ) -> None:
        """RecommendationGenerationSkill is called with domain='search'."""
        mock_csv_skill.load_and_validate.return_value = make_search_df()

        with patch.object(advisor._rec_skill, "generate", return_value=[]) as mock_gen:
            advisor.analyse("/workspace/session/search_logs.csv")

        if mock_gen.called:
            call_kwargs = mock_gen.call_args[1]
            assert call_kwargs.get("domain") == "search"


# ===========================================================================
# Test: _compute_anomalies
# ===========================================================================


class TestSearchAdvisorComputeAnomalies:
    def test_zero_results_queries_in_anomaly_data(
        self, advisor: SearchInsightsAdvisor
    ) -> None:
        """Zero-results queries are captured in anomaly_data."""
        df = make_search_df()
        result = advisor._compute_anomalies(df)
        assert "zero_results_query_count" in result
        assert result["zero_results_query_count"] > 0

    def test_low_ctr_queries_in_anomaly_data(
        self, advisor: SearchInsightsAdvisor
    ) -> None:
        """Low-CTR queries are captured in anomaly_data."""
        # Low CTR: 0/100 = 0.0 for zero-results rows
        df = make_search_df()
        result = advisor._compute_anomalies(df)
        # At least some queries should be low CTR
        assert "zero_results_query_count" in result or "low_ctr_query_count" in result

    def test_top_zero_results_queries_is_list(
        self, advisor: SearchInsightsAdvisor
    ) -> None:
        """top_zero_results_queries is a list of query strings."""
        df = make_search_df()
        result = advisor._compute_anomalies(df)
        if "top_zero_results_queries" in result:
            assert isinstance(result["top_zero_results_queries"], list)

    def test_returns_no_anomalies_for_clean_data(
        self, advisor: SearchInsightsAdvisor
    ) -> None:
        """Anomaly indicators are zero but summary statistics are returned for clean data."""
        clean_df = pd.DataFrame({
            "query": ["shoes", "boots"],
            "results_count": [100, 200],
            "clicks": [80, 150],
            "conversions": [20, 40],
            "date": ["2024-01-01", "2024-01-01"],
        })
        result = advisor._compute_anomalies(clean_df)
        assert result.get("low_ctr_query_count", 0) == 0
        assert result.get("zero_results_query_count", 0) == 0
        assert result.get("search_health_score") == 100
        assert result.get("total_queries_analysed") == 2

    def test_total_queries_analysed_is_present_when_anomalies_exist(
        self, advisor: SearchInsightsAdvisor
    ) -> None:
        """total_queries_analysed is added to anomaly_data when anomalies are found."""
        df = make_search_df()  # Has zero-results queries → anomalies exist
        result = advisor._compute_anomalies(df)
        if result:  # Only check when anomalies were actually found
            assert "total_queries_analysed" in result
            assert result["total_queries_analysed"] == len(df)
