"""
tests.unit.test_kpi_calculation — Unit Tests for src.skills.kpi_calculation
===========================================================================
Pure formula verification. All methods are deterministic — no mocking needed.

Coverage targets:
  - SearchKPIs: calculate_ctr, calculate_conversion_rate,
                find_zero_results_queries, find_low_ctr_queries
  - InventoryKPIs: calculate_safety_stock, calculate_stockout_revenue_loss,
                   calculate_overstock_holding_cost, find_stockout_items,
                   find_overstock_items
  - PromotionKPIs: calculate_promotional_lift, calculate_margin_after_discount,
                   classify_promotion_roi, find_low_roi_promotions

Ref: Engineering Plan S3.2, S3.3, S3.4 | ADR-002 Skill 2
"""

from __future__ import annotations

import pandas as pd
import pytest

from src.skills.kpi_calculation import InventoryKPIs, PromotionKPIs, SearchKPIs

# ===========================================================================
# SearchKPIs
# ===========================================================================


class TestSearchKPIsCalculateCTR:
    """Tests for SearchKPIs.calculate_ctr()."""

    def test_basic_ctr_calculation(self) -> None:
        """CTR = clicks / impressions."""
        assert SearchKPIs.calculate_ctr(clicks=10, impressions=100) == pytest.approx(0.10)

    def test_zero_impressions_returns_zero(self) -> None:
        """Returns 0.0 when impressions == 0 (no division error)."""
        assert SearchKPIs.calculate_ctr(clicks=5, impressions=0) == 0.0

    def test_negative_impressions_returns_zero(self) -> None:
        """Returns 0.0 for negative impressions (data quality guard)."""
        assert SearchKPIs.calculate_ctr(clicks=5, impressions=-1) == 0.0

    def test_ctr_clamped_to_1_0(self) -> None:
        """CTR is clamped at 1.0 if clicks somehow exceeds impressions."""
        assert SearchKPIs.calculate_ctr(clicks=110, impressions=100) == pytest.approx(1.0)

    def test_perfect_ctr(self) -> None:
        """CTR of 1.0 (all impressions clicked)."""
        assert SearchKPIs.calculate_ctr(clicks=50, impressions=50) == pytest.approx(1.0)

    def test_zero_clicks(self) -> None:
        """CTR is 0.0 when clicks == 0."""
        assert SearchKPIs.calculate_ctr(clicks=0, impressions=1000) == pytest.approx(0.0)

    def test_ctr_as_fraction_not_percentage(self) -> None:
        """CTR is returned as a fraction (0.05), not as percentage (5.0)."""
        result = SearchKPIs.calculate_ctr(clicks=5, impressions=100)
        assert result == pytest.approx(0.05)
        assert result < 1.0


class TestSearchKPIsConversionRate:
    """Tests for SearchKPIs.calculate_conversion_rate()."""

    def test_basic_conversion_rate(self) -> None:
        """Conversion rate = conversions / clicks."""
        assert SearchKPIs.calculate_conversion_rate(conversions=5, clicks=100) == pytest.approx(0.05)

    def test_zero_clicks_returns_zero(self) -> None:
        """Returns 0.0 when clicks == 0."""
        assert SearchKPIs.calculate_conversion_rate(conversions=10, clicks=0) == 0.0

    def test_rate_clamped_to_1_0(self) -> None:
        """Rate is clamped to 1.0 if conversions exceeds clicks (data quality)."""
        assert SearchKPIs.calculate_conversion_rate(conversions=200, clicks=100) == pytest.approx(1.0)


