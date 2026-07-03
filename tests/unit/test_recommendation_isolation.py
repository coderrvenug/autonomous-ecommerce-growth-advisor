"""
tests.unit.test_recommendation_isolation — Isolation & State Ownership Tests
=============================================================================
Proves that each specialist agent owns its own output in the shared workflow state
and that RecommendationCard instances preserve all required fields without contamination.
"""

from __future__ import annotations

import uuid

from src.models.recommendations import RecommendationCard
from src.models.state import GrowthAdvisorState


def test_recommendation_card_field_preservation() -> None:
    """Proves that a RecommendationCard preserves all mandatory fields."""
    rec_id = str(uuid.uuid4())
    card = RecommendationCard(
        recommendation_id=rec_id,
        advisor="search_insights",
        title="Increase CTR for running shoes",
        domain="search",
        evidence="CTR is 0.8% which is below the 1.5% threshold",
        business_impact="Estimated $12,400 monthly revenue recovery",
        action_plan="1. Update meta title\n2. Optimise image tags",
        priority=1,
        confidence="high",
    )

    assert card.recommendation_id == rec_id
    assert card.advisor == "search_insights"
    assert card.title == "Increase CTR for running shoes"
    assert card.domain == "search"
    assert card.evidence == "CTR is 0.8% which is below the 1.5% threshold"
    assert card.business_impact == "Estimated $12,400 monthly revenue recovery"
    assert card.action_plan == "1. Update meta title\n2. Optimise image tags"
    assert card.priority == 1
    assert card.confidence == "high"


def test_recommendation_id_auto_generation() -> None:
    """Proves that recommendation_id generates dynamically if not provided."""
    card = RecommendationCard(
        advisor="inventory_health",
        title="Reorder item x",
        domain="inventory",
        evidence="Stock level is below reorder point",
        business_impact="Avoid $5,000 in lost sales",
        action_plan="1. Call supplier",
        priority=2,
        confidence="medium",
    )
    assert card.recommendation_id is not None
    assert isinstance(card.recommendation_id, str)
    assert len(card.recommendation_id) > 10


def test_state_ownership_isolation() -> None:
    """Proves that findings are isolated inside GrowthAdvisorState without a shared list."""
    state = GrowthAdvisorState(session_id="sess-test-999")

    # Initially empty
    assert len(state.search_findings) == 0
    assert len(state.inventory_findings) == 0
    assert len(state.promotion_findings) == 0

    # Create distinct cards
    search_card = RecommendationCard(
        advisor="search_insights",
        title="Search Rec",
        domain="search",
        evidence="Search evidence",
        business_impact="Search impact",
        action_plan="Plan search",
        priority=1,
        confidence="low",
    )
    inventory_card = RecommendationCard(
        advisor="inventory_health",
        title="Inventory Rec",
        domain="inventory",
        evidence="Inventory evidence",
        business_impact="Inventory impact",
        action_plan="Plan inventory",
        priority=2,
        confidence="medium",
    )

    # Write to search_findings only
    state.search_findings.append(search_card)

    # Proves search_findings holds the card and does not leak or duplicate to other fields
    assert len(state.search_findings) == 1
    assert state.search_findings[0].title == "Search Rec"
    assert len(state.inventory_findings) == 0
    assert len(state.promotion_findings) == 0

    # Write to inventory_findings only
    state.inventory_findings.append(inventory_card)

    # Proves isolation remains intact
    assert len(state.search_findings) == 1
    assert len(state.inventory_findings) == 1
    assert state.inventory_findings[0].title == "Inventory Rec"
    assert len(state.promotion_findings) == 0


def test_recommendation_generation_forces_originating_domain() -> None:
    """Proves that RecommendationGenerationSkill._parse_response force-overrides the domain and advisor fields."""
    from unittest.mock import MagicMock

    from src.skills.recommendation_generation import RecommendationGenerationSkill

    # Setup skill with a mock provider
    mock_provider = MagicMock()
    skill = RecommendationGenerationSkill(model_provider=mock_provider)

    # LLM response containing mismatched domain (e.g., outputs "promotion" inside a "inventory" run)
    raw_response = """
    [
      {
        "recommendation_id": "test-uuid-123",
        "title": "Mismatched Domain Card",
        "domain": "promotion",
        "evidence": "Inventory level is low",
        "business_impact": "$5,000 lost sales",
        "action_plan": "1. Call supplier",
        "priority": 1,
        "confidence": "high"
      }
    ]
    """

    # Parse response expecting it to override the domain to "inventory"
    cards = skill._parse_response(raw_response, domain="inventory")

    assert len(cards) == 1
    assert cards[0].domain == "inventory"
    assert cards[0].advisor == "inventory_health"
    assert cards[0].title == "Mismatched Domain Card"


def test_get_findings_by_domain_isolation() -> None:
    """Proves that get_findings_by_domain isolates recommendations strictly by card domain field regardless of list placement."""
    from src.ui.components import get_findings_by_domain

    state = GrowthAdvisorState(session_id="sess-test-isolation")

    # Mismatched list placement (e.g. inventory card placed inside search_findings list)
    mismatched_card = RecommendationCard(
        advisor="inventory_health",
        title="Inventory Card in Search List",
        domain="inventory",
        evidence="Some evidence",
        business_impact="Some impact",
        action_plan="1. Do it",
        priority=1,
        confidence="high",
    )
    state.search_findings.append(mismatched_card)

    # Search card placed correctly inside search_findings
    correct_card = RecommendationCard(
        advisor="search_insights",
        title="Search Card in Search List",
        domain="search",
        evidence="Other evidence",
        business_impact="Other impact",
        action_plan="1. Do it",
        priority=1,
        confidence="high",
    )
    state.search_findings.append(correct_card)

    # Query findings using get_findings_by_domain
    inventory_findings = get_findings_by_domain(state, "inventory")
    search_findings = get_findings_by_domain(state, "search")
    promotion_findings = get_findings_by_domain(state, "promotion")

    # Inventory findings should contain the mismatched card (since it has domain='inventory')
    assert len(inventory_findings) == 1
    assert inventory_findings[0].title == "Inventory Card in Search List"

    # Search findings should contain only the correct card (since it has domain='search')
    assert len(search_findings) == 1
    assert search_findings[0].title == "Search Card in Search List"

    # Promotion findings should be empty
    assert len(promotion_findings) == 0

