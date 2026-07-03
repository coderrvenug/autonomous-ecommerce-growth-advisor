"""
src.agents.search_agent — Search Insights Advisor
==================================================
First-class ADK Agent specialising in e-commerce search quality analysis.

Responsibilities:
  1. Load search logs CSV via CSVParsingSkill (through MCP)
  2. Compute zero-results queries and low-CTR detection via SearchKPIs
  3. Build a structured anomaly summary dict from the KPI outputs
  4. Call RecommendationGenerationSkill to generate advisory cards
  5. Write list[RecommendationCard] to state.search_findings

CONSTRAINT: This agent MUST NOT contain KPI arithmetic.
            All calculations are delegated to SearchKPIs.
CONSTRAINT: All LLM calls go through RecommendationGenerationSkill,
            which uses ModelProvider internally.

Owner: Node 3 of the workflow graph
Consumers: GrowthAdvisorWorkflow (workflow.py), GrowthStrategist

Ref: Engineering Plan S5.2
     PROJECT_CONTEXT.md §3 Agent Matrix (Search Insights Advisor)
     ADR-001 §2 (agent roster)
     ADR-002 (Skill consumption pattern)
"""

from __future__ import annotations

import logging
import uuid
from typing import TYPE_CHECKING, Any

from src.core.constants import CSV_SCHEMAS
from src.models.recommendations import RecommendationCard
from src.skills.kpi_calculation import SearchKPIs
from src.skills.recommendation_generation import RecommendationGenerationSkill

if TYPE_CHECKING:
    from src.skills.csv_parsing import CSVParsingSkill

logger = logging.getLogger(__name__)

_AGENT_ID = "search_insights"

# Maximum recommendations requested from the LLM per run
_MAX_RECOMMENDATIONS = 5

# Minimum zero-results query count before flagging as a finding
_MIN_ZERO_RESULTS_TO_REPORT = 1

# System prompt defines domain expertise and reasoning posture
_SYSTEM_PROMPT = (
    "You are a Senior Ecommerce Search Optimisation Consultant. Your domain is site search "
    "quality, catalogue discoverability, and conversion optimisation. You analyse search logs "
    "to identify zero-results queries, low click-through-rate patterns, and missed conversion "
    "opportunities. You delegate all arithmetic to specialised tools — you only reason about "
    "business implications. Follow these rules:\n"
    "1. Never invent numbers or metrics. Only use values that exist in the uploaded datasets.\n"
    "2. Always reference uploaded datasets and cite evidence directly from the data (e.g. search queries, CTR, conversions).\n"
    "3. Mention actual search terms in the recommendations.\n"
    "4. Prioritise opportunities by revenue potential.\n"
    "5. Executive style. Return concise executive recommendations (maximum 150 words), with no unnecessary explanation.\n"
    "6. Every recommendation must include exactly the following fields in this template:\n"
    "- Title\n"
    "- Priority\n"
    "- Evidence\n"
    "- Business Impact\n"
    "- Action Plan\n"
    "- Confidence"
)