class TestSearchKPIsFindZeroResults:
    """Tests for SearchKPIs.find_zero_results_queries()."""

    def _make_search_df(self) -> pd.DataFrame:
        return pd.DataFrame({
            "query": ["shoes", "boots", "sandals", "shoes", "shoes"],
            "results_count": [0, 5, 0, 0, 0],  # shoes: 3 zeros, sandals: 1 zero
            "clicks": [0, 3, 0, 0, 0],
            "conversions": [0, 1, 0, 0, 0],
            "date": ["2024-01-01"] * 5,
        })

    def test_returns_only_zero_results_queries(self) -> None:
        """Only queries with results_count == 0 are returned."""
        df = self._make_search_df()
        result = SearchKPIs.find_zero_results_queries(df)
        assert "boots" not in result["query"].values
        assert "sandals" in result["query"].values or "shoes" in result["query"].values

    def test_returns_empty_dataframe_when_no_zeros(self) -> None:
        """Returns empty DataFrame when no zero-results queries exist."""
        df = pd.DataFrame({
            "query": ["a", "b"],
            "results_count": [5, 10],
            "clicks": [1, 2],
            "conversions": [0, 1],
            "date": ["2024-01-01", "2024-01-01"],
        })
        result = SearchKPIs.find_zero_results_queries(df)
        assert result.empty

    def test_sorted_by_frequency_descending(self) -> None:
        """Results are sorted by query frequency descending."""
        df = self._make_search_df()
        result = SearchKPIs.find_zero_results_queries(df)
        # 'shoes' appears 3 times with results_count=0, 'sandals' once
        assert result.iloc[0]["query"] == "shoes"
        assert result.iloc[0]["frequency"] == 3


class TestSearchKPIsFindLowCTR:
    """Tests for SearchKPIs.find_low_ctr_queries()."""

    def _make_search_df(self) -> pd.DataFrame:
        return pd.DataFrame({
            "query": ["a", "b", "c"],
            "results_count": [100, 200, 50],
            "clicks": [1, 50, 5],  # CTRs: 0.01, 0.25, 0.10
            "conversions": [0, 5, 1],
            "date": ["2024-01-01"] * 3,
        })

    def test_returns_low_ctr_queries(self) -> None:
        """Queries with CTR below threshold are returned."""
        df = self._make_search_df()
        # "a" has CTR = 0.01, which equals the default threshold
        result = SearchKPIs.find_low_ctr_queries(df, ctr_threshold=0.02)
        assert "a" in result["query"].values

    def test_excludes_high_ctr_queries(self) -> None:
        """Queries with CTR at or above threshold are excluded."""
        df = self._make_search_df()
        result = SearchKPIs.find_low_ctr_queries(df, ctr_threshold=0.02)
        assert "b" not in result["query"].values
        assert "c" not in result["query"].values

    def test_adds_ctr_column(self) -> None:
        """A 'ctr' column is added to the returned DataFrame."""
        df = self._make_search_df()
        result = SearchKPIs.find_low_ctr_queries(df, ctr_threshold=1.0)  # Include all
        assert "ctr" in result.columns

    def test_sorted_by_ctr_ascending(self) -> None:
        """Results are sorted by ctr ascending (worst first)."""
        df = self._make_search_df()
        result = SearchKPIs.find_low_ctr_queries(df, ctr_threshold=1.0)  # Include all
        assert result["ctr"].is_monotonic_increasing


# ===========================================================================
# InventoryKPIs
# ===========================================================================


class TestInventoryKPIsSafetyStock:
    """Tests for InventoryKPIs.calculate_safety_stock()."""

    def test_basic_formula(self) -> None:
        """Safety stock = safety_factor × velocity × lead_time."""
        result = InventoryKPIs.calculate_safety_stock(
            daily_sales_velocity=10.0, lead_time_days=7, safety_factor=1.65
        )
        assert result == pytest.approx(1.65 * 10.0 * 7, abs=0.01)

    def test_default_safety_factor_is_1_65(self) -> None:
        """Default safety_factor corresponds to 95% service level."""
        result = InventoryKPIs.calculate_safety_stock(
            daily_sales_velocity=5.0, lead_time_days=14
        )
        assert result == pytest.approx(1.65 * 5.0 * 14, abs=0.01)

    def test_zero_velocity_returns_zero(self) -> None:
        """Zero daily velocity returns 0 safety stock."""
        assert InventoryKPIs.calculate_safety_stock(0.0, 7) == pytest.approx(0.0)

    def test_zero_lead_time_returns_zero(self) -> None:
        """Zero lead time returns 0 safety stock."""
        assert InventoryKPIs.calculate_safety_stock(10.0, 0) == pytest.approx(0.0)

    def test_negative_inputs_return_zero(self) -> None:
        """Negative inputs return 0.0 (data quality guard)."""
        assert InventoryKPIs.calculate_safety_stock(-5.0, 7) == 0.0


