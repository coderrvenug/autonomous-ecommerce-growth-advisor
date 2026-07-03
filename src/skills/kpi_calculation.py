"""
src.skills.kpi_calculation — Deterministic KPI Calculation Skill
=================================================================
All e-commerce business mathematics live here. Every function is pure,
stateless, and deterministic — no LLM calls, no I/O, no side effects.

CONSTRAINT: Agents MUST NOT contain KPI arithmetic. All calculations must be
delegated to this module. This ensures 100% unit-testable, reproducible results.

Classes:
  SearchKPIs      — CTR, conversion rate, zero-results and low-CTR detection
  InventoryKPIs   — Safety stock, stockout revenue loss, overstock holding cost
  PromotionKPIs   — Promotional lift, margin after discount, ROI classification

All methods are @staticmethod — no instance state is required or permitted.

Owners: Search Insights Advisor, Inventory Health Advisor, Promotion Advisor,
        Growth Strategist (ROI aggregation)

Ref: Engineering Plan S3.2 (Search), S3.3 (Inventory), S3.4 (Promotions)
     PROJECT_CONTEXT.md §4 Skill Matrix (KPI Calculation)
     PROJECT_CONTEXT.md §10 Principle 4 (deterministic Python for calculations)
     ADR-002 Skill 2 | IMPLEMENTATION_PLAN.md TSK-2.2, §5.2
"""

from __future__ import annotations

import logging
from typing import Literal

import pandas as pd

from src.core.constants import (
    DEFAULT_HOLDING_RATE,
    DEFAULT_OVERSTOCK_MULTIPLIER,
    DEFAULT_SAFETY_FACTOR,
    LOW_CTR_THRESHOLD,
    MIN_ACCEPTABLE_LIFT,
    MIN_ACCEPTABLE_MARGIN,
    SCALE_LIFT_THRESHOLD,
)

logger = logging.getLogger(__name__)


# ===========================================================================
# Search KPIs
# Ref: Engineering Plan S3.2
# ===========================================================================


