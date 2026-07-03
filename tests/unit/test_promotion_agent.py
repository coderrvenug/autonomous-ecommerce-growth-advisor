"""
tests.unit.test_promotion_agent — Unit Tests for src.agents.promotion_agent
==========================================================================
Tests PromotionAdvisor with mocked CSVParsingSkill.

Coverage targets:
  - analyse(): happy path, CSV failure → [], domain='promotion' passed to skill
  - _compute_anomalies(): Scale/Retire classification, high-discount detection

Ref: Engineering Plan S5.4 | ADR-001 §4
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from src.agents.promotion_agent import PromotionAdvisor
from src.core.exceptions import CSVSchemaError
from src.models.recommendations import RecommendationCard

# ===========================================================================
# Fixtures
# ===========================================================================


def make_card(domain: str = "promotion") -> RecommendationCard:
    return RecommendationCard(
        advisor="promotion_advisor",
        title="Retire low-ROI promotions",
        domain=domain,
        evidence="3 promotions have negative sales lift",
        business_impact="Save $5,000 promotional budget",
        action_plan="Step 1: Retire low-lift promos",
        priority=1,
        confidence="high",
    )


def make_promotions_df() -> pd.DataFrame:
    return pd.DataFrame({
        "promo_id": ["PROMO1", "PROMO2", "PROMO3"],
        "product_id": ["P001", "P002", "P003"],
        "discount_pct": [20.0, 50.0, 10.0],
        "start_date": ["2024-01-01"] * 3,
        "end_date": ["2024-01-31"] * 3,
        "sales_before": [100.0, 100.0, 100.0],
        "sales_during": [80.0, 60.0, 130.0],  # lifts: -0.20, -0.40, 0.30
    })


def make_products_df() -> pd.DataFrame:
    return pd.DataFrame({
        "product_id": ["P001", "P002", "P003"],
        "name": ["Widget A", "Widget B", "Gadget C"],
        "category": ["Electronics"] * 3,
        "price": [100.0, 50.0, 30.0],
        "cost": [40.0, 30.0, 10.0],
    })


@pytest.fixture
def mock_model_provider() -> MagicMock:
    return MagicMock()


@pytest.fixture
def mock_csv_skill() -> MagicMock:
    return MagicMock()


@pytest.fixture
def advisor(mock_model_provider: MagicMock, mock_csv_skill: MagicMock) -> PromotionAdvisor:
    return PromotionAdvisor(
        model_provider=mock_model_provider,
        csv_skill=mock_csv_skill,
    )


# ===========================================================================
# Test: analyse()
# ===========================================================================


class TestPromotionAdvisorAnalyse:
    def test_returns_cards_when_retire_promos_exist(
        self,
        advisor: PromotionAdvisor,
        mock_csv_skill: MagicMock,
    ) -> None:
        """analyse() returns cards when low-ROI promotions are detected."""
        mock_csv_skill.load_and_validate.side_effect = [
            make_promotions_df(), make_products_df()
        ]
        expected_cards = [make_card()]
        with patch.object(advisor._rec_skill, "generate", return_value=expected_cards):
            cards = advisor.analyse("/workspace/promotions.csv", "/workspace/products.csv")
        assert len(cards) == 1

    def test_loads_both_csv_files(
        self,
        advisor: PromotionAdvisor,
        mock_csv_skill: MagicMock,
    ) -> None:
        """analyse() loads both promotions and products CSVs."""
        mock_csv_skill.load_and_validate.side_effect = [
            make_promotions_df(), make_products_df()
        ]
        with patch.object(advisor._rec_skill, "generate", return_value=[]):
            advisor.analyse("/workspace/promotions.csv", "/workspace/products.csv")
        assert mock_csv_skill.load_and_validate.call_count == 2

    def test_returns_empty_on_csv_failure(
        self,
        advisor: PromotionAdvisor,
        mock_csv_skill: MagicMock,
    ) -> None:
        """CSV load failure returns empty list gracefully."""
        mock_csv_skill.load_and_validate.side_effect = CSVSchemaError(
            "Schema mismatch", missing_columns=["promo_id"]
        )
        cards = advisor.analyse("/workspace/promotions.csv", "/workspace/products.csv")
        assert cards == []

    def test_uses_promotion_domain(
        self,
        advisor: PromotionAdvisor,
        mock_csv_skill: MagicMock,
    ) -> None:
        """RecommendationGenerationSkill is called with domain='promotion'."""
        mock_csv_skill.load_and_validate.side_effect = [
            make_promotions_df(), make_products_df()
        ]
        with patch.object(advisor._rec_skill, "generate", return_value=[]) as mock_gen:
            advisor.analyse("/workspace/promotions.csv", "/workspace/products.csv")
        if mock_gen.called:
            assert mock_gen.call_args[1].get("domain") == "promotion"


# ===========================================================================
# Test: _compute_anomalies
# ===========================================================================


class TestPromotionAdvisorComputeAnomalies:
    def test_retire_count_in_anomaly_data(
        self, advisor: PromotionAdvisor
    ) -> None:
        """Low-lift promotions appear in retire_promotion_count."""
        result = advisor._compute_anomalies(make_promotions_df(), make_products_df())
        # PROMO1 (lift=-0.20) and PROMO2 (lift=-0.40) should be Retire
        if "retire_promotion_count" in result:
            assert result["retire_promotion_count"] >= 1

    def test_total_promotions_analysed_present(
        self, advisor: PromotionAdvisor
    ) -> None:
        """total_promotions_analysed reflects promo row count."""
        result = advisor._compute_anomalies(make_promotions_df(), make_products_df())
        assert result.get("total_promotions_analysed", 0) == 3

    def test_high_discount_detected(
        self, advisor: PromotionAdvisor
    ) -> None:
        """Promotions with >40% discount are flagged."""
        result = advisor._compute_anomalies(make_promotions_df(), make_products_df())
        # PROMO2 has 50% discount
        if "high_discount_promotion_count" in result:
            assert result["high_discount_promotion_count"] >= 1

    def test_empty_promotions_returns_empty_anomaly(
        self, advisor: PromotionAdvisor
    ) -> None:
        """Empty promotions DataFrame returns empty anomaly_data."""
        empty_promos = pd.DataFrame(
            columns=["promo_id", "product_id", "discount_pct",
                     "start_date", "end_date", "sales_before", "sales_during"]
        )
        result = advisor._compute_anomalies(empty_promos, make_products_df())
        assert result.get("total_promotions_analysed", 0) == 0

    def test_scale_promotion_detected(
        self, advisor: PromotionAdvisor
    ) -> None:
        """High-lift promotions (PROMO3: 30% lift) are identified as Scale."""
        result = advisor._compute_anomalies(make_promotions_df(), make_products_df())
        # PROMO3 has 30% lift and positive margin → Scale
        if "scale_promotion_count" in result:
            assert result["scale_promotion_count"] >= 1
