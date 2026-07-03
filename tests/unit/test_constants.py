"""
tests.unit.test_constants — Unit Tests for src.core.constants
==============================================================
Verifies correctness of all compile-time constants — particularly the
CSV schema definitions and numeric thresholds critical to KPI calculations.

Ref: Engineering Plan S1.1 | src.core.constants
"""

from __future__ import annotations

import pytest

from src.core.constants import (
    CSV_FORMULA_PREFIX_CHARS,
    CSV_MAX_FILE_SIZE_BYTES,
    CSV_SCHEMAS,
    DEFAULT_HOLDING_RATE,
    DEFAULT_MAX_OUTPUT_TOKENS,
    DEFAULT_MODEL_ID,
    DEFAULT_SAFETY_FACTOR,
    DEFAULT_TEMPERATURE,
    HEALTH_STATUS_DEGRADED,
    HEALTH_STATUS_HEALTHY,
    HEALTH_STATUS_UNHEALTHY,
    INJECTION_KEYWORDS,
    LOW_CTR_THRESHOLD,
    MIN_ACCEPTABLE_LIFT,
    SCALE_LIFT_THRESHOLD,
    SQLITE_BUSY_TIMEOUT_MS,
    SQLITE_JOURNAL_MODE,
    TABLE_ANALYSIS_RUNS,
    TABLE_EXECUTIVE_BRIEFINGS,
    TABLE_RECOMMENDATIONS,
    WORKFLOW_NODE_NAMES,
    WORKFLOW_TOTAL_NODES,
    WORKSPACE_SESSION_PREFIX,
)


class TestFileSizeConstants:
    """Tests for file-size and path constants."""

    def test_max_file_size_is_5mb(self) -> None:
        """CSV_MAX_FILE_SIZE_BYTES should be exactly 5 MB."""
        assert CSV_MAX_FILE_SIZE_BYTES == 5 * 1024 * 1024

    def test_formula_prefix_chars_contains_required_set(self) -> None:
        """Formula prefix chars must include =, @, +, -."""
        assert "=" in CSV_FORMULA_PREFIX_CHARS
        assert "@" in CSV_FORMULA_PREFIX_CHARS
        assert "+" in CSV_FORMULA_PREFIX_CHARS
        assert "-" in CSV_FORMULA_PREFIX_CHARS

    def test_formula_prefix_chars_is_frozenset(self) -> None:
        """CSV_FORMULA_PREFIX_CHARS must be a frozenset (immutable)."""
        assert isinstance(CSV_FORMULA_PREFIX_CHARS, frozenset)

    def test_workspace_session_prefix_is_string(self) -> None:
        assert isinstance(WORKSPACE_SESSION_PREFIX, str)
        assert len(WORKSPACE_SESSION_PREFIX) > 0


class TestCSVSchemas:
    """Tests for CSV dataset schema definitions."""

    def test_all_four_datasets_defined(self) -> None:
        """All four MVP datasets must have schema definitions."""
        required = {"products", "inventory", "search_logs", "promotions"}
        assert required.issubset(set(CSV_SCHEMAS.keys()))

    def test_products_schema_has_required_columns(self) -> None:
        """Products schema includes product_id, name, category, price, cost."""
        required = {"product_id", "name", "category", "price", "cost"}
        assert required.issubset(set(CSV_SCHEMAS["products"]))

    def test_inventory_schema_has_required_columns(self) -> None:
        """Inventory schema includes all required KPI calculation fields."""
        required = {
            "product_id",
            "stock_level",
            "reorder_point",
            "lead_time_days",
            "daily_sales_velocity",
        }
        assert required.issubset(set(CSV_SCHEMAS["inventory"]))

    def test_search_logs_schema_has_required_columns(self) -> None:
        """Search logs schema includes query, results_count, clicks, conversions."""
        required = {"query", "results_count", "clicks", "conversions", "date"}
        assert required.issubset(set(CSV_SCHEMAS["search_logs"]))

    def test_promotions_schema_has_required_columns(self) -> None:
        """Promotions schema includes all ROI calculation fields."""
        required = {
            "promo_id",
            "product_id",
            "discount_pct",
            "start_date",
            "end_date",
            "sales_before",
            "sales_during",
        }
        assert required.issubset(set(CSV_SCHEMAS["promotions"]))

    def test_all_schema_values_are_non_empty_lists(self) -> None:
        """Every schema entry is a non-empty list of strings."""
        for dataset_name, columns in CSV_SCHEMAS.items():
            assert isinstance(columns, list), f"{dataset_name} schema is not a list"
            assert len(columns) > 0, f"{dataset_name} schema is empty"
            for col in columns:
                assert isinstance(col, str), f"{dataset_name}.{col} is not a string"