class SearchKPIs:
    """
    Deterministic search metric calculations.

    All methods are static — no instance state required.

    Ref: Engineering Plan S3.2 | ADR-002 Skill 2
    """

    @staticmethod
    def calculate_ctr(clicks: int, impressions: int) -> float:
        """
        Calculate Click-Through Rate.

        Formula: CTR = clicks / impressions
        Returns 0.0 when impressions == 0 to prevent ZeroDivisionError.

        Args:
            clicks:      Number of clicks on search results.
            impressions: Number of times results were shown (results_count).

        Returns:
            CTR as a float in [0.0, 1.0]. Values above 1.0 are clamped to 1.0
            only if clicks somehow exceeds impressions (data quality guard).

        Ref: Engineering Plan S3.2
        """
        if impressions <= 0:
            return 0.0
        return min(clicks / impressions, 1.0)

    @staticmethod
    def calculate_conversion_rate(conversions: int, clicks: int) -> float:
        """
        Calculate search-to-purchase conversion rate.

        Formula: Conversion Rate = conversions / clicks
        Returns 0.0 when clicks == 0.

        Args:
            conversions: Number of purchases originating from search clicks.
            clicks:      Number of search result clicks.

        Returns:
            Conversion rate as a float in [0.0, 1.0].
        """
        if clicks <= 0:
            return 0.0
        return min(conversions / clicks, 1.0)

    @staticmethod
    def find_zero_results_queries(search_df: pd.DataFrame) -> pd.DataFrame:
        """
        Return rows where results_count == 0, sorted by query frequency descending.

        Zero-results queries represent catalogue gaps — products customers are
        searching for that do not exist in the product catalogue.

        Args:
            search_df: DataFrame with columns: query, results_count, clicks,
                       conversions, date. Must have been validated by CSVParsingSkill.

        Returns:
            Filtered DataFrame of zero-results queries, sorted descending by
            frequency (number of occurrences per query).

        Ref: Engineering Plan S3.2
        """
        zero_results = search_df[search_df["results_count"] == 0].copy()
        if zero_results.empty:
            return zero_results

        # Group by query to count occurrences, then sort
        freq = (
            zero_results.groupby("query")
            .size()
            .reset_index(name="frequency")
            .sort_values("frequency", ascending=False)
        )
        return freq

    @staticmethod
    def find_low_ctr_queries(
        search_df: pd.DataFrame,
        ctr_threshold: float = LOW_CTR_THRESHOLD,
    ) -> pd.DataFrame:
        """
        Return queries where calculated CTR falls below the threshold.

        Low-CTR queries indicate result quality issues — customers see results
        but are not clicking them, suggesting relevance or ranking problems.

        Args:
            search_df:     DataFrame with query, results_count, clicks columns.
            ctr_threshold: CTR below this value is flagged (default 0.01 = 1%).

        Returns:
            Filtered DataFrame with an additional 'ctr' column, sorted by
            ctr ascending (worst first).

        Ref: Engineering Plan S3.2 | src.core.constants.LOW_CTR_THRESHOLD
        """
        df = search_df.copy()
        df["ctr"] = df.apply(
            lambda row: SearchKPIs.calculate_ctr(
                int(row["clicks"]), int(row["results_count"])
            ),
            axis=1,
        )
        low_ctr = df[df["ctr"] < ctr_threshold].sort_values("ctr")
        return low_ctr

    @staticmethod
    def find_low_conversion_queries(
        search_df: pd.DataFrame,
        ctr_threshold: float = LOW_CTR_THRESHOLD,
    ) -> pd.DataFrame:
        """
        Return rows where calculated CTR falls below the threshold.

        Alias for find_low_ctr_queries() retained for ADR-002 interface compatibility.

        Args:
            search_df:     DataFrame with search log columns.
            ctr_threshold: CTR threshold. Queries below this are returned.

        Returns:
            Filtered DataFrame with 'ctr' column, sorted ascending.
        """
        return SearchKPIs.find_low_ctr_queries(search_df, ctr_threshold)


# ===========================================================================
# Inventory KPIs
# Ref: Engineering Plan S3.3
# ===========================================================================


