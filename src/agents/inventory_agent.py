"""
src.agents.inventory_agent — Inventory Health Advisor
======================================================
First-class ADK Agent specialising in e-commerce inventory health analysis.

Responsibilities:
  1. Load inventory CSV and products CSV via CSVParsingSkill (through MCP)
  2. Compute stockout items, overstock items, safety stock via InventoryKPIs
  3. Build a structured anomaly summary dict from the KPI outputs
  4. Call RecommendationGenerationSkill to generate advisory cards
  5. Write list[RecommendationCard] to state.inventory_findings

CONSTRAINT: This agent MUST NOT contain KPI arithmetic.
            All calculations are delegated to InventoryKPIs.

Owner: Node 4 of the workflow graph
Consumers: GrowthAdvisorWorkflow (workflow.py), GrowthStrategist

Ref: Engineering Plan S5.3
     PROJECT_CONTEXT.md §3 Agent Matrix (Inventory Health Advisor)
     ADR-001 §3 (agent roster)
     ADR-002 (Skill consumption pattern)
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

import pandas as pd

from src.models.recommendations import RecommendationCard
from src.skills.kpi_calculation import InventoryKPIs
from src.skills.recommendation_generation import RecommendationGenerationSkill

if TYPE_CHECKING:
    from src.skills.csv_parsing import CSVParsingSkill

logger = logging.getLogger(__name__)

_AGENT_ID = "inventory_health"
_MAX_RECOMMENDATIONS = 5

_SYSTEM_PROMPT = (
    "You are a Senior Supply Chain Consultant working for Amazon. Your domain is inventory "
    "management, safety stock optimisation, stockout prevention, and overstock cost reduction. "
    "You analyse inventory and product data to identify revenue at risk from stockouts, capital "
    "tied up in overstock, and supply chain vulnerabilities. You delegate all arithmetic to "
    "specialised tools — you only reason about business implications. Follow these rules:\n"
    "1. Never invent numbers or assumptions. Only use values that exist in the uploaded datasets.\n"
    "2. Always reference uploaded datasets and cite evidence directly from the data.\n"
    "3. Reference actual product names instead of product IDs (e.g. refer to 'Laptop Stand' rather than just 'P1005').\n"
    "4. Quantify business impact. Business impact calculations must use the actual product cost.\n"
    "5. Prioritise findings. Use 'Critical', 'High', 'Medium', 'Low' based on severity.\n"
    "6. Executive style. Return concise executive recommendations (maximum 150 words), with no unnecessary explanation, using bullet points.\n"
    "7. Every recommendation must include exactly the following fields in this template:\n"
    "- Title\n"
    "- Priority\n"
    "- Evidence\n"
    "- Business Impact\n"
    "- Action Plan\n"
    "- Confidence\n"
    "8. Every inventory recommendation must explicitly include the following product attributes in its Evidence: "
    "Product Name, Product ID, Category, Cost, Price, Current Stock, Reorder Point, Lead Time, Daily Sales Velocity. "
    "If any of these values are not supplied, state: 'Unable to include because products metadata is not supplied.' "
    "Never invent or hallucinate these values."
)


class InventoryHealthAdvisor:
    """
    Inventory Health Advisor — stock level analysis and optimisation agent.

    Loads inventory and product CSVs, computes inventory KPIs via InventoryKPIs
    (deterministic), then calls RecommendationGenerationSkill (LLM) to generate
    structured advisory cards.

    Usage:
        advisor = InventoryHealthAdvisor(
            model_provider=provider,
            csv_skill=csv_parsing_skill,
        )
        cards = advisor.analyse(
            inventory_df=inventory_df,
            products_df=products_df,
            kpi_calcs=kpi_calcs,
        )

    Ref: Engineering Plan S5.3 | ADR-001 §3 | ADR-002
    """

    def __init__(
        self,
        model_provider: object,
        csv_skill: "CSVParsingSkill",
        max_recommendations: int = _MAX_RECOMMENDATIONS,
    ) -> None:
        """
        Args:
            model_provider:     ModelProvider for LLM calls inside RecommendationGenerationSkill.
            csv_skill:          CSVParsingSkill (MCP-backed) for secure CSV loading.
            max_recommendations: Maximum advisory cards to generate (default 5).
        """
        self._rec_skill = RecommendationGenerationSkill(model_provider=model_provider)  # type: ignore[arg-type]
        self._csv_skill = csv_skill
        self._max_recommendations = max_recommendations
        logger.info("InventoryHealthAdvisor initialised.")

    # -------------------------------------------------------------------------
    # Public API
    # -------------------------------------------------------------------------

    def analyse(
        self,
        inventory_df: pd.DataFrame,
        products_df: pd.DataFrame | None = None,
        kpi_calcs: dict[str, Any] | None = None,
    ) -> list[RecommendationCard]:
        """
        Run the full inventory health analysis pipeline.

        Pipeline:
          1. Accept preprocessed inventory_df, products_df, and kpi_calcs
          2. Fallback: load/compute KPIs if not pre-computed or missing
          3. Enrich anomaly context to contain all 9 product metadata fields
          4. Call RecommendationGenerationSkill.generate() → list[RecommendationCard]

        Args:
            inventory_df: Pre-loaded inventory DataFrame.
            products_df:  Optional products DataFrame.
            kpi_calcs:    Optional pre-calculated inventory KPIs.

        Returns:
            List of RecommendationCard instances. Empty list on any unrecoverable error.

        Ref: Engineering Plan S5.3
        """
        logger.info(
            "InventoryHealthAdvisor.analyse() started. inventory_rows=%d",
            len(inventory_df) if inventory_df is not None else 0,
        )

        if inventory_df is None or inventory_df.empty:
            logger.info("InventoryHealthAdvisor: empty inventory DataFrame.")
            return []

        if products_df is None:
            products_df = pd.DataFrame(columns=["product_id", "name", "category", "price", "cost"])

        # Compute KPIs if not passed from preprocessing pipeline
        if kpi_calcs is None:
            stockouts_df = InventoryKPIs.find_stockout_items(inventory_df, products_df)
            overstock_df = InventoryKPIs.find_overstock_items(inventory_df, products_df)
            kpi_calcs = {
                "stockouts": stockouts_df,
                "overstock": overstock_df,
            }

        # Build enriched anomaly data for LLM
        anomaly_data = self._compute_anomalies(inventory_df, products_df, kpi_calcs)

        if not anomaly_data:
            logger.info("InventoryHealthAdvisor: No significant anomalies detected.")
            return []

        # Step 5: Generate recommendation cards via LLM skill
        cards = self._rec_skill.generate(
            domain="inventory",
            anomaly_data=anomaly_data,
            max_recommendations=self._max_recommendations,
        )

        logger.info(
            "InventoryHealthAdvisor.analyse() complete. cards=%d anomaly_keys=%s",
            len(cards),
            list(anomaly_data.keys()),
        )
        return cards

    # -------------------------------------------------------------------------
    # Private: anomaly computation
    # -------------------------------------------------------------------------

    def _compute_anomalies(
        self,
        inventory_df: pd.DataFrame,
        products_df: pd.DataFrame,
        kpi_calcs: dict[str, Any],
    ) -> dict[str, Any]:
        """
        Build the anomaly_data dict from InventoryKPIs method results.

        CONSTRAINT: MUST NOT perform arithmetic directly. Delegates to InventoryKPIs.

        Args:
            inventory_df: Validated inventory DataFrame.
            products_df:  Validated products DataFrame.
            kpi_calcs:    Pre-calculated KPIs.

        Returns:
            Anomaly findings dict. Empty if no anomalies detected.
        """
        anomaly_data: dict[str, Any] = {}

        # 1. Summary stats
        anomaly_data["total_products_analysed"] = len(inventory_df)
        anomaly_data["total_sku_count"] = int(inventory_df["product_id"].nunique())

        # 2. Stockout analysis
        stockouts_df = kpi_calcs.get("stockouts", pd.DataFrame())
        if not stockouts_df.empty:
            total_revenue_at_risk = float(stockouts_df["revenue_loss_estimate"].sum())
            anomaly_data["stockout_product_count"] = len(stockouts_df)
            anomaly_data["total_revenue_at_risk_30d"] = round(total_revenue_at_risk, 2)

            # Construct detailed stockout list for the LLM with all 9 fields
            stockout_list = []
            for _, row in stockouts_df.iterrows():
                stockout_list.append({
                    "Product Name": str(row.get("name") if pd.notna(row.get("name")) else "N/A"),
                    "Product ID": str(row.get("product_id") if pd.notna(row.get("product_id")) else "N/A"),
                    "Category": str(row.get("category") if pd.notna(row.get("category")) else "N/A"),
                    "Cost": float(row.get("cost")) if pd.notna(row.get("cost")) else "N/A",
                    "Price": float(row.get("price")) if pd.notna(row.get("price")) else "N/A",
                    "Current Stock": int(row.get("stock_level") if pd.notna(row.get("stock_level")) else 0),
                    "Reorder Point": int(row.get("reorder_point") if pd.notna(row.get("reorder_point")) else 0),
                    "Lead Time": int(row.get("lead_time_days") if pd.notna(row.get("lead_time_days")) else 0),
                    "Daily Sales Velocity": float(row.get("daily_sales_velocity") if pd.notna(row.get("daily_sales_velocity")) else 0.0),
                    "safety_stock": float(row.get("safety_stock")) if pd.notna(row.get("safety_stock")) else 0.0,
                    "revenue_loss_estimate_30d": float(row.get("revenue_loss_estimate")) if pd.notna(row.get("revenue_loss_estimate")) else 0.0,
                })
            anomaly_data["stockout_details"] = stockout_list

        # 3. Overstock analysis
        overstock_df = kpi_calcs.get("overstock", pd.DataFrame())
        if not overstock_df.empty:
            anomaly_data["overstock_product_count"] = len(overstock_df)
            anomaly_data["total_excess_units"] = int(overstock_df["excess_units"].sum())
            if "capital_tied_up" in overstock_df:
                anomaly_data["total_capital_tied_up"] = round(float(overstock_df["capital_tied_up"].sum()), 2)
            if "holding_cost_annual" in overstock_df:
                anomaly_data["total_holding_cost_annual"] = round(float(overstock_df["holding_cost_annual"].sum()), 2)

            # Construct detailed overstock list for the LLM with all 9 fields
            overstock_list = []
            for _, row in overstock_df.iterrows():
                overstock_list.append({
                    "Product Name": str(row.get("name") if pd.notna(row.get("name")) else "N/A"),
                    "Product ID": str(row.get("product_id") if pd.notna(row.get("product_id")) else "N/A"),
                    "Category": str(row.get("category") if pd.notna(row.get("category")) else "N/A"),
                    "Cost": float(row.get("cost")) if pd.notna(row.get("cost")) else "N/A",
                    "Price": float(row.get("price")) if pd.notna(row.get("price")) else "N/A",
                    "Current Stock": int(row.get("stock_level") if pd.notna(row.get("stock_level")) else 0),
                    "Reorder Point": int(row.get("reorder_point") if pd.notna(row.get("reorder_point")) else 0),
                    "Lead Time": int(row.get("lead_time_days") if pd.notna(row.get("lead_time_days")) else 0),
                    "Daily Sales Velocity": float(row.get("daily_sales_velocity") if pd.notna(row.get("daily_sales_velocity")) else 0.0),
                    "excess_units": int(row.get("excess_units") if pd.notna(row.get("excess_units")) else 0),
                    "capital_tied_up": float(row.get("capital_tied_up")) if pd.notna(row.get("capital_tied_up")) else 0.0,
                    "holding_cost_annual": float(row.get("holding_cost_annual")) if pd.notna(row.get("holding_cost_annual")) else 0.0,
                    "safety_stock": float(row.get("safety_stock")) if pd.notna(row.get("safety_stock")) else 0.0,
                })
            anomaly_data["overstock_details"] = overstock_list

        return anomaly_data
