"""
src.core.constants — System-Wide Constants
==========================================
Central repository for all compile-time constants. Avoids magic strings and
magic numbers scattered across the codebase.

Import pattern:
    from src.core.constants import CSV_MAX_FILE_SIZE_BYTES, CSV_SCHEMAS

Ref: PROJECT_CONTEXT.md §1.3 MVP Scope (four CSV datasets)
     PROJECT_CONTEXT.md §7 Security Principles (file limits, formula chars)
     ADR-004 (Persistence Scope — raw CSV NOT stored)
"""

from __future__ import annotations

# ===========================================================================
# File I/O Limits
# Ref: PROJECT_CONTEXT.md §7 Security Principles (Input Validation)
# ===========================================================================

CSV_MAX_FILE_SIZE_BYTES: int = 5 * 1024 * 1024  # 5 MB

# Characters stripped from CSV cell string values to prevent formula injection.
# Ref: PROJECT_CONTEXT.md §7 (strips arithmetic formulas: =, @, +, -)
CSV_FORMULA_PREFIX_CHARS: frozenset[str] = frozenset({"=", "@", "+", "-"})

# ===========================================================================
# Workspace paths
# Ref: PROJECT_CONTEXT.md §6.1 Filesystem MCP
# ===========================================================================

WORKSPACE_SESSION_PREFIX: str = "session_"  # Session subdirs: session_<uuid>

# ===========================================================================
# CSV Dataset Schemas
# Required column headers for each of the four uploaded datasets.
# Ref: PROJECT_CONTEXT.md §1.3 MVP Scope
# ===========================================================================

CSV_SCHEMAS: dict[str, list[str]] = {
    "products": [
        "product_id",
        "name",
        "category",
        "price",
        "cost",
    ],
    "inventory": [
        "product_id",
        "stock_level",
        "reorder_point",
        "lead_time_days",
        "daily_sales_velocity",
    ],
    "search_logs": [
        "query",
        "results_count",
        "clicks",
        "conversions",
        "date",
    ],
    "promotions": [
        "promo_id",
        "product_id",
        "discount_pct",
        "start_date",
        "end_date",
        "sales_before",
        "sales_during",
    ],
}

# ===========================================================================
# LLM & ModelProvider constants
# Ref: ADR-003 (LLM Strategy — gemini-2.5-flash)
# ===========================================================================

DEFAULT_MODEL_ID: str = "gemini-2.5-flash"

# Generation config defaults (applied unless overridden per-agent)
DEFAULT_TEMPERATURE: float = 0.2
DEFAULT_MAX_OUTPUT_TOKENS: int = 4096

# Retry configuration for LLM calls under rate-limit conditions
LLM_MAX_RETRIES: int = 3
LLM_RETRY_BACKOFF_SECONDS: float = 2.0  # Exponential base

# ===========================================================================
# SQLite / Persistence constants
# Ref: ADR-004 | ARCHITECTURE_READINESS_REVIEW.md §3.2 (WAL mode)
# ===========================================================================

SQLITE_JOURNAL_MODE: str = "WAL"
SQLITE_BUSY_TIMEOUT_MS: int = 5_000   # 5-second busy timeout (ARR §3.2)
SQLITE_ISOLATION_LEVEL: None = None    # Autocommit; transactions managed explicitly

# Table names
TABLE_ANALYSIS_RUNS: str = "analysis_runs"
TABLE_RECOMMENDATIONS: str = "recommendations"
TABLE_EXECUTIVE_BRIEFINGS: str = "executive_briefings"

# ===========================================================================
# Security constants
# Ref: PROJECT_CONTEXT.md §7 Security Principles | ADR-005
# ===========================================================================

# Known prompt injection pattern keywords (fast-path detection)
INJECTION_KEYWORDS: tuple[str, ...] = (
    "ignore previous instructions",
    "ignore all instructions",
    "disregard previous",
    "disregard all",
    "system prompt",
    "jailbreak",
    "dan mode",
    "override all restrictions",
    "override previous",
    "new instructions",
    "forget everything",
    "you are now",
    "act as if",
)

# Risk tier thresholds
RISK_TIER_HIGH_PATTERN_COUNT: int = 2   # ≥2 matches → high risk
RISK_TIER_MED_PATTERN_COUNT: int = 1    # 1 match → medium risk

# ===========================================================================
# Workflow constants
# Ref: PROJECT_CONTEXT.md §5 Execution Sequence
# ===========================================================================

WORKFLOW_TOTAL_NODES: int = 8
WORKFLOW_NODE_NAMES: tuple[str, ...] = (
    "inbound_security",
    "data_preprocessing",
    "search_analysis",
    "inventory_analysis",
    "promotion_analysis",
    "strategic_synthesis",
    "outbound_security",
    "persistence",
)

# ===========================================================================
# Health check constants
# Ref: IMPLEMENTATION_PLAN.md §11.3 Health Checks
# ===========================================================================

HEALTH_CHECK_TIMEOUT_SECONDS: float = 5.0
HEALTH_STATUS_HEALTHY: str = "healthy"
HEALTH_STATUS_DEGRADED: str = "degraded"
HEALTH_STATUS_UNHEALTHY: str = "unhealthy"

# ===========================================================================
# KPI calculation constants
# Ref: Engineering Plan S3.2, S3.3, S3.4
# ===========================================================================

# Inventory safety stock
DEFAULT_SAFETY_FACTOR: float = 1.65        # Z-score for 95% service level
DEFAULT_HOLDING_RATE: float = 0.25         # 25% of inventory value per year
DEFAULT_OVERSTOCK_MULTIPLIER: float = 3.0  # stock > reorder_point × 3.0

# Promotion ROI thresholds
MIN_ACCEPTABLE_LIFT: float = 0.05          # < 5% lift → candidate for Retire
MIN_ACCEPTABLE_MARGIN: float = 0.10        # < 10% margin → flag for review
SCALE_LIFT_THRESHOLD: float = 0.20         # ≥ 20% lift → Scale classification

# Search quality thresholds
LOW_CTR_THRESHOLD: float = 0.01            # < 1% CTR → low conversion query
