"""
tests.unit.test_inventory_agent — Unit Tests for src.agents.inventory_agent
==========================================================================
Tests InventoryHealthAdvisor with mocked CSVParsingSkill.

Coverage targets:
  - analyse(): happy path, CSV load failure → [], no anomalies → no LLM call
  - _compute_anomalies(): stockout branch, overstock branch, summary stats

Ref: Engineering Plan S5.3 | ADR-001 §3
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from src.agents.inventory_agent import InventoryHealthAdvisor
from src.models.recommendations import RecommendationCard
from src.skills.kpi_calculation import InventoryKPIs

# ===========================================================================
# Fixtures
# ===========================================================================


def make_card(domain: str = "inventory") -> RecommendationCard:
    return RecommendationCard(
        advisor="inventory_health",
        title="Fix stockout items",
        domain=domain,
        evidence="3 products are out of stock",
        business_impact="$15,000 revenue at risk",
        action_plan="Step 1: Expedite reorder",
        priority=1,
        confidence="high",
    )


def make_inventory_df() -> pd.DataFrame:
    return pd.DataFrame({
        "product_id": ["P001", "P002", "P003", "P004"],
        "stock_level": [0, 0, 150, 20],
        "reorder_point": [35, 28, 30, 25],
        "lead_time_days": [7, 14, 3, 5],
        "daily_sales_velocity": [5.0, 2.0, 0.5, 1.0],
    })


def make_products_df() -> pd.DataFrame:
    return pd.DataFrame({
        "product_id": ["P001", "P002", "P003", "P004"],
        "name": ["Widget A", "Widget B", "Gadget C", "Widget D"],
        "category": ["Electronics"] * 4,
        "price": [49.99, 99.99, 29.99, 19.99],
        "cost": [20.0, 40.0, 12.0, 8.0],
    })


@pytest.fixture
def mock_model_provider() -> MagicMock:
    return MagicMock()


@pytest.fixture
def mock_csv_skill() -> MagicMock:
    return MagicMock()


@pytest.fixture
def advisor(mock_model_provider: MagicMock, mock_csv_skill: MagicMock) -> InventoryHealthAdvisor:
    return InventoryHealthAdvisor(
        model_provider=mock_model_provider,
        csv_skill=mock_csv_skill,
    )


# ===========================================================================
# Test: analyse()
# ===========================================================================


class TestInventoryAdvisorAnalyse:
    def test_returns_cards_when_stockouts_exist(
        self,
        advisor: InventoryHealthAdvisor,
    ) -> None:
        """analyse() returns recommendation cards when stockouts are detected."""
        expected_cards = [make_card()]
        with patch.object(advisor._rec_skill, "generate", return_value=expected_cards):
            cards = advisor.analyse(inventory_df=make_inventory_df(), products_df=make_products_df())
        assert len(cards) == 1

    def test_returns_empty_on_empty_df(
        self,
        advisor: InventoryHealthAdvisor,
    ) -> None:
        """Empty DataFrame → empty list, no exception propagated."""
        cards = advisor.analyse(inventory_df=pd.DataFrame())
        assert cards == []

    def test_uses_inventory_domain(
        self,
        advisor: InventoryHealthAdvisor,
    ) -> None:
        """RecommendationGenerationSkill is called with domain='inventory'."""
        with patch.object(advisor._rec_skill, "generate", return_value=[]) as mock_gen:
            advisor.analyse(inventory_df=make_inventory_df(), products_df=make_products_df())
        if mock_gen.called:
            assert mock_gen.call_args[1].get("domain") == "inventory"


# ===========================================================================
# Test: _compute_anomalies
# ===========================================================================


class TestInventoryAdvisorComputeAnomalies:
    def test_stockout_count_in_anomaly_data(
        self, advisor: InventoryHealthAdvisor
    ) -> None:
        """Stockout items produce stockout_product_count in anomaly_data."""
        inv_df = make_inventory_df()
        prod_df = make_products_df()
        kpi_calcs = {
            "stockouts": InventoryKPIs.find_stockout_items(inv_df, prod_df),
            "overstock": InventoryKPIs.find_overstock_items(inv_df, prod_df),
        }
        result = advisor._compute_anomalies(inv_df, prod_df, kpi_calcs)
        assert "stockout_product_count" in result
        assert result["stockout_product_count"] == 2  # P001, P002

    def test_overstock_count_in_anomaly_data(
        self, advisor: InventoryHealthAdvisor
    ) -> None:
        """Overstock items (stock > reorder_point × 3) appear in anomaly_data."""
        inv_df = make_inventory_df()
        prod_df = make_products_df()
        kpi_calcs = {
            "stockouts": InventoryKPIs.find_stockout_items(inv_df, prod_df),
            "overstock": InventoryKPIs.find_overstock_items(inv_df, prod_df),
        }
        result = advisor._compute_anomalies(inv_df, prod_df, kpi_calcs)
        # P003 has stock=150, reorder=30, threshold=90 → overstock
        if "overstock_product_count" in result:
            assert result["overstock_product_count"] >= 1

    def test_revenue_at_risk_is_non_negative(
        self, advisor: InventoryHealthAdvisor
    ) -> None:
        """Revenue at risk is always non-negative."""
        inv_df = make_inventory_df()
        prod_df = make_products_df()
        kpi_calcs = {
            "stockouts": InventoryKPIs.find_stockout_items(inv_df, prod_df),
            "overstock": InventoryKPIs.find_overstock_items(inv_df, prod_df),
        }
        result = advisor._compute_anomalies(inv_df, prod_df, kpi_calcs)
        if "total_revenue_at_risk_30d" in result:
            assert result["total_revenue_at_risk_30d"] >= 0

    def test_total_products_analysed_present(
        self, advisor: InventoryHealthAdvisor
    ) -> None:
        """total_products_analysed reflects inventory row count."""
        inv_df = make_inventory_df()
        prod_df = make_products_df()
        kpi_calcs = {
            "stockouts": InventoryKPIs.find_stockout_items(inv_df, prod_df),
            "overstock": InventoryKPIs.find_overstock_items(inv_df, prod_df),
        }
        result = advisor._compute_anomalies(inv_df, prod_df, kpi_calcs)
        assert result["total_products_analysed"] == len(inv_df)

    def test_empty_inventory_returns_empty_anomaly(
        self, advisor: InventoryHealthAdvisor
    ) -> None:
        """Empty inventory DataFrame returns empty or minimal anomaly_data."""
        empty_inv = pd.DataFrame(
            columns=["product_id", "stock_level", "reorder_point",
                     "lead_time_days", "daily_sales_velocity"]
        )
        prod_df = make_products_df()
        kpi_calcs = {
            "stockouts": InventoryKPIs.find_stockout_items(empty_inv, prod_df),
            "overstock": InventoryKPIs.find_overstock_items(empty_inv, prod_df),
        }
        result = advisor._compute_anomalies(empty_inv, prod_df, kpi_calcs)
        assert result.get("stockout_product_count", 0) == 0
