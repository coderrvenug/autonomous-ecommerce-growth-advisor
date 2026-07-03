"""
src.config.agent_config — Agent Model Configuration Registry
=============================================================
Defines the AgentModelConfig model and the default registry mapping each
agent ID to its Gemini model settings.

To upgrade an agent to gemini-2.5-pro, change its model_id here only.
No agent business logic needs to be modified.

Ref: ADR-003 Decision §3 (Agent-Model Configuration Decoupling)
     Engineering Plan S4.1
"""

from __future__ import annotations

from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# Agent ID constants
# These string identifiers are used as keys throughout the system.
# Ref: PROJECT_CONTEXT.md §3 Agent Responsibility Matrix
# ---------------------------------------------------------------------------
AGENT_TRUST_SECURITY = "trust_security"
AGENT_SEARCH_INSIGHTS = "search_insights"
AGENT_INVENTORY_HEALTH = "inventory_health"
AGENT_PROMOTION_ADVISOR = "promotion_advisor"
AGENT_GROWTH_STRATEGIST = "growth_strategist"

ALL_AGENT_IDS = [
    AGENT_TRUST_SECURITY,
    AGENT_SEARCH_INSIGHTS,
    AGENT_INVENTORY_HEALTH,
    AGENT_PROMOTION_ADVISOR,
    AGENT_GROWTH_STRATEGIST,
]

DEFAULT_MODEL_ID = "gemini-2.5-flash"

# Fallback models registry (Attempted in priority order when quota limits are reached)
# Ref: OBJECTIVE - Fallback order
GEMINI_FALLBACK_MODELS = [
    "gemini-3.5-flash",
    "gemini-3.1-flash-lite",
    "gemini-2.5-flash-lite",
    "gemini-3-flash-preview",
    "gemini-2.5-flash",
    "gemini-2.0-flash-lite",
    "gemini-2.0-flash",
]


class AgentModelConfig(BaseModel):
    """
    Configuration for a single agent's LLM model selection.

    Consumed by: ModelProvider._load_default_config()

    To upgrade an agent from gemini-2.5-flash to gemini-2.5-pro,
    update the model_id field for the target agent in DEFAULT_AGENT_CONFIGS.

    Ref: ADR-003 Decision §2 & §3 | Engineering Plan S4.1
    """

    agent_id: str = Field(description="Unique agent identifier string.")
    model_id: str = Field(
        default=DEFAULT_MODEL_ID,
        description="Gemini model identifier. Defaults to gemini-2.5-flash per ADR-003.",
    )
    temperature: float = Field(
        default=0.2,
        ge=0.0,
        le=2.0,
        description="LLM sampling temperature. Low values for deterministic outputs.",
    )
    max_output_tokens: int = Field(
        default=4096,
        gt=0,
        description="Maximum tokens in the model's response.",
    )


# ---------------------------------------------------------------------------
# Default registry: all five agents → gemini-2.5-flash
# Ref: ADR-003 Decision §1
# ---------------------------------------------------------------------------
DEFAULT_AGENT_CONFIGS: dict[str, AgentModelConfig] = {
    AGENT_TRUST_SECURITY: AgentModelConfig(
        agent_id=AGENT_TRUST_SECURITY,
        model_id=DEFAULT_MODEL_ID,
        temperature=0.1,  # Security checks need deterministic outputs
        max_output_tokens=1024,
    ),
    AGENT_SEARCH_INSIGHTS: AgentModelConfig(
        agent_id=AGENT_SEARCH_INSIGHTS,
        model_id=DEFAULT_MODEL_ID,
        temperature=0.3,
        max_output_tokens=4096,
    ),
    AGENT_INVENTORY_HEALTH: AgentModelConfig(
        agent_id=AGENT_INVENTORY_HEALTH,
        model_id=DEFAULT_MODEL_ID,
        temperature=0.3,
        max_output_tokens=4096,
    ),
    AGENT_PROMOTION_ADVISOR: AgentModelConfig(
        agent_id=AGENT_PROMOTION_ADVISOR,
        model_id=DEFAULT_MODEL_ID,
        temperature=0.3,
        max_output_tokens=4096,
    ),
    AGENT_GROWTH_STRATEGIST: AgentModelConfig(
        agent_id=AGENT_GROWTH_STRATEGIST,
        model_id=DEFAULT_MODEL_ID,
        temperature=0.4,  # Strategist needs slightly more creative synthesis
        max_output_tokens=8192,
    ),
}