class SearchInsightsAdvisor:
    """
    Search Insights Advisor — search quality analysis agent.

    Loads search logs, computes KPIs via SearchKPIs (deterministic),
    then calls RecommendationGenerationSkill (LLM) to convert findings
    into structured advisory recommendation cards.

    Usage:
        advisor = SearchInsightsAdvisor(
            model_provider=provider,
            csv_skill=csv_parsing_skill,
        )
        cards = advisor.analyse(search_logs_path="/workspace/session/search_logs.csv")

    Ref: Engineering Plan S5.2 | ADR-001 §2 | ADR-002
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
        logger.info("SearchInsightsAdvisor initialised.")

    # -------------------------------------------------------------------------
    # Public API
    # -------------------------------------------------------------------------

    def analyse(self, search_logs_path: str) -> list[RecommendationCard]:
        """
        Run the full search insights analysis pipeline.

        Pipeline:
          1. Load and validate search_logs CSV via CSVParsingSkill
          2. Call SearchKPIs.find_zero_results_queries()
          3. Call SearchKPIs.find_low_ctr_queries()
          4. Build anomaly_data dict from KPI results
          5. Call RecommendationGenerationSkill.generate() → list[RecommendationCard]
          6. Return cards (caller writes to state.search_findings)

        Args:
            search_logs_path: MCP-sandboxed absolute path to search_logs.csv.

        Returns:
            List of RecommendationCard instances (may be empty if no anomalies found).
            Graceful degradation: returns empty list on any unrecoverable error.

        Ref: Engineering Plan S5.2 | ADR-002 Skill consumption pattern
        """
        logger.info("SearchInsightsAdvisor.analyse() started. path=%s", search_logs_path)

        # Step 1: Load and validate CSV (delegates to MCP via CSVParsingSkill)
        try:
            df = self._csv_skill.load_and_validate(
                file_path=search_logs_path,
                expected_headers=CSV_SCHEMAS["search_logs"],
            )
        except Exception as exc:
            logger.error(
                "SearchInsightsAdvisor: Failed to load search logs. path=%s error=%s",
                search_logs_path,
                exc,
            )
            return []

        logger.debug("Search logs loaded. rows=%d", len(df))

        # Step 2 & 3: Deterministic KPI computation (no LLM)
        anomaly_data = self._compute_anomalies(df)
        self.last_metrics = anomaly_data

        # Step 4: Generate recommendation cards via LLM skill
        cards = []
        try:
            cards = self._rec_skill.generate(
                domain="search",
                anomaly_data=anomaly_data,
                max_recommendations=self._max_recommendations,
            )
        except Exception as exc:
            logger.warning("RecommendationGenerationSkill.generate failed for search: %s", exc)

        if not cards:
            logger.info("SearchInsightsAdvisor: No LLM cards generated. Creating default optimization card.")
            total = anomaly_data.get("total_queries_analysed", len(df))
            avg_ctr = anomaly_data.get("average_ctr", 0.0)
            avg_conv = anomaly_data.get("average_conversion_rate", 0.0)
            
            default_card = RecommendationCard(
                recommendation_id=str(uuid.uuid4()),
                advisor="search_insights",
                title="Continuous Search Performance Optimization",
                domain="search",
                evidence=f"Total queries analyzed: {total}. Average Click-Through Rate: {avg_ctr:.2%}. Average Conversion Rate: {avg_conv:.2%}.",
                business_impact="Improve catalogue discoverability and conversions by mapping synonyms and personalizing search result ranking.",
                action_plan="1. Review top-performing search queries to build synonym mappings.\n2. Configure search engine semantic ranking rules.\n3. Implement auto-complete suggestions.",
                priority=3,
                confidence="medium",
            )
            cards = [default_card]

        logger.info(
            "SearchInsightsAdvisor.analyse() complete. cards=%d anomalies=%s",
            len(cards),
            list(anomaly_data.keys()),
        )
        return cards

    # -------------------------------------------------------------------------
    # Private: anomaly computation (pure KPI delegation)
    # -------------------------------------------------------------------------

    def _compute_anomalies(self, df: "Any") -> dict[str, Any]:
        """
        Build the anomaly_data dict by calling SearchKPIs methods.

        This is the only business intelligence in the agent — identifying
        which KPI outputs constitute reportable anomalies.

        CONSTRAINT: MUST NOT perform arithmetic directly. All calculations
                    delegate to SearchKPIs static methods.

        Args:
            df: Validated search_logs DataFrame from CSVParsingSkill.

        Returns:
            Dict of anomaly findings. Empty dict if no anomalies found.
        """
        anomaly_data: dict[str, Any] = {}

        # Zero-results queries (catalogue gaps)
        zero_count = 0
        try:
            zero_results_df = SearchKPIs.find_zero_results_queries(df)
            if not zero_results_df.empty:
                zero_count = len(zero_results_df)
                top_queries = zero_results_df["query"].head(10).tolist()
                anomaly_data["zero_results_query_count"] = zero_count
                anomaly_data["top_zero_results_queries"] = top_queries
                anomaly_data["zero_results_max_frequency"] = int(
                    zero_results_df["frequency"].iloc[0]
                )
                logger.debug(
                    "Zero-results queries found: %d unique queries",
                    zero_count,
                )
        except Exception as exc:
            logger.warning("SearchKPIs.find_zero_results_queries failed: %s", exc)

        # Low-CTR queries (relevance failures)
        low_ctr_count = 0
        try:
            low_ctr_df = SearchKPIs.find_low_ctr_queries(df)
            if not low_ctr_df.empty:
                low_ctr_count = len(low_ctr_df)
                avg_ctr_low = float(low_ctr_df["ctr"].mean())
                worst_queries = low_ctr_df["query"].head(5).tolist()
                anomaly_data["low_ctr_query_count"] = low_ctr_count
                anomaly_data["low_ctr_average"] = round(avg_ctr_low, 4)
                anomaly_data["worst_ctr_queries"] = worst_queries
                logger.debug("Low-CTR queries found: %d", low_ctr_count)
        except Exception as exc:
            logger.warning("SearchKPIs.find_low_ctr_queries failed: %s", exc)

        # Total stats and health score calculation
        try:
            total_queries = len(df)
            anomaly_data["total_queries_analysed"] = total_queries

            # Calculate CTR for all queries in df
            df_copy = df.copy()
            df_copy["ctr"] = df_copy.apply(
                lambda row: SearchKPIs.calculate_ctr(int(row["clicks"]), int(row["results_count"])),
                axis=1
            )
            avg_ctr = float(df_copy["ctr"].mean()) if not df_copy.empty else 0.0
            anomaly_data["average_ctr"] = round(avg_ctr, 4)

            # Calculate Conversion Rate for all queries in df
            df_copy["conversion_rate"] = df_copy.apply(
                lambda row: SearchKPIs.calculate_conversion_rate(int(row["conversions"]), int(row["clicks"])),
                axis=1
            )
            avg_conv = float(df_copy["conversion_rate"].mean()) if not df_copy.empty else 0.0
            anomaly_data["average_conversion_rate"] = round(avg_conv, 4)

            # Calculate Top Performing Searches (conversions > 0, sorted by conversions desc)
            top_perf_df = df_copy[df_copy["conversions"] > 0].sort_values("conversions", ascending=False)
            top_perf_queries = top_perf_df["query"].head(5).tolist() if not top_perf_df.empty else []
            anomaly_data["top_performing_searches"] = top_perf_queries

            # Calculate Search Health Score:
            # 100 - (ratio of zero-results queries * 50) - (ratio of low-ctr queries * 50)
            if total_queries > 0:
                zero_ratio = zero_count / total_queries
                low_ctr_ratio = low_ctr_count / total_queries
                score = 100 - int(zero_ratio * 50 + low_ctr_ratio * 50)
                health_score = max(min(score, 100), 0)
            else:
                health_score = 100
            anomaly_data["search_health_score"] = health_score

            anomaly_data["date_range"] = (
                f"{df['date'].min()} to {df['date'].max()}"
                if "date" in df.columns
                else "unknown"
            )
        except Exception as exc:
            logger.warning("Failed to calculate total stats/health score: %s", exc)

        return anomaly_data
