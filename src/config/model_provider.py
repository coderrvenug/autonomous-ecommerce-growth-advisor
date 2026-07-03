"""
src.config.model_provider — ModelProvider LLM Registry (Complete Implementation)
==================================================================================
Provides the ModelProvider class that resolves agent string IDs to fully
configured Gemini Client instances. This is the single gateway through
which ALL LLM calls flow — no agent may instantiate Gemini clients directly.

Design:
  - Uses google.genai (the current Gemini Python SDK, replacing deprecated google.generativeai)
  - Resolves agent_id → AgentModelConfig → genai.Client at get_model() time
  - Caches constructed clients so repeated get_model() calls are cheap
  - Supports per-agent model overrides via config_overrides parameter
  - Provides retry logic for transient API failures (rate limits, timeouts)

Thread safety:
  ModelProvider instances are NOT thread-safe (Streamlit runs in a single
  thread per session). A new instance is created per ApplicationContainer.

Ref: ADR-003 (LLM Strategy & ModelProvider Abstraction)
     Engineering Plan S4.1
     PROJECT_CONTEXT.md §3 Agent Matrix (LLM Core column — gemini-2.5-flash)
"""

from __future__ import annotations

import logging

from google import genai
from google.genai import errors
from google.genai import types as genai_types

from src.config.agent_config import (
    DEFAULT_AGENT_CONFIGS,
    DEFAULT_MODEL_ID,
    GEMINI_FALLBACK_MODELS,
    AgentModelConfig,
)
from src.core.constants import LLM_MAX_RETRIES, LLM_RETRY_BACKOFF_SECONDS
from src.core.exceptions import ModelProviderError

logger = logging.getLogger(__name__)


