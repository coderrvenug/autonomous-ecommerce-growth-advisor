"""
src.agents.promotion_agent — Promotion Advisor
==============================================
First-class ADK Agent specialising in promotional ROI analysis.

Responsibilities:
  1. Load promotions CSV and products CSV via CSVParsingSkill (through MCP)
  2. Compute promotional lift, margin erosion, and ROI classification via PromotionKPIs
  3. Build a structured anomaly summary dict from the KPI outputs
  4. Call RecommendationGenerationSkill to generate advisory cards
  5. Write list[RecommendationCard] to state.promotion_findings

CONSTRAINT: This agent MUST NOT contain KPI arithmetic.
            All calculations are delegated to PromotionKPIs.

Owner: Node 5 of the workflow graph
Consumers: GrowthAdvisorWorkflow (workflow.py), GrowthStrategist

Ref: Engineering Plan S5.4
     PROJECT_CONTEXT.md §3 Agent Matrix (Promotion Advisor)
     ADR-001 §4 (agent roster)
     ADR-002 (Skill consumption pattern)
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

import pandas as pd

from src.core.constants import CSV_SCHEMAS
from src.models.recommendations import RecommendationCard
from src.skills.kpi_calculation import PromotionKPIs
from src.skills.recommendation_generation import RecommendationGenerationSkill

if TYPE_CHECKING:
    from src.skills.csv_parsing import CSVParsingSkill

logger = logging.getLogger(__name__)

_AGENT_ID = "promotion_advisor"
_MAX_RECOMMENDATIONS = 5

_SYSTEM_PROMPT = (
    "You are a Retail Promotions Director. Your domain is promotional strategy, sales lift "
    "measurement, margin protection, and promotional ROI optimisation. You analyse promotion "
    "performance data and delegate all arithmetic to specialised tools — you only reason about "
    "business implications. Follow these rules:\n"
    "1. Never invent numbers or financial assumptions. Only use values that exist in the uploaded datasets.\n"
    "2. Always reference uploaded datasets and cite evidence directly from the data (e.g. Lift %, margin, sales count).\n"
    "3. Reference actual product names instead of product IDs (e.g. refer to 'Widget A' rather than just 'P001').\n"
    "4. Identify successful promotions, unsuccessful promotions, and margin risks.\n"
    "5. Executive style. Return concise executive recommendations (maximum 150 words), with no unnecessary explanation.\n"
    "6. Every recommendation must include exactly the following fields in this template:\n"
    "- Title\n"
    "- Priority\n"
    "- Evidence\n"
    "- Business Impact\n"
    "- Action Plan\n"
    "- Confidence"
)


class PromotionAdvisor:
    """
    Promotion Advisor — promotional ROI analysis and optimisation agent.

    Loads promotions and products CSVs, computes ROI metrics via PromotionKPIs
    (deterministic), then calls RecommendationGenerationSkill (LLM) to generate
    structured advisory cards.

    Usage:
        advisor = PromotionAdvisor(
            model_provider=provider,
            csv_skill=csv_parsing_skill,
        )
        cards = advisor.analyse(
            promotions_path="/workspace/session/promotions.csv",
            products_path="/workspace/session/products.csv",
        )

    Ref: Engineering Plan S5.4 | ADR-001 §4 | ADR-002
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
        logger.info("PromotionAdvisor initialised.")

    # -------------------------------------------------------------------------
    # Public API
    # -------------------------------------------------------------------------

    def analyse(
        self,
        promotions_path: str,
        products_path: str,
    ) -> list[RecommendationCard]:
        """
        Run the full promotional ROI analysis pipeline.

        Pipeline:
          1. Load promotions CSV and products CSV via CSVParsingSkill
          2. Call PromotionKPIs.find_low_roi_promotions()
          3. Identify 'Scale' promotions (high lift + healthy margin)
          4. Identify 'Retire' promotions (negative lift or negative margin)
          5. Build anomaly_data dict from all KPI results
          6. Call RecommendationGenerationSkill.generate() → list[RecommendationCard]
          7. Return cards (caller writes to state.promotion_findings)

        Args:
            promotions_path: MCP-sandboxed absolute path to promotions.csv.
            products_path:   MCP-sandboxed absolute path to products.csv.

        Returns:
            List of RecommendationCard instances. Empty list on any unrecoverable error.

        Ref: Engineering Plan S5.4
        """
        logger.info(
            "PromotionAdvisor.analyse() started. promotions=%s products=%s",
            promotions_path,
            products_path,
        )

        # Step 1: Load CSVs
        try:
            promotions_df = self._csv_skill.load_and_validate(
                file_path=promotions_path,
                expected_headers=CSV_SCHEMAS["promotions"],
            )
        except Exception as exc:
            logger.error(
                "PromotionAdvisor: Failed to load promotions CSV. error=%s", exc
            )
            return []

        products_df = None
        if products_path:
            try:
                products_df = self._csv_skill.load_and_validate(
                    file_path=products_path,
                    expected_headers=CSV_SCHEMAS["products"],
                )
            except Exception as exc:
                logger.warning(
                    "PromotionAdvisor: Failed to load products CSV from %s: %s", products_path, exc
                )

        if products_df is None:
            products_df = pd.DataFrame(columns=["product_id", "name", "category", "price", "cost"])

        logger.debug(
            "Promotions loaded. promo_rows=%d product_rows=%d",
            len(promotions_df),
            len(products_df),
        )

        # Steps 2–4: Deterministic KPI computation
        anomaly_data = self._compute_anomalies(promotions_df, products_df)

        if not anomaly_data:
            logger.info("PromotionAdvisor: No significant anomalies detected.")
            return []

        # Step 5: Generate recommendation cards via LLM skill
        cards = self._rec_skill.generate(
            domain="promotion",
            anomaly_data=anomaly_data,
            max_recommendations=self._max_recommendations,
        )

        logger.info(
            "PromotionAdvisor.analyse() complete. cards=%d anomaly_keys=%s",
            len(cards),
            list(anomaly_data.keys()),
        )
        return cards

    # -------------------------------------------------------------------------
    # Private: anomaly computation
    # -------------------------------------------------------------------------

    def _compute_anomalies(
        self, promotions_df: "Any", products_df: "Any"
    ) -> dict[str, Any]:
        """
        Build the anomaly_data dict from PromotionKPIs method results.

        CONSTRAINT: MUST NOT perform arithmetic directly. Delegates to PromotionKPIs.

        Args:
            promotions_df: Validated promotions DataFrame.
            products_df:   Validated products DataFrame.

        Returns:
            Anomaly findings dict. Empty if no anomalies detected.
        """
        anomaly_data: dict[str, Any] = {}

        # Run full ROI analysis with classification
        try:
            all_promos_df = PromotionKPIs.find_low_roi_promotions(
                promotions_df,
                products_df,
                min_lift_threshold=1.0,  # Include ALL to get classifications
            )

            if not all_promos_df.empty and "roi_classification" in all_promos_df.columns:
                # Scale: strong performers to double down on
                scale_df = all_promos_df[all_promos_df["roi_classification"] == "Scale"]
                retire_df = all_promos_df[all_promos_df["roi_classification"] == "Retire"]
                maintain_df = all_promos_df[all_promos_df["roi_classification"] == "Maintain"]

                if not retire_df.empty:
                    anomaly_data["retire_promotion_count"] = len(retire_df)
                    anomaly_data["retire_promo_ids"] = retire_df.get(
                        "promo_id", retire_df.index.to_series().astype(str)
                    ).head(10).tolist()
                    # Average lift for retiring promos
                    if "lift" in retire_df.columns:
                        anomaly_data["retire_avg_lift"] = round(
                            float(retire_df["lift"].mean()), 4
                        )

                if not scale_df.empty:
                    anomaly_data["scale_promotion_count"] = len(scale_df)
                    anomaly_data["scale_promo_ids"] = scale_df.get(
                        "promo_id", scale_df.index.to_series().astype(str)
                    ).head(5).tolist()
                    if "lift" in scale_df.columns:
                        anomaly_data["scale_avg_lift"] = round(
                            float(scale_df["lift"].mean()), 4
                        )

                anomaly_data["maintain_promotion_count"] = len(maintain_df)
                anomaly_data["total_promotions_analysed"] = len(all_promos_df)

        except Exception as exc:
            logger.warning("PromotionKPIs ROI analysis failed: %s", exc)

        # Margin erosion analysis: promotions selling below cost
        try:
            if "discount_pct" in promotions_df.columns:
                # High discount promotions (>40%) flagged as margin erosion risk
                high_discount = promotions_df[promotions_df["discount_pct"] > 40]
                if not high_discount.empty:
                    anomaly_data["high_discount_promotion_count"] = len(high_discount)
                    anomaly_data["max_discount_pct"] = float(
                        promotions_df["discount_pct"].max()
                    )
        except Exception as exc:
            logger.warning("Discount analysis failed: %s", exc)

        return anomaly_data