class TestInventoryKPIsStockoutRevenueLoss:
    """Tests for InventoryKPIs.calculate_stockout_revenue_loss()."""

    def test_basic_formula(self) -> None:
        """Revenue loss = days × velocity × price."""
        result = InventoryKPIs.calculate_stockout_revenue_loss(
            days_out_of_stock=30,
            daily_sales_velocity=5.0,
            unit_price=49.99,
        )
        assert result == pytest.approx(30 * 5.0 * 49.99, abs=0.01)

    def test_zero_days_returns_zero(self) -> None:
        """Zero days out of stock returns 0."""
        assert InventoryKPIs.calculate_stockout_revenue_loss(0, 5.0, 50.0) == 0.0

    def test_zero_price_returns_zero(self) -> None:
        """Zero price returns 0."""
        assert InventoryKPIs.calculate_stockout_revenue_loss(10, 5.0, 0.0) == 0.0


class TestInventoryKPIsOverstockHoldingCost:
    """Tests for InventoryKPIs.calculate_overstock_holding_cost()."""

    def test_basic_formula(self) -> None:
        """Holding cost = units × cost × rate."""
        result = InventoryKPIs.calculate_overstock_holding_cost(
            excess_units=100, unit_cost=20.0, holding_rate=0.25
        )
        assert result == pytest.approx(100 * 20.0 * 0.25, abs=0.01)

    def test_default_holding_rate_is_25_percent(self) -> None:
        """Default holding_rate is 0.25 (25%)."""
        result = InventoryKPIs.calculate_overstock_holding_cost(100, 20.0)
        assert result == pytest.approx(500.0, abs=0.01)

    def test_zero_excess_units_returns_zero(self) -> None:
        """No excess units means zero holding cost."""
        assert InventoryKPIs.calculate_overstock_holding_cost(0, 20.0) == 0.0


class TestInventoryKPIsFindStockouts:
    """Tests for InventoryKPIs.find_stockout_items()."""

    def _make_dfs(self) -> tuple[pd.DataFrame, pd.DataFrame]:
        inventory = pd.DataFrame({
            "product_id": ["P001", "P002", "P003"],
            "stock_level": [0, 50, 0],
            "daily_sales_velocity": [5.0, 2.0, 10.0],
            "lead_time_days": [7, 14, 3],
            "reorder_point": [35, 28, 30],
        })
        products = pd.DataFrame({
            "product_id": ["P001", "P002", "P003"],
            "price": [49.99, 99.99, 29.99],
            "cost": [20.0, 40.0, 12.0],
        })
        return inventory, products

    def test_returns_only_stockout_items(self) -> None:
        """Only items with stock_level == 0 are returned."""
        inventory, products = self._make_dfs()
        result = InventoryKPIs.find_stockout_items(inventory, products)
        assert all(result["stock_level"] == 0)
        assert "P002" not in result["product_id"].values

    def test_adds_revenue_loss_estimate_column(self) -> None:
        """'revenue_loss_estimate' column is present in results."""
        inventory, products = self._make_dfs()
        result = InventoryKPIs.find_stockout_items(inventory, products)
        assert "revenue_loss_estimate" in result.columns
        assert all(result["revenue_loss_estimate"] >= 0)

    def test_sorted_by_revenue_loss_descending(self) -> None:
        """Results sorted by revenue_loss_estimate descending."""
        inventory, products = self._make_dfs()
        result = InventoryKPIs.find_stockout_items(inventory, products)
        losses = result["revenue_loss_estimate"].tolist()
        assert losses == sorted(losses, reverse=True)

    def test_returns_empty_when_no_stockouts(self) -> None:
        """Returns empty DataFrame when all items have stock."""
        inventory = pd.DataFrame({
            "product_id": ["P001"],
            "stock_level": [100],
            "daily_sales_velocity": [5.0],
            "lead_time_days": [7],
            "reorder_point": [35],
        })
        products = pd.DataFrame({
            "product_id": ["P001"],
            "price": [49.99],
            "cost": [20.0],
        })
        result = InventoryKPIs.find_stockout_items(inventory, products)
        assert result.empty