class ModelProvider:
    """
    Central registry resolving agent IDs to configured Gemini model clients.

    The ModelProvider is constructed once per application lifetime (inside
    ApplicationContainer) and injected into all agents via dependency injection.

    Upgrade path (ADR-003 Decision §3):
        To upgrade a single agent from gemini-2.5-flash to gemini-2.5-pro
        without touching agent code, pass config_overrides at construction:

            provider = ModelProvider(
                api_key=settings.gemini_api_key,
                config_overrides={"growth_strategist": "gemini-2.5-pro"}
            )

    Example:
        provider = ModelProvider(api_key=os.environ["GEMINI_API_KEY"])
        model = provider.get_model("search_insights")
        response = model.generate_content("Analyse this data...")
    """

    def __init__(
        self,
        api_key: str,
        config_overrides: dict[str, str] | None = None,
    ) -> None:
        """
        Initialise the ModelProvider and configure the Gemini SDK.

        Args:
            api_key:          Gemini API key from GEMINI_API_KEY env var.
            config_overrides: Optional mapping of agent_id → model_id strings
                              to override the default model for specific agents.
                              Example: {"growth_strategist": "gemini-2.5-pro"}

        Raises:
            ModelProviderError: If the API key is empty or SDK configuration fails.
        """
        if not api_key or not api_key.strip():
            raise ModelProviderError(
                "GEMINI_API_KEY must not be empty.",
                context={"hint": "Set GEMINI_API_KEY in your .env file."},
            )

        self._api_key = api_key.strip()
        self._config_overrides: dict[str, str] = config_overrides or {}
        self._configs: dict[str, AgentModelConfig] = self._load_default_config()
        self._model_cache: dict[str, genai.Client] = {}

        self._apply_overrides()
        self._configure_sdk()

        logger.info(
            "ModelProvider initialised. default_model=%s overrides=%s",
            DEFAULT_MODEL_ID,
            list(self._config_overrides.keys()),
        )

    # =========================================================================
    # Public API
    # =========================================================================

    def get_model(self, agent_id: str) -> genai.Client:

        """
        Return a cached, configured GenerativeModel for the given agent_id.

        Models are constructed on first access and cached for subsequent calls.
        Caching avoids repeated SDK initialisation overhead during a workflow run.

        Args:
            agent_id: One of the five agent ID constants from agent_config.py.
                      Unknown IDs fall back to the default model configuration.

        Returns:
            A configured google.generativeai.GenerativeModel instance.

        Raises:
            ModelProviderError: If the model cannot be constructed (invalid model_id,
                                 SDK error, etc.).

        Ref: ADR-003 Decision §2 (ModelProvider Abstraction)
        """
        if agent_id in self._model_cache:
            return self._model_cache[agent_id]

        config = self.get_config(agent_id)
        model_id = config.model_id

        try:
            client = genai.Client(api_key=self._api_key)
            # Store client + model_id together as a tuple for generate_content calls
            self._model_cache[agent_id] = client  # type: ignore[assignment]

            logger.debug(
                "Gemini client constructed. agent_id=%s model_id=%s temperature=%s",
                agent_id,
                model_id,
                config.temperature,
            )
            return client  # type: ignore[return-value]

        except Exception as exc:
            raise ModelProviderError(
                f"Failed to construct Gemini client for agent '{agent_id}' "
                f"using model '{model_id}': {exc}",
                agent_id=agent_id,
                model_id=model_id,
                context={"error": str(exc)},
            ) from exc

    def get_config(self, agent_id: str) -> AgentModelConfig:
        """
        Return the AgentModelConfig for the given agent_id.

        Falls back to a default config using DEFAULT_MODEL_ID if agent_id is unknown.
        This allows new agents to be introduced without updating the registry.

        Args:
            agent_id: Agent identifier string.

        Returns:
            AgentModelConfig with model_id, temperature, and max_output_tokens.
        """
        if agent_id in self._configs:
            return self._configs[agent_id]
        logger.warning(
            "Unknown agent_id '%s'. Using default model config (%s).",
            agent_id,
            DEFAULT_MODEL_ID,
        )
        return AgentModelConfig(agent_id=agent_id, model_id=DEFAULT_MODEL_ID)

    def _is_quota_or_availability_error(self, exc: Exception) -> bool:
        """
        Determine if an exception is due to quota/rate limit exhaustion or model unavailability.
        Returns True if it is a retryable quota/availability error, False otherwise.
        """
        # 1. Check if it's a known API error with status code
        if isinstance(exc, errors.APIError):
            code = getattr(exc, "code", None)
            if code in (401, 403):
                return False  # Authentication errors
            if code == 400:
                return False  # Validation/prompt errors
            if code in (429, 503):
                return True  # Quota (429) or Service/Model Unavailable (503)

        # 2. Fallback to string matching for other exception types or generic wrappers
        err_msg = str(exc).lower()

        # Explicitly check for non-retryable categories first
        # Authentication errors
        auth_keywords = ("401", "403", "api key", "invalid key", "unauthorized", "forbidden", "credentials", "auth")
        if any(k in err_msg for k in auth_keywords):
            return False

        # Validation or prompt errors
        validation_keywords = ("400", "invalid argument", "bad request", "validation", "safety", "blocked", "filter", "candidate")
        if any(k in err_msg for k in validation_keywords):
            return False

        # Quota or availability errors
        quota_availability_keywords = (
            "429", "503", "quota", "rate limit", "limit exceeded",
            "resourceexhausted", "resource exhausted", "unavailable", "temp"
        )
        if any(k in err_msg for k in quota_availability_keywords):
            return True

        return False

    def generate_with_retry(
        self,
        agent_id: str,
        prompt: str,
        max_retries: int = LLM_MAX_RETRIES,
        backoff_seconds: float = LLM_RETRY_BACKOFF_SECONDS,
    ) -> str:
        """
        Generate content with automatic fallback to alternative Gemini models on quota limit or
        service availability errors.

        Attempt models in the priority order: gemini-3.5-flash, gemini-3.1-flash-lite, etc.

        Args:
            agent_id:        Agent ID whose model config is resolved.
            prompt:          Text prompt to send to the model.
            max_retries:     Ignored in fallback mode as retry is delegated to model sequence.
            backoff_seconds: Ignored in fallback mode.

        Returns:
            Generated text response as a string.

        Raises:
            ModelProviderError: If all models in the fallback list fail, or on a non-retryable
                                 error (auth, validation, safety).

        Ref: ADR-003 Decision §2
        """
        client = self.get_model(agent_id)  # Returns genai.Client
        config = self.get_config(agent_id)
        configured_model_id = config.model_id

        # Determine the sequence of models to try
        models_to_try = list(GEMINI_FALLBACK_MODELS)
        # If the configured model is not in the fallback list, prepend it so we attempt it first
        if configured_model_id not in models_to_try:
            models_to_try.insert(0, configured_model_id)

        generate_config = genai_types.GenerateContentConfig(
            temperature=config.temperature,
            max_output_tokens=config.max_output_tokens,
        )

        last_exc: Exception | None = None

        for idx, model_id in enumerate(models_to_try):
            # Log standard using message
            if idx == 0:
                logger.info("Using model %s", model_id)
            else:
                logger.info("Using fallback model %s", model_id)

            try:
                logger.debug(
                    "LLM call starting. agent_id=%s model=%s prompt_len=%d",
                    agent_id,
                    model_id,
                    len(prompt),
                )
                response = client.models.generate_content(  # type: ignore[union-attr]
                    model=model_id,
                    contents=prompt,
                    config=generate_config,
                )

                # Extract text safely — some responses may be blocked
                if not response.candidates:
                    raise ModelProviderError(
                        f"Empty candidates in model response for agent '{agent_id}'. "
                        "The content may have been blocked by safety filters.",
                        agent_id=agent_id,
                        model_id=model_id,
                    )

                text: str = response.text or ""
                logger.debug(
                    "LLM call succeeded. agent_id=%s response_len=%d",
                    agent_id,
                    len(text),
                )
                return text

            except ModelProviderError:
                # Do not retry our own safety/prompt validation errors
                raise

            except Exception as exc:
                last_exc = exc

                # Determine if the error is a quota or availability error
                if self._is_quota_or_availability_error(exc):
                    logger.warning("Quota exhausted for %s", model_id)
                    if idx < len(models_to_try) - 1:
                        next_model = models_to_try[idx + 1]
                        logger.info("Switching to %s", next_model)
                        continue
                    else:
                        logger.error("All Gemini models exhausted.")
                        break
                else:
                    # Non-quota/availability error (e.g. auth, validation, prompt error)
                    # We do NOT fallback or retry, we raise it immediately!
                    raise ModelProviderError(
                        f"LLM generation failed for agent '{agent_id}' using model '{model_id}' "
                        f"due to a non-retryable error: {exc}",
                        agent_id=agent_id,
                        model_id=model_id,
                        context={"error": str(exc)},
                    ) from exc

        # If we got here, all models failed (were exhausted)
        raise ModelProviderError(
            f"All Gemini models exhausted. LLM generation failed for agent '{agent_id}'.",
            agent_id=agent_id,
            model_id=configured_model_id,
            context={"last_error": str(last_exc)},
        )

    def get_all_configs(self) -> dict[str, AgentModelConfig]:
        """
        Return a copy of the current agent configuration registry.

        Useful for debugging and the Streamlit agent trace panel.
        """
        return dict(self._configs)

    def clear_model_cache(self) -> None:
        """
        Clear the internal model cache, forcing re-construction on next get_model().

        Useful in tests when config overrides change between test cases.
        """
        self._model_cache.clear()
        logger.debug("Model cache cleared.")

    # =========================================================================
    # Private helpers
    # =========================================================================

    def _configure_sdk(self) -> None:
        """
        Validate the API key format for the google.genai SDK.

        The google.genai Client is constructed per get_model() call with the
        api_key passed directly — no global configure() call is required.

        Raises:
            ModelProviderError: If the API key appears invalid.
        """
        try:
            # Lightweight validation — just verify the key is non-empty
            if not self._api_key:
                raise ValueError("API key is empty")
            logger.debug("Gemini SDK (google.genai) ready. Key length=%d.", len(self._api_key))
        except Exception as exc:
            raise ModelProviderError(
                f"Failed to validate Gemini API key: {exc}",
                context={"error": str(exc)},
            ) from exc

    def _load_default_config(self) -> dict[str, AgentModelConfig]:
        """Return a deep copy of the default agent configuration registry."""
        return {k: v.model_copy() for k, v in DEFAULT_AGENT_CONFIGS.items()}

    def _resolve_model_id(self, agent_id: str) -> str:
        """Resolve agent_id to a model string identifier."""
        return self._configs[agent_id].model_id if agent_id in self._configs else DEFAULT_MODEL_ID

    def _apply_overrides(self) -> None:
        """Apply config_overrides to the loaded configuration registry."""
        for agent_id, model_id in self._config_overrides.items():
            if agent_id in self._configs:
                self._configs[agent_id] = self._configs[agent_id].model_copy(
                    update={"model_id": model_id}
                )
                logger.info(
                    "Agent model overridden. agent_id=%s model_id=%s",
                    agent_id,
                    model_id,
                )
            else:
                logger.warning(
                    "Config override ignored — unknown agent_id: '%s'.",
                    agent_id,
                )

    def __repr__(self) -> str:
        configs_summary = {
            aid: cfg.model_id for aid, cfg in self._configs.items()
        }
        return f"ModelProvider(configs={configs_summary})"
