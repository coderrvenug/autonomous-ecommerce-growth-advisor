"""
src.config — ModelProvider & Agent Configuration Registry
===========================================================
Provides the ModelProvider class that resolves agent string identifiers
to fully configured Gemini model instances.

Ref: ADR-003 (LLM Strategy & ModelProvider Abstraction)
     Engineering Plan S4.1
"""

from src.config.agent_config import AgentModelConfig
from src.config.model_provider import ModelProvider

__all__ = [
    "AgentModelConfig",
    "ModelProvider",
]