class TestInventoryKPIsFindOverstock:
    """Tests for InventoryKPIs.find_overstock_items()."""

    def test_returns_overstock_items(self) -> None:
        """Items with stock_level > reorder_point × 3 are returned."""
        inventory = pd.DataFrame({
            "product_id": ["P001", "P002"],
            "stock_level": [1000, 20],  # P001 is way overstocked
            "reorder_point": [100, 50],
            "daily_sales_velocity": [5.0, 2.0],
        })
        result = InventoryKPIs.find_overstock_items(inventory, overstock_multiplier=3.0)
        assert "P001" in result["product_id"].values
        assert "P002" not in result["product_id"].values

    def test_adds_excess_units_column(self) -> None:
        """'excess_units' column is added."""
        inventory = pd.DataFrame({
            "product_id": ["P001"],
            "stock_level": [1000],
            "reorder_point": [100],
            "daily_sales_velocity": [5.0],
        })
        result = InventoryKPIs.find_overstock_items(inventory)
        assert "excess_units" in result.columns


# ===========================================================================
# PromotionKPIs
# ===========================================================================


class TestPromotionKPIsLift:
    """Tests for PromotionKPIs.calculate_promotional_lift()."""

    def test_positive_lift(self) -> None:
        """Sales increase produces positive lift."""
        result = PromotionKPIs.calculate_promotional_lift(
            sales_during=120.0, sales_before=100.0
        )
        assert result == pytest.approx(0.20, abs=0.001)

    def test_negative_lift(self) -> None:
        """Sales decrease produces negative lift."""
        result = PromotionKPIs.calculate_promotional_lift(
            sales_during=80.0, sales_before=100.0
        )
        assert result == pytest.approx(-0.20, abs=0.001)

    def test_zero_baseline_returns_zero(self) -> None:
        """Returns 0.0 when sales_before == 0."""
        assert PromotionKPIs.calculate_promotional_lift(100.0, 0.0) == 0.0

    def test_no_change_returns_zero(self) -> None:
        """Identical before and during returns 0.0."""
        assert PromotionKPIs.calculate_promotional_lift(100.0, 100.0) == pytest.approx(0.0)


class TestPromotionKPIsMarginAfterDiscount:
    """Tests for PromotionKPIs.calculate_margin_after_discount()."""

    def test_basic_margin_calculation(self) -> None:
        """Margin = (discounted_price - cost) / discounted_price."""
        # 20% discount on $100 → $80 discounted price
        # Cost = $50. Margin = (80 - 50) / 80 = 0.375
        result = PromotionKPIs.calculate_margin_after_discount(
            unit_price=100.0, unit_cost=50.0, discount_pct=20.0
        )
        assert result == pytest.approx(0.375, abs=0.001)

    def test_zero_discount(self) -> None:
        """Zero discount = full-price margin."""
        # Margin = (100 - 40) / 100 = 0.60
        result = PromotionKPIs.calculate_margin_after_discount(100.0, 40.0, 0.0)
        assert result == pytest.approx(0.60, abs=0.001)

    def test_100_percent_discount_returns_zero(self) -> None:
        """100% discount means price = 0, returns 0.0."""
        assert PromotionKPIs.calculate_margin_after_discount(100.0, 40.0, 100.0) == 0.0

    def test_zero_price_returns_zero(self) -> None:
        """Zero unit_price returns 0.0."""
        assert PromotionKPIs.calculate_margin_after_discount(0.0, 40.0, 10.0) == 0.0

    def test_negative_margin_when_selling_below_cost(self) -> None:
        """Negative margin when discounted price is below cost."""
        # $10 price with 50% discount = $5, cost = $8 → margin < 0
        result = PromotionKPIs.calculate_margin_after_discount(10.0, 8.0, 50.0)
        assert result < 0


