"""
tests.unit.test_model_provider — Unit Tests for src.config.model_provider
==========================================================================
Tests ModelProvider construction, config resolution, override application,
and error handling using unittest.mock to avoid real Gemini API calls.

Updated to use google.genai (Client-based) SDK instead of deprecated
google.generativeai (GenerativeModel-based) SDK.

Ref: Engineering Plan S4.1 | ADR-003 | src.config.model_provider
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from src.config.agent_config import (
    AGENT_GROWTH_STRATEGIST,
    AGENT_SEARCH_INSIGHTS,
    AGENT_TRUST_SECURITY,
    DEFAULT_MODEL_ID,
)
from src.core.exceptions import ModelProviderError


# Helper: create a patched ModelProvider that avoids real SDK calls
def _make_provider(
    api_key: str = "test-api-key-abcdef1234567890",
    config_overrides: dict[str, str] | None = None,
) -> "object":
    """Construct a ModelProvider with google.genai mocked out."""
    with patch("src.config.model_provider.genai") as mock_genai:
        mock_genai.Client = MagicMock(return_value=MagicMock())
        from src.config.model_provider import ModelProvider

        return ModelProvider(api_key=api_key, config_overrides=config_overrides)


class TestModelProviderConstruction:
    """Tests for ModelProvider.__init__()."""

    def test_raises_on_empty_api_key(self) -> None:
        """ModelProvider raises ModelProviderError on empty API key."""
        with patch("src.config.model_provider.genai"):
            from src.config.model_provider import ModelProvider

            with pytest.raises(ModelProviderError, match="must not be empty"):
                ModelProvider(api_key="")

    def test_raises_on_whitespace_api_key(self) -> None:
        """ModelProvider raises ModelProviderError on whitespace-only API key."""
        with patch("src.config.model_provider.genai"):
            from src.config.model_provider import ModelProvider

            with pytest.raises(ModelProviderError, match="must not be empty"):
                ModelProvider(api_key="   ")

    def test_constructs_with_valid_api_key(self) -> None:
        """ModelProvider constructs successfully with a valid API key."""
        with patch("src.config.model_provider.genai"):
            from src.config.model_provider import ModelProvider

            provider = ModelProvider(api_key="test-api-key-abcdef1234567890")
            assert provider is not None


class TestModelProviderGetConfig:
    """Tests for ModelProvider.get_config()."""

    @pytest.fixture
    def provider(self) -> "object":
        return _make_provider()

    def test_returns_config_for_known_agent(self, provider: object) -> None:
        """get_config returns the correct AgentModelConfig for a known agent."""
        from src.config.model_provider import ModelProvider

        assert isinstance(provider, ModelProvider)
        config = provider.get_config(AGENT_SEARCH_INSIGHTS)
        assert config.agent_id == AGENT_SEARCH_INSIGHTS
        assert config.model_id == DEFAULT_MODEL_ID

    def test_returns_default_config_for_unknown_agent(self, provider: object) -> None:
        """get_config returns a default config for an unknown agent_id."""
        from src.config.model_provider import ModelProvider

        assert isinstance(provider, ModelProvider)
        config = provider.get_config("unknown_agent_xyz")
        assert config.model_id == DEFAULT_MODEL_ID

    def test_security_agent_has_low_temperature(self, provider: object) -> None:
        """Trust & Security agent has low temperature for deterministic outputs."""
        from src.config.model_provider import ModelProvider

        assert isinstance(provider, ModelProvider)
        config = provider.get_config(AGENT_TRUST_SECURITY)
        assert config.temperature <= 0.2

    def test_strategist_has_higher_temperature(self, provider: object) -> None:
        """Growth Strategist has higher temperature for creative synthesis."""
        from src.config.model_provider import ModelProvider

        assert isinstance(provider, ModelProvider)
        config = provider.get_config(AGENT_GROWTH_STRATEGIST)
        assert config.temperature > 0.2


class TestModelProviderOverrides:
    """Tests for config_overrides application."""

    def test_override_changes_model_id(self) -> None:
        """A config_override correctly changes the model_id for the target agent."""
        provider = _make_provider(
            config_overrides={AGENT_GROWTH_STRATEGIST: "gemini-2.5-pro"}
        )
        from src.config.model_provider import ModelProvider

        assert isinstance(provider, ModelProvider)
        config = provider.get_config(AGENT_GROWTH_STRATEGIST)
        assert config.model_id == "gemini-2.5-pro"

    def test_override_only_affects_target_agent(self) -> None:
        """Overriding one agent does not affect other agents."""
        provider = _make_provider(
            config_overrides={AGENT_GROWTH_STRATEGIST: "gemini-2.5-pro"}
        )
        from src.config.model_provider import ModelProvider

        assert isinstance(provider, ModelProvider)
        search_config = provider.get_config(AGENT_SEARCH_INSIGHTS)
        assert search_config.model_id == DEFAULT_MODEL_ID

    def test_unknown_override_agent_is_ignored(self) -> None:
        """Overriding an unknown agent_id is silently ignored."""
        provider = _make_provider(
            config_overrides={"nonexistent_agent": "gemini-2.5-pro"}
        )
        assert provider is not None


class TestModelProviderGetModel:
    """Tests for ModelProvider.get_model()."""

    def test_get_model_returns_client_instance(self) -> None:
        """get_model returns a genai.Client instance."""
        mock_client = MagicMock()

        with patch("src.config.model_provider.genai") as mock_genai:
            mock_genai.Client.return_value = mock_client

            from src.config.model_provider import ModelProvider

            provider = ModelProvider(api_key="test-api-key-abcdef1234567890")
            model = provider.get_model(AGENT_SEARCH_INSIGHTS)
            assert model is mock_client

    def test_get_model_uses_caching(self) -> None:
        """Repeated get_model() calls for same agent return cached instance."""
        mock_client = MagicMock()

        with patch("src.config.model_provider.genai") as mock_genai:
            mock_genai.Client.return_value = mock_client

            from src.config.model_provider import ModelProvider

            provider = ModelProvider(api_key="test-api-key-abcdef1234567890")
            m1 = provider.get_model(AGENT_SEARCH_INSIGHTS)
            m2 = provider.get_model(AGENT_SEARCH_INSIGHTS)
            # Second call should NOT call genai.Client() again (cached)
            assert mock_genai.Client.call_count == 1
            assert m1 is m2

    def test_clear_cache_forces_reconstruction(self) -> None:
        """clear_model_cache() forces re-construction on next get_model()."""
        call_count = 0
        clients = [MagicMock(), MagicMock()]

        def client_factory(**kwargs: object) -> MagicMock:
            nonlocal call_count
            result = clients[call_count]
            call_count += 1
            return result

        with patch("src.config.model_provider.genai") as mock_genai:
            mock_genai.Client.side_effect = client_factory

            from src.config.model_provider import ModelProvider

            provider = ModelProvider(api_key="test-api-key-abcdef1234567890")
            m1 = provider.get_model(AGENT_SEARCH_INSIGHTS)
            provider.clear_model_cache()
            m2 = provider.get_model(AGENT_SEARCH_INSIGHTS)
            assert m1 is not m2
            assert mock_genai.Client.call_count == 2


class TestModelProviderGetAllConfigs:
    """Tests for ModelProvider.get_all_configs()."""

    def test_returns_all_five_agents(self) -> None:
        """get_all_configs() returns configs for all five agents."""
        provider = _make_provider()
        from src.config.model_provider import ModelProvider

        assert isinstance(provider, ModelProvider)
        configs = provider.get_all_configs()
        assert len(configs) == 5

    def test_returns_copy_not_reference(self) -> None:
        """get_all_configs() returns a copy — mutating it doesn't affect provider."""
        provider = _make_provider()
        from src.config.model_provider import ModelProvider

        assert isinstance(provider, ModelProvider)
        configs = provider.get_all_configs()
        del configs[AGENT_SEARCH_INSIGHTS]
        assert AGENT_SEARCH_INSIGHTS in provider.get_all_configs()