class TestLLMConstants:
    """Tests for LLM model configuration constants."""

    def test_default_model_id_is_flash(self) -> None:
        """ADR-003 mandates gemini-2.5-flash as the default model."""
        assert DEFAULT_MODEL_ID == "gemini-2.5-flash"

    def test_temperature_is_low(self) -> None:
        """Default temperature should be low for deterministic outputs."""
        assert 0.0 <= DEFAULT_TEMPERATURE <= 0.5

    def test_max_output_tokens_is_positive(self) -> None:
        assert DEFAULT_MAX_OUTPUT_TOKENS > 0


class TestSQLiteConstants:
    """Tests for SQLite configuration constants."""

    def test_journal_mode_is_wal(self) -> None:
        """WAL mode is mandated by ARCHITECTURE_READINESS_REVIEW.md §3.2."""
        assert SQLITE_JOURNAL_MODE == "WAL"

    def test_busy_timeout_is_5_seconds(self) -> None:
        """5-second busy timeout is specified in ARR §3.2."""
        assert SQLITE_BUSY_TIMEOUT_MS == 5_000

    def test_table_names_are_correct(self) -> None:
        """Verify table names match the DDL in sqlite_server.py."""
        assert TABLE_ANALYSIS_RUNS == "analysis_runs"
        assert TABLE_RECOMMENDATIONS == "recommendations"
        assert TABLE_EXECUTIVE_BRIEFINGS == "executive_briefings"


class TestWorkflowConstants:
    """Tests for workflow node constants."""

    def test_total_nodes_is_eight(self) -> None:
        """The workflow has exactly 8 nodes per PROJECT_CONTEXT.md §5."""
        assert WORKFLOW_TOTAL_NODES == 8

    def test_node_names_length_matches_total(self) -> None:
        """WORKFLOW_NODE_NAMES tuple length matches WORKFLOW_TOTAL_NODES."""
        assert len(WORKFLOW_NODE_NAMES) == WORKFLOW_TOTAL_NODES

    def test_security_nodes_are_present(self) -> None:
        """Inbound and outbound security nodes must be named."""
        assert "inbound_security" in WORKFLOW_NODE_NAMES
        assert "outbound_security" in WORKFLOW_NODE_NAMES


class TestHealthCheckConstants:
    """Tests for health check status constants."""

    def test_three_distinct_status_values(self) -> None:
        """The three health statuses must be distinct strings."""
        statuses = {HEALTH_STATUS_HEALTHY, HEALTH_STATUS_DEGRADED, HEALTH_STATUS_UNHEALTHY}
        assert len(statuses) == 3


class TestKPIConstants:
    """Tests for KPI calculation threshold constants."""

    def test_safety_factor_for_95_percent_service_level(self) -> None:
        """Safety factor 1.65 corresponds to 95% service level (Z-score)."""
        assert DEFAULT_SAFETY_FACTOR == pytest.approx(1.65, abs=0.01)

    def test_holding_rate_is_25_percent(self) -> None:
        """Default holding rate is 25% per year."""
        assert DEFAULT_HOLDING_RATE == pytest.approx(0.25, abs=0.001)

    def test_low_ctr_threshold(self) -> None:
        """Low CTR threshold is 1%."""
        assert LOW_CTR_THRESHOLD == pytest.approx(0.01, abs=0.001)

    def test_min_acceptable_lift(self) -> None:
        """Minimum acceptable lift is 5%."""
        assert MIN_ACCEPTABLE_LIFT == pytest.approx(0.05, abs=0.001)

    def test_scale_threshold_exceeds_min_lift(self) -> None:
        """Scale threshold must be higher than the minimum acceptable lift."""
        assert SCALE_LIFT_THRESHOLD > MIN_ACCEPTABLE_LIFT


class TestInjectionKeywords:
    """Tests for injection detection keyword constants."""

    def test_injection_keywords_is_non_empty_tuple(self) -> None:
        """INJECTION_KEYWORDS must be a non-empty tuple of strings."""
        assert isinstance(INJECTION_KEYWORDS, tuple)
        assert len(INJECTION_KEYWORDS) > 0

    def test_canonical_patterns_present(self) -> None:
        """The most common injection patterns must be in the keyword list."""
        keywords_lower = {k.lower() for k in INJECTION_KEYWORDS}
        # Check that at least some canonical patterns exist
        has_ignore = any("ignore" in k for k in keywords_lower)
        has_jailbreak = any("jailbreak" in k for k in keywords_lower)
        assert has_ignore, "No 'ignore' pattern in INJECTION_KEYWORDS"
        assert has_jailbreak, "No 'jailbreak' pattern in INJECTION_KEYWORDS"