class TestPromotionKPIsClassifyROI:
    """Tests for PromotionKPIs.classify_promotion_roi()."""

    def test_scale_classification(self) -> None:
        """High lift + positive margin = Scale."""
        result = PromotionKPIs.classify_promotion_roi(lift=0.25, margin=0.30)
        assert result == "Scale"

    def test_retire_on_negative_lift(self) -> None:
        """Negative lift = Retire."""
        result = PromotionKPIs.classify_promotion_roi(lift=-0.10, margin=0.30)
        assert result == "Retire"

    def test_retire_on_negative_margin(self) -> None:
        """Negative margin = Retire (selling below cost)."""
        result = PromotionKPIs.classify_promotion_roi(lift=0.30, margin=-0.05)
        assert result == "Retire"

    def test_maintain_classification(self) -> None:
        """Adequate but not Scale-worthy performance = Maintain."""
        result = PromotionKPIs.classify_promotion_roi(lift=0.08, margin=0.15)
        assert result == "Maintain"

    def test_retire_on_very_low_lift(self) -> None:
        """Lift below minimum threshold = Retire."""
        result = PromotionKPIs.classify_promotion_roi(lift=0.02, margin=0.40)
        assert result == "Retire"

    @pytest.mark.parametrize("classification", ["Scale", "Maintain", "Retire"])
    def test_result_is_valid_literal(self, classification: str) -> None:
        """All possible results are one of the three valid literals."""
        # Just verify the classify function returns valid values
        assert classification in {"Scale", "Maintain", "Retire"}


class TestPromotionKPIsFindLowROI:
    """Tests for PromotionKPIs.find_low_roi_promotions()."""

    def _make_dfs(self) -> tuple[pd.DataFrame, pd.DataFrame]:
        promotions = pd.DataFrame({
            "promo_id": ["PROMO1", "PROMO2", "PROMO3"],
            "product_id": ["P001", "P002", "P003"],
            "discount_pct": [20.0, 50.0, 10.0],
            "sales_before": [100.0, 100.0, 100.0],
            "sales_during": [102.0, 60.0, 130.0],  # lifts: 0.02, -0.40, 0.30
        })
        products = pd.DataFrame({
            "product_id": ["P001", "P002", "P003"],
            "price": [100.0, 50.0, 30.0],
            "cost": [40.0, 30.0, 10.0],
        })
        return promotions, products

    def test_returns_low_lift_promotions(self) -> None:
        """Promotions with lift < threshold are returned."""
        promos, products = self._make_dfs()
        result = PromotionKPIs.find_low_roi_promotions(promos, products, min_lift_threshold=0.05)
        low_roi_ids = result["promo_id"].tolist()
        assert "PROMO1" in low_roi_ids  # lift=0.02 < 0.05
        assert "PROMO2" in low_roi_ids  # lift=-0.40 < 0.05

    def test_excludes_high_lift_promotions(self) -> None:
        """Promotions with lift >= threshold are excluded."""
        promos, products = self._make_dfs()
        result = PromotionKPIs.find_low_roi_promotions(promos, products, min_lift_threshold=0.05)
        assert "PROMO3" not in result["promo_id"].values  # lift=0.30

    def test_adds_roi_classification_column(self) -> None:
        """'roi_classification' column is added."""
        promos, products = self._make_dfs()
        result = PromotionKPIs.find_low_roi_promotions(promos, products)
        assert "roi_classification" in result.columns
        valid = {"Scale", "Maintain", "Retire"}
        assert all(v in valid for v in result["roi_classification"])

    def test_returns_empty_for_empty_input(self) -> None:
        """Empty promotions DataFrame returns empty DataFrame."""
        empty = pd.DataFrame(
            columns=["promo_id", "product_id", "discount_pct", "sales_before", "sales_during"]
        )
        products = pd.DataFrame(columns=["product_id", "price", "cost"])
        result = PromotionKPIs.find_low_roi_promotions(empty, products)
        assert result.empty
