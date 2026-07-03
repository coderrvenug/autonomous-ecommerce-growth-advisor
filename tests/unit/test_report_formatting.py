"""
tests.unit.test_report_formatting — Unit Tests for src.skills.report_formatting
================================================================================
Tests the deterministic Markdown report assembler. No mocking needed.

Coverage targets:
  - format_priority_matrix(): empty list placeholder, table header/row structure,
                              sorting, confidence emoji, long text truncation
  - format_executive_briefing_scaffold(): structure, session_id, timestamp, narrative
  - format_security_assessment(): PASS/FAIL status block, risk tier, checks
  - format_domain_section(): domain emoji, empty domain placeholder
  - _truncate(): length enforcement

Ref: Engineering Plan S3.8 | ADR-002 Skill 4
"""

from __future__ import annotations

from datetime import datetime

from src.models.recommendations import RecommendationCard
from src.models.security import SecurityAssessment
from src.skills.report_formatting import ReportFormattingSkill

# ===========================================================================
# Fixtures
# ===========================================================================


def make_card(
    priority: int = 1,
    domain: str = "search",
    title: str = "Fix zero-results queries",
    confidence: str = "high",
    business_impact: str = "$8,400/month",
) -> RecommendationCard:
    """Helper to create a RecommendationCard for testing."""
    return RecommendationCard(
        advisor=f"{domain}_insights",
        title=title,
        domain=domain,
        evidence="24 queries return zero results",
        business_impact=business_impact,
        action_plan="Step 1: Review queries\nStep 2: Add products",
        priority=priority,
        confidence=confidence,
    )


def make_assessment(
    status: str = "pass",
    risk_tier: str = "low",
    checks: list[str] | None = None,
    failed_checks: list[str] | None = None,
) -> SecurityAssessment:
    """Helper to create a SecurityAssessment for testing."""
    return SecurityAssessment(
        status=status,
        assessment="All security checks passed. Data is safe to process.",
        risk_tier=risk_tier,
        checks_performed=checks or ["injection_scan", "permission_check"],
        failed_checks=failed_checks or [],
        timestamp="2024-01-15T10:30:00+00:00",
    )


# ===========================================================================
# Test: format_priority_matrix
# ===========================================================================


class TestFormatPriorityMatrix:
    """Tests for ReportFormattingSkill.format_priority_matrix()."""

    def test_empty_list_returns_placeholder(self) -> None:
        """Empty recommendation list returns informational placeholder message."""
        result = ReportFormattingSkill.format_priority_matrix([])
        assert "No recommendations" in result or "no recommendations" in result.lower()

    def test_returns_markdown_string(self) -> None:
        """Result is a non-empty string."""
        cards = [make_card()]
        result = ReportFormattingSkill.format_priority_matrix(cards)
        assert isinstance(result, str)
        assert len(result) > 0

    def test_table_has_header_row(self) -> None:
        """Output contains a Markdown table header."""
        cards = [make_card()]
        result = ReportFormattingSkill.format_priority_matrix(cards)
        assert "|" in result  # Markdown table uses pipe separators

    def test_table_contains_domain(self) -> None:
        """Card domain appears in the table."""
        cards = [make_card(domain="inventory")]
        result = ReportFormattingSkill.format_priority_matrix(cards)
        assert "Inventory" in result or "inventory" in result

    def test_table_sorted_by_priority(self) -> None:
        """Cards are sorted by priority ascending in the output."""
        cards = [
            make_card(priority=3, title="Third"),
            make_card(priority=1, title="First"),
            make_card(priority=2, title="Second"),
        ]
        result = ReportFormattingSkill.format_priority_matrix(cards)
        pos_first = result.find("First")
        pos_second = result.find("Second")
        pos_third = result.find("Third")
        assert pos_first < pos_second < pos_third

    def test_high_confidence_uses_green_emoji(self) -> None:
        """High confidence cards show 🟢 emoji."""
        cards = [make_card(confidence="high")]
        result = ReportFormattingSkill.format_priority_matrix(cards)
        assert "🟢" in result

    def test_medium_confidence_uses_yellow_emoji(self) -> None:
        """Medium confidence cards show 🟡 emoji."""
        cards = [make_card(confidence="medium")]
        result = ReportFormattingSkill.format_priority_matrix(cards)
        assert "🟡" in result

    def test_low_confidence_uses_red_emoji(self) -> None:
        """Low confidence cards show 🔴 emoji."""
        cards = [make_card(confidence="low")]
        result = ReportFormattingSkill.format_priority_matrix(cards)
        assert "🔴" in result

    def test_multiple_cards_all_appear(self) -> None:
        """All cards appear in the matrix."""
        cards = [
            make_card(priority=1, domain="search", title="Search Fix"),
            make_card(priority=2, domain="inventory", title="Stock Fix"),
            make_card(priority=3, domain="promotion", title="Promo Fix"),
        ]
        result = ReportFormattingSkill.format_priority_matrix(cards)
        assert "Search Fix" in result
        assert "Stock Fix" in result
        assert "Promo Fix" in result