class InventoryKPIs:
    """
    Deterministic inventory health metric calculations.

    All methods are static — no instance state required.

    Ref: Engineering Plan S3.3 | ADR-002 Skill 2
    """

    @staticmethod
    def calculate_safety_stock(
        daily_sales_velocity: float,
        lead_time_days: int,
        safety_factor: float = DEFAULT_SAFETY_FACTOR,
    ) -> float:
        """
        Calculate the recommended safety stock quantity.

        Formula: Safety Stock = safety_factor × daily_velocity × lead_time_days

        The default safety_factor of 1.65 corresponds to a 95% service level
        (Z-score for the normal distribution at 95th percentile).

        Args:
            daily_sales_velocity: Average units sold per day.
            lead_time_days:       Supplier lead time in days.
            safety_factor:        Z-score for desired service level.
                                  Default 1.65 = 95% service level.

        Returns:
            Recommended safety stock quantity (float, may be fractional).

        Ref: Engineering Plan S3.3 | src.core.constants.DEFAULT_SAFETY_FACTOR
        """
        if daily_sales_velocity < 0 or lead_time_days < 0:
            return 0.0
        return safety_factor * daily_sales_velocity * lead_time_days

    @staticmethod
    def calculate_stockout_revenue_loss(
        days_out_of_stock: int,
        daily_sales_velocity: float,
        unit_price: float,
    ) -> float:
        """
        Estimate revenue lost during a stockout period.

        Formula: Revenue Loss = days_oos × daily_velocity × unit_price

        This is a conservative estimate assuming 100% demand fulfilment would
        have been achieved without the stockout.

        Args:
            days_out_of_stock:    Number of days the item was out of stock.
            daily_sales_velocity: Average units sold per day (pre-stockout).
            unit_price:           Selling price per unit.

        Returns:
            Estimated revenue loss as a float (non-negative).
        """
        if days_out_of_stock <= 0 or daily_sales_velocity <= 0 or unit_price <= 0:
            return 0.0
        return days_out_of_stock * daily_sales_velocity * unit_price

    @staticmethod
    def calculate_overstock_holding_cost(
        excess_units: int,
        unit_cost: float,
        holding_rate: float = DEFAULT_HOLDING_RATE,
    ) -> float:
        """
        Calculate annualised holding cost for excess inventory.

        Formula: Holding Cost = excess_units × unit_cost × holding_rate

        The default holding_rate of 0.25 represents 25% of inventory value
        per year (industry standard for warehousing + capital cost).

        Args:
            excess_units: Number of units held above the target stock level.
            unit_cost:    Cost of goods per unit (not selling price).
            holding_rate: Annual holding cost as a fraction of inventory value.
                          Default 0.25 = 25% per year.

        Returns:
            Annual holding cost for the excess inventory (float).

        Ref: Engineering Plan S3.3 | src.core.constants.DEFAULT_HOLDING_RATE
        """
        if excess_units <= 0 or unit_cost <= 0:
            return 0.0
        return excess_units * unit_cost * holding_rate

    @staticmethod
    def calculate_capital_tied_up(excess_units: int, unit_cost: float) -> float:
        """
        Calculate capital tied up in excess inventory.

        Formula: Capital Tied Up = excess_units × unit_cost

        Args:
            excess_units: Number of excess units held.
            unit_cost:    Cost of goods per unit.

        Returns:
            Capital tied up in excess units (float).
        """
        if excess_units <= 0 or unit_cost <= 0:
            return 0.0
        return excess_units * unit_cost

    @staticmethod
    def find_stockout_items(
        inventory_df: pd.DataFrame,
        products_df: pd.DataFrame,
    ) -> pd.DataFrame:
        """
        Return items with stock_level == 0 with estimated revenue loss column.

        Merges inventory and products DataFrames on product_id to obtain
        unit price for revenue loss calculation.

        Args:
            inventory_df: DataFrame with product_id, stock_level,
                          daily_sales_velocity, lead_time_days.
            products_df:  DataFrame with product_id, price, cost.

        Returns:
            DataFrame of stockout items with added 'revenue_loss_estimate' column.
            Returns empty DataFrame if no stockouts exist.

        Ref: Engineering Plan S3.3
        """
        stockouts = inventory_df[inventory_df["stock_level"] == 0].copy()
        if stockouts.empty:
            stockouts["revenue_loss_estimate"] = pd.Series(dtype=float)
            return stockouts

        # Merge to get pricing data and metadata
        cols_to_use = [col for col in ["product_id", "name", "category", "price", "cost"] if col in products_df.columns]
        merged = stockouts.merge(
            products_df[cols_to_use],
            on="product_id",
            how="left",
        )

        # Estimate 30-day revenue loss where stock is zero
        merged["revenue_loss_estimate"] = merged.apply(
            lambda row: InventoryKPIs.calculate_stockout_revenue_loss(
                days_out_of_stock=30,  # Conservative 30-day estimate
                daily_sales_velocity=float(row.get("daily_sales_velocity", 0) or 0),
                unit_price=float(row.get("price", 0) or 0),
            ),
            axis=1,
        )

        # Calculate safety stock
        merged["safety_stock"] = merged.apply(
            lambda row: InventoryKPIs.calculate_safety_stock(
                daily_sales_velocity=float(row.get("daily_sales_velocity", 0) or 0),
                lead_time_days=int(row.get("lead_time_days", 0) or 0),
            ),
            axis=1,
        )

        return merged.sort_values("revenue_loss_estimate", ascending=False)

    @staticmethod
    def find_overstock_items(
        inventory_df: pd.DataFrame,
        products_df: pd.DataFrame | None = None,
        overstock_multiplier: float = DEFAULT_OVERSTOCK_MULTIPLIER,
    ) -> pd.DataFrame:
        """
        Return items where stock_level > reorder_point × overstock_multiplier.

        Items flagged as overstock are holding excessive capital in inventory.
        The default multiplier of 3.0 means stock is 3× the normal reorder level.

        Args:
            inventory_df:        DataFrame with product_id, stock_level, reorder_point.
            products_df:         Optional DataFrame with product_id, price, cost, name, category.
            overstock_multiplier: Multiplier applied to reorder_point for the
                                   overstock threshold. Default 3.0.

        Returns:
            Filtered DataFrame of overstocked items, sorted by stock_level descending.

        Ref: Engineering Plan S3.3 | src.core.constants.DEFAULT_OVERSTOCK_MULTIPLIER
        """
        df = inventory_df.copy()
        threshold = df["reorder_point"] * overstock_multiplier
        overstock = df[df["stock_level"] > threshold].copy()
        overstock["overstock_threshold"] = threshold[overstock.index]
        overstock["excess_units"] = (
            overstock["stock_level"] - overstock["overstock_threshold"]
        ).astype(int)

        if products_df is not None and not products_df.empty:
            cols_to_use = [col for col in ["product_id", "name", "category", "price", "cost"] if col in products_df.columns]
            overstock = overstock.merge(
                products_df[cols_to_use],
                on="product_id",
                how="left",
            )
            if overstock.empty:
                overstock["capital_tied_up"] = pd.Series(dtype=float)
                overstock["holding_cost_annual"] = pd.Series(dtype=float)
                overstock["safety_stock"] = pd.Series(dtype=float)
            else:
                # Calculate holding cost and capital tied up using actual product cost
                overstock["capital_tied_up"] = overstock.apply(
                    lambda row: InventoryKPIs.calculate_capital_tied_up(
                        excess_units=int(row.get("excess_units", 0) or 0),
                        unit_cost=float(row.get("cost", 0) or 0),
                    ),
                    axis=1,
                )
                overstock["holding_cost_annual"] = overstock.apply(
                    lambda row: InventoryKPIs.calculate_overstock_holding_cost(
                        excess_units=int(row.get("excess_units", 0) or 0),
                        unit_cost=float(row.get("cost", 0) or 0),
                    ),
                    axis=1,
                )
                # Calculate safety stock
                overstock["safety_stock"] = overstock.apply(
                    lambda row: InventoryKPIs.calculate_safety_stock(
                        daily_sales_velocity=float(row.get("daily_sales_velocity", 0) or 0),
                        lead_time_days=int(row.get("lead_time_days", 0) or 0),
                    ),
                    axis=1,
                )

        return overstock.sort_values("stock_level", ascending=False)