class TestModelProviderRepr:
    """Tests for ModelProvider.__repr__()."""

    def test_repr_includes_configs(self) -> None:
        """__repr__ includes agent model configuration summary."""
        provider = _make_provider()
        r = repr(provider)
        assert "ModelProvider" in r
        assert "gemini-2.5-flash" in r


class TestModelProviderFallback:
    """Tests for automatic fallback behavior of ModelProvider.generate_with_retry."""

    class MockResponse:
        def __init__(self, text: str):
            self.text = text
            self.candidates = [MagicMock()]

    def test_first_model_succeeds(self) -> None:
        """Fallback is not triggered if the first model (gemini-3.5-flash) succeeds."""
        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = self.MockResponse("First Success")

        with patch("src.config.model_provider.genai") as mock_genai:
            mock_genai.Client.return_value = mock_client
            from src.config.model_provider import ModelProvider

            provider = ModelProvider(api_key="test-key")
            response = provider.generate_with_retry(
                agent_id="search_insights",
                prompt="test prompt"
            )

            assert response == "First Success"
            mock_client.models.generate_content.assert_called_once()
            _, kwargs = mock_client.models.generate_content.call_args
            assert kwargs["model"] == "gemini-3.5-flash"

    def test_first_model_quota_exceeded_second_succeeds(self) -> None:
        """Fallback is triggered when the first model fails with quota error, succeeding on the second."""
        mock_client = MagicMock()
        from google.genai.errors import APIError

        def generate_side_effect(*args, **kwargs):
            model = kwargs.get("model")
            if model == "gemini-3.5-flash":
                raise APIError(code=429, response_json={"error": {"message": "Quota exceeded", "status": "RESOURCE_EXHAUSTED"}}, response=None)
            elif model == "gemini-3.1-flash-lite":
                return self.MockResponse("Second Success")
            raise Exception("Should not reach here")

        mock_client.models.generate_content.side_effect = generate_side_effect

        with patch("src.config.model_provider.genai") as mock_genai:
            mock_genai.Client.return_value = mock_client
            from src.config.model_provider import ModelProvider

            provider = ModelProvider(api_key="test-key")
            response = provider.generate_with_retry(
                agent_id="search_insights",
                prompt="test prompt"
            )

            assert response == "Second Success"
            assert mock_client.models.generate_content.call_count == 2

    def test_first_three_exhausted_fourth_succeeds(self) -> None:
        """Fallback handles consecutive quota errors and succeeds on the fourth model."""
        mock_client = MagicMock()
        from google.genai.errors import APIError

        exhausted_models = ["gemini-3.5-flash", "gemini-3.1-flash-lite", "gemini-2.5-flash-lite"]

        def generate_side_effect(*args, **kwargs):
            model = kwargs.get("model")
            if model in exhausted_models:
                raise APIError(code=429, response_json={"error": {"message": "ResourceExhausted", "status": "RESOURCE_EXHAUSTED"}}, response=None)
            elif model == "gemini-3-flash-preview":
                return self.MockResponse("Fourth Success")
            raise Exception("Should not reach here")

        mock_client.models.generate_content.side_effect = generate_side_effect

        with patch("src.config.model_provider.genai") as mock_genai:
            mock_genai.Client.return_value = mock_client
            from src.config.model_provider import ModelProvider

            provider = ModelProvider(api_key="test-key")
            response = provider.generate_with_retry(
                agent_id="search_insights",
                prompt="test prompt"
            )

            assert response == "Fourth Success"
            assert mock_client.models.generate_content.call_count == 4

    def test_authentication_failure_does_not_fallback(self) -> None:
        """Authentication errors do not trigger fallback; they raise ModelProviderError immediately."""
        mock_client = MagicMock()
        from google.genai.errors import APIError

        mock_client.models.generate_content.side_effect = APIError(
            code=403, response_json={"error": {"message": "The request is missing a valid API key.", "status": "PERMISSION_DENIED"}}, response=None
        )

        with patch("src.config.model_provider.genai") as mock_genai:
            mock_genai.Client.return_value = mock_client
            from src.config.model_provider import ModelProvider

            provider = ModelProvider(api_key="test-key")
            with pytest.raises(ModelProviderError) as exc_info:
                provider.generate_with_retry(
                    agent_id="search_insights",
                    prompt="test prompt"
                )

            assert "non-retryable error" in str(exc_info.value).lower()
            mock_client.models.generate_content.assert_called_once()

    def test_validation_error_does_not_fallback(self) -> None:
        """Validation or bad request errors do not trigger fallback."""
        mock_client = MagicMock()
        from google.genai.errors import APIError

        mock_client.models.generate_content.side_effect = APIError(
            code=400, response_json={"error": {"message": "Invalid argument: max_output_tokens", "status": "INVALID_ARGUMENT"}}, response=None
        )

        with patch("src.config.model_provider.genai") as mock_genai:
            mock_genai.Client.return_value = mock_client
            from src.config.model_provider import ModelProvider

            provider = ModelProvider(api_key="test-key")
            with pytest.raises(ModelProviderError) as exc_info:
                provider.generate_with_retry(
                    agent_id="search_insights",
                    prompt="test prompt"
                )

            assert "non-retryable error" in str(exc_info.value).lower()
            mock_client.models.generate_content.assert_called_once()

    def test_all_models_exhausted(self) -> None:
        """ModelProviderError is raised with clean message if all models are exhausted."""
        mock_client = MagicMock()
        from google.genai.errors import APIError

        mock_client.models.generate_content.side_effect = APIError(
            code=429, response_json={"error": {"message": "Quota exhausted", "status": "RESOURCE_EXHAUSTED"}}, response=None
        )

        with patch("src.config.model_provider.genai") as mock_genai:
            mock_genai.Client.return_value = mock_client
            from src.config.model_provider import ModelProvider

            provider = ModelProvider(api_key="test-key")
            with pytest.raises(ModelProviderError) as exc_info:
                provider.generate_with_retry(
                    agent_id="search_insights",
                    prompt="test prompt"
                )

            assert "all gemini models exhausted" in str(exc_info.value).lower()