# ===========================================================================
# Test: format_executive_briefing_scaffold
# ===========================================================================


class TestFormatExecutiveBriefingScaffold:
    """Tests for ReportFormattingSkill.format_executive_briefing_scaffold()."""

    def test_returns_markdown_string(self) -> None:
        """Output is a non-empty Markdown string."""
        result = ReportFormattingSkill.format_executive_briefing_scaffold(
            session_id="sess-abc123",
            timestamp="2024-01-15T10:30:00Z",
            priority_table="| # | Domain |\n|---|---|\n| 1 | Search |",
            narrative="Strong growth opportunities identified.",
        )
        assert isinstance(result, str)
        assert len(result) > 100

    def test_contains_session_id(self) -> None:
        """Session ID appears in the briefing."""
        result = ReportFormattingSkill.format_executive_briefing_scaffold(
            session_id="sess-abc123",
            timestamp="2024-01-15T10:30:00Z",
            priority_table="table",
            narrative="narrative",
        )
        assert "sess-abc123" in result

    def test_contains_timestamp(self) -> None:
        """Timestamp appears in the briefing."""
        result = ReportFormattingSkill.format_executive_briefing_scaffold(
            session_id="sess-001",
            timestamp="2024-01-15T10:30:00Z",
            priority_table="table",
            narrative="narrative",
        )
        assert "2024-01-15" in result

    def test_contains_priority_table(self) -> None:
        """Priority table content appears in the briefing."""
        table = "| # | Domain | Title |\n|---|---|---|\n| 1 | Search | Fix |\n"
        result = ReportFormattingSkill.format_executive_briefing_scaffold(
            session_id="sess-001",
            timestamp="2024-01-15",
            priority_table=table,
            narrative="narrative",
        )
        assert "Search" in result

    def test_contains_narrative(self) -> None:
        """LLM narrative appears in the briefing."""
        narrative = "Three strategic opportunities were identified this quarter."
        result = ReportFormattingSkill.format_executive_briefing_scaffold(
            session_id="sess-001",
            timestamp="2024-01-15",
            priority_table="table",
            narrative=narrative,
        )
        assert narrative in result

    def test_contains_heading(self) -> None:
        """Output starts with or contains the executive briefing heading."""
        result = ReportFormattingSkill.format_executive_briefing_scaffold(
            session_id="sess-001",
            timestamp="2024-01-15",
            priority_table="table",
            narrative="narrative",
        )
        assert "Executive Growth Briefing" in result or "Executive" in result


# ===========================================================================
# Test: format_security_assessment
# ===========================================================================