# ===========================================================================
# Promotion KPIs
# Ref: Engineering Plan S3.4
# ===========================================================================


class PromotionKPIs:
    """
    Deterministic promotional ROI metric calculations.

    All methods are static — no instance state required.

    Ref: Engineering Plan S3.4 | ADR-002 Skill 2
    """

    @staticmethod
    def calculate_promotional_lift(
        sales_during: float,
        sales_before: float,
    ) -> float:
        """
        Calculate promotional sales lift as a fractional change.

        Formula: Lift = (sales_during - sales_before) / sales_before
        Returns 0.0 when sales_before == 0 to prevent ZeroDivisionError.

        Args:
            sales_during: Total sales units/revenue during the promotion period.
            sales_before: Baseline sales units/revenue before the promotion.

        Returns:
            Lift as a float. Positive = sales increase, negative = sales decrease.
            Example: 0.20 means 20% sales lift.
        """
        if sales_before <= 0:
            return 0.0
        return (sales_during - sales_before) / sales_before

    @staticmethod
    def calculate_margin_after_discount(
        unit_price: float,
        unit_cost: float,
        discount_pct: float,
    ) -> float:
        """
        Calculate gross margin percentage after applying a promotional discount.

        Formula:
          discounted_price = unit_price × (1 - discount_pct / 100)
          margin = (discounted_price - unit_cost) / discounted_price

        Returns 0.0 if discounted_price <= 0 (prevents division by zero).

        Args:
            unit_price:   Full selling price per unit (pre-discount).
            unit_cost:    Cost of goods sold per unit.
            discount_pct: Discount percentage (0–100). Example: 20 = 20% off.

        Returns:
            Gross margin as a float. Example: 0.30 = 30% margin.
            Negative values indicate selling below cost.
        """
        if unit_price <= 0:
            return 0.0
        discounted_price = unit_price * (1.0 - discount_pct / 100.0)
        if discounted_price <= 0:
            return 0.0
        return (discounted_price - unit_cost) / discounted_price

    @staticmethod
    def classify_promotion_roi(
        lift: float,
        margin: float,
    ) -> Literal["Scale", "Maintain", "Retire"]:
        """
        Classify a promotion's ROI into a strategic action category.

        Classification rules:
          'Scale'    — lift ≥ SCALE_LIFT_THRESHOLD (0.20) AND margin ≥ MIN_ACCEPTABLE_MARGIN
          'Retire'   — lift < MIN_ACCEPTABLE_LIFT (0.05) OR margin < 0
          'Maintain' — everything else (adequate performance, not compelling enough to Scale)

        Args:
            lift:   Promotional lift fraction (from calculate_promotional_lift).
            margin: Gross margin fraction (from calculate_margin_after_discount).

        Returns:
            One of 'Scale', 'Maintain', or 'Retire'.

        Ref: Engineering Plan S3.4 | src.core.constants (thresholds)
        """
        # Retire: below minimum acceptable performance
        if lift < MIN_ACCEPTABLE_LIFT or margin < 0:
            return "Retire"

        # Scale: strong positive performance on both axes
        if lift >= SCALE_LIFT_THRESHOLD and margin >= MIN_ACCEPTABLE_MARGIN:
            return "Scale"

        # Maintain: adequate but not compelling
        return "Maintain"

    @staticmethod
    def find_low_roi_promotions(
        promotions_df: pd.DataFrame,
        products_df: pd.DataFrame,
        min_lift_threshold: float = MIN_ACCEPTABLE_LIFT,
    ) -> pd.DataFrame:
        """
        Return promotions where calculated lift < min_lift_threshold.

        Merges promotions with products to obtain pricing data for margin
        calculation, then computes lift per row and filters.

        Args:
            promotions_df:     DataFrame with promo_id, product_id, discount_pct,
                               sales_before, sales_during.
            products_df:       DataFrame with product_id, price, cost.
            min_lift_threshold: Lift threshold below which a promotion is flagged.
                                Default 0.05 = 5% lift threshold.

        Returns:
            DataFrame of low-ROI promotions with 'lift', 'margin', and
            'roi_classification' columns added. Sorted by lift ascending.

        Ref: Engineering Plan S3.4
        """
        if promotions_df.empty:
            return promotions_df.copy()

        # Merge to get cost/price
        merged = promotions_df.merge(
            products_df[["product_id", "price", "cost"]],
            on="product_id",
            how="left",
        )

        # Compute lift and margin per promotion
        merged["lift"] = merged.apply(
            lambda row: PromotionKPIs.calculate_promotional_lift(
                sales_during=float(row.get("sales_during", 0) or 0),
                sales_before=float(row.get("sales_before", 0) or 0),
            ),
            axis=1,
        )
        merged["margin"] = merged.apply(
            lambda row: PromotionKPIs.calculate_margin_after_discount(
                unit_price=float(row.get("price", 0) or 0),
                unit_cost=float(row.get("cost", 0) or 0),
                discount_pct=float(row.get("discount_pct", 0) or 0),
            ),
            axis=1,
        )
        merged["roi_classification"] = merged.apply(
            lambda row: PromotionKPIs.classify_promotion_roi(row["lift"], row["margin"]),
            axis=1,
        )

        low_roi = merged[merged["lift"] < min_lift_threshold].sort_values("lift")
        return low_roi