class TestFormatSecurityAssessment:
    """Tests for ReportFormattingSkill.format_security_assessment()."""

    def test_pass_status_contains_pass_label(self) -> None:
        """PASS assessment contains 'PASS' label."""
        assessment = make_assessment(status="pass")
        result = ReportFormattingSkill.format_security_assessment(assessment)
        assert "PASS" in result

    def test_fail_status_contains_fail_label(self) -> None:
        """FAIL assessment contains 'FAIL' label."""
        assessment = make_assessment(status="fail", risk_tier="high")
        result = ReportFormattingSkill.format_security_assessment(assessment)
        assert "FAIL" in result

    def test_pass_contains_lock_emoji(self) -> None:
        """PASS result contains lock emoji 🔒."""
        assessment = make_assessment(status="pass")
        result = ReportFormattingSkill.format_security_assessment(assessment)
        assert "🔒" in result

    def test_fail_contains_alert_emoji(self) -> None:
        """FAIL result contains alert emoji 🚨."""
        assessment = make_assessment(status="fail", risk_tier="critical")
        result = ReportFormattingSkill.format_security_assessment(assessment)
        assert "🚨" in result

    def test_risk_tier_appears_in_output(self) -> None:
        """Risk tier label appears in the formatted output."""
        assessment = make_assessment(risk_tier="medium")
        result = ReportFormattingSkill.format_security_assessment(assessment)
        assert "medium" in result.lower() or "Medium" in result

    def test_checks_performed_listed(self) -> None:
        """All checks_performed are listed in the output."""
        assessment = make_assessment(checks=["injection_scan", "permission_check"])
        result = ReportFormattingSkill.format_security_assessment(assessment)
        assert "injection_scan" in result
        assert "permission_check" in result

    def test_failed_checks_listed_for_fail_status(self) -> None:
        """Failed checks appear in FAIL assessment output."""
        assessment = make_assessment(
            status="fail",
            risk_tier="high",
            failed_checks=["injection_scan"],
        )
        result = ReportFormattingSkill.format_security_assessment(assessment)
        assert "injection_scan" in result

    def test_timestamp_appears_in_output(self) -> None:
        """Timestamp appears in the assessment block."""
        assessment = make_assessment()
        result = ReportFormattingSkill.format_security_assessment(assessment)
        assert "2024-01-15" in result


# ===========================================================================
# Test: format_domain_section
# ===========================================================================


class TestFormatDomainSection:
    """Tests for ReportFormattingSkill.format_domain_section()."""

    def test_search_emoji_in_search_section(self) -> None:
        """Search domain section contains 🔍 emoji."""
        cards = [make_card(domain="search")]
        result = ReportFormattingSkill.format_domain_section("search", cards)
        assert "🔍" in result

    def test_inventory_emoji_in_inventory_section(self) -> None:
        """Inventory domain section contains 📦 emoji."""
        cards = [make_card(domain="inventory")]
        result = ReportFormattingSkill.format_domain_section("inventory", cards)
        assert "📦" in result

    def test_empty_recommendations_returns_no_anomalies(self) -> None:
        """Empty recommendation list produces placeholder text."""
        result = ReportFormattingSkill.format_domain_section("search", [])
        assert "No significant" in result or "no significant" in result.lower()

    def test_card_title_appears_in_section(self) -> None:
        """Card title appears in the domain section."""
        cards = [make_card(title="Fix zero-results search", domain="search")]
        result = ReportFormattingSkill.format_domain_section("search", cards)
        assert "Fix zero-results search" in result


# ===========================================================================
# Test: _truncate
# ===========================================================================


class TestTruncate:
    """Tests for ReportFormattingSkill._truncate()."""

    def test_short_text_unchanged(self) -> None:
        """Text shorter than max_length is returned unchanged."""
        assert ReportFormattingSkill._truncate("short", 20) == "short"

    def test_exact_length_unchanged(self) -> None:
        """Text exactly at max_length is returned unchanged."""
        text = "a" * 20
        assert ReportFormattingSkill._truncate(text, 20) == text

    def test_long_text_is_truncated(self) -> None:
        """Text longer than max_length is truncated with ellipsis."""
        long_text = "a" * 50
        result = ReportFormattingSkill._truncate(long_text, 20)
        assert len(result) == 20
        assert result.endswith("…")

    def test_empty_string_unchanged(self) -> None:
        """Empty string is returned unchanged."""
        assert ReportFormattingSkill._truncate("", 10) == ""


# ===========================================================================
# Test: current_iso_timestamp
# ===========================================================================


class TestCurrentIsoTimestamp:
    """Tests for ReportFormattingSkill.current_iso_timestamp()."""

    def test_returns_valid_iso_string(self) -> None:
        """Returns a parseable ISO 8601 timestamp string."""
        ts = ReportFormattingSkill.current_iso_timestamp()
        # Should not raise
        parsed = datetime.fromisoformat(ts)
        assert parsed.tzinfo is not None  # UTC timezone set
