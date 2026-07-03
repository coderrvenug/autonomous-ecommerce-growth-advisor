"""
tests.unit.test_csv_parsing — Unit Tests for src.skills.csv_parsing
====================================================================
Tests CSVParsingSkill using load_from_string() (bypasses MCP) and
mocked FilesystemMCPSkill for load_and_validate().

Coverage targets:
  - load_from_string(): happy path, size limit, missing columns, formula strip
  - load_and_validate(): size enforcement, MCP read delegation
  - _strip_formula_prefixes(): all four formula characters
  - _validate_headers(): missing column error messages
  - _parse_and_clean(): CSV parse failure handling

Ref: Engineering Plan S3.1 | ADR-002 Skill 1
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pandas as pd
import pytest

from src.core.exceptions import CSVSchemaError
from src.skills.csv_parsing import CSVParsingSkill

# ===========================================================================
# Fixtures
# ===========================================================================

PRODUCTS_HEADERS = ["product_id", "name", "category", "price", "cost"]

VALID_PRODUCTS_CSV = """\
product_id,name,category,price,cost
P001,Widget A,Electronics,29.99,12.50
P002,Widget B,Electronics,49.99,20.00
P003,Gadget C,Appliances,99.99,40.00
"""

CSV_WITH_FORMULAS = """\
product_id,name,category,price,cost
P001,=CMD("rm -rf"),Electronics,29.99,12.50
P002,@SUM(A1:A10),Electronics,49.99,20.00
P003,+HYPERLINK("evil"),Appliances,99.99,40.00
P004,-1 UNION SELECT,Appliances,9.99,4.00
"""


@pytest.fixture
def mock_filesystem_mcp() -> MagicMock:
    """Return a mock FilesystemMCPSkill."""
    return MagicMock()


@pytest.fixture
def skill(mock_filesystem_mcp: MagicMock) -> CSVParsingSkill:
    """Return a CSVParsingSkill with mocked MCP."""
    return CSVParsingSkill(filesystem_mcp=mock_filesystem_mcp)


# ===========================================================================
# Test: load_from_string — happy path
# ===========================================================================


class TestLoadFromString:
    """Tests for CSVParsingSkill.load_from_string() (MCP-bypass test mode)."""

    def test_returns_dataframe_with_correct_shape(self) -> None:
        """Valid CSV returns a DataFrame with expected rows and columns."""
        df = CSVParsingSkill.load_from_string(VALID_PRODUCTS_CSV, PRODUCTS_HEADERS)
        assert isinstance(df, pd.DataFrame)
        assert len(df) == 3
        assert set(PRODUCTS_HEADERS).issubset(set(df.columns))

    def test_accepts_extra_columns(self) -> None:
        """CSV with extra columns beyond expected_headers is accepted."""
        # This won't actually work well without fixing the CSV, so let's use a clean extra col

        csv_with_extra = """\
product_id,name,category,price,cost,warehouse_id
P001,Widget A,Electronics,29.99,12.50,W1
"""
        df = CSVParsingSkill.load_from_string(csv_with_extra, PRODUCTS_HEADERS)
        assert "warehouse_id" in df.columns

    def test_raises_on_missing_columns(self) -> None:
        """Missing required columns raise CSVSchemaError."""
        csv_no_cost = """\
product_id,name,category,price
P001,Widget A,Electronics,29.99
"""
        with pytest.raises(CSVSchemaError) as exc_info:
            CSVParsingSkill.load_from_string(csv_no_cost, PRODUCTS_HEADERS)
        assert "cost" in str(exc_info.value).lower() or "missing" in str(exc_info.value).lower()

    def test_raises_when_exceeds_size_limit(self) -> None:
        """Content exceeding max_bytes raises CSVSchemaError."""
        with pytest.raises(CSVSchemaError, match="exceeds maximum"):
            CSVParsingSkill.load_from_string(
                VALID_PRODUCTS_CSV,
                PRODUCTS_HEADERS,
                max_bytes=10,  # Artificially tiny limit
            )

    def test_raises_on_invalid_csv_content(self) -> None:
        """Non-parseable content raises CSVSchemaError."""
        with pytest.raises(CSVSchemaError):
            # Empty content will result in an empty DataFrame, failing header validation
            CSVParsingSkill.load_from_string("", PRODUCTS_HEADERS)

    def test_strips_formula_prefixes(self) -> None:
        """Formula-injection characters are stripped from string cell values."""
        df = CSVParsingSkill.load_from_string(CSV_WITH_FORMULAS, PRODUCTS_HEADERS)
        # Verify none of the formula prefix chars remain at the start of values
        for col in df.select_dtypes(include="object").columns:
            for val in df[col].dropna():
                assert not str(val).startswith(("=", "@", "+", "-")), (
                    f"Formula prefix not stripped from column '{col}': {val!r}"
                )

    def test_numeric_columns_are_not_modified(self) -> None:
        """Numeric columns (float/int) are not affected by formula stripping."""
        df = CSVParsingSkill.load_from_string(VALID_PRODUCTS_CSV, PRODUCTS_HEADERS)
        assert df["price"].dtype in [float, "float64"]
        assert df["cost"].dtype in [float, "float64"]
        assert pytest.approx(df["price"].iloc[0], abs=0.01) == 29.99


# ===========================================================================
# Test: load_and_validate — MCP delegation
# ===========================================================================


class TestLoadAndValidate:
    """Tests for CSVParsingSkill.load_and_validate() (MCP-backed)."""

    def test_calls_filesystem_mcp_read_file(
        self, skill: CSVParsingSkill, mock_filesystem_mcp: MagicMock
    ) -> None:
        """load_and_validate() delegates file reading to the MCP skill."""
        mock_filesystem_mcp.read_file.return_value = VALID_PRODUCTS_CSV
        skill.load_and_validate("/workspace/session/products.csv", PRODUCTS_HEADERS)
        mock_filesystem_mcp.read_file.assert_called_once_with(
            "/workspace/session/products.csv"
        )

    def test_returns_validated_dataframe(
        self, skill: CSVParsingSkill, mock_filesystem_mcp: MagicMock
    ) -> None:
        """Valid MCP content produces a correct DataFrame."""
        mock_filesystem_mcp.read_file.return_value = VALID_PRODUCTS_CSV
        df = skill.load_and_validate("/workspace/products.csv", PRODUCTS_HEADERS)
        assert len(df) == 3

    def test_raises_when_content_exceeds_size_limit(
        self, skill: CSVParsingSkill, mock_filesystem_mcp: MagicMock
    ) -> None:
        """Content from MCP exceeding max_bytes raises CSVSchemaError."""
        mock_filesystem_mcp.read_file.return_value = VALID_PRODUCTS_CSV
        with pytest.raises(CSVSchemaError, match="exceeds maximum"):
            skill.load_and_validate("/workspace/products.csv", PRODUCTS_HEADERS, max_bytes=5)

    def test_propagates_mcp_exceptions(
        self, skill: CSVParsingSkill, mock_filesystem_mcp: MagicMock
    ) -> None:
        """Exceptions from FilesystemMCPSkill propagate to the caller."""
        mock_filesystem_mcp.read_file.side_effect = FileNotFoundError("File not found")
        with pytest.raises(FileNotFoundError):
            skill.load_and_validate("/workspace/missing.csv", PRODUCTS_HEADERS)


# ===========================================================================
# Test: _strip_formula_prefixes
# ===========================================================================


class TestStripFormulaPrefixes:
    """Tests for CSVParsingSkill._strip_formula_prefixes()."""

    def test_strips_equals_sign(self) -> None:
        """Leading '=' is removed from string cells."""
        df = pd.DataFrame({"col": ["=SUM(A1:A10)", "normal"]})
        result = CSVParsingSkill._strip_formula_prefixes(df)
        assert result["col"].iloc[0] == "SUM(A1:A10)"

    def test_strips_at_sign(self) -> None:
        """Leading '@' is removed."""
        df = pd.DataFrame({"col": ["@MACRO()", "text"]})
        result = CSVParsingSkill._strip_formula_prefixes(df)
        assert result["col"].iloc[0] == "MACRO()"

    def test_strips_plus_sign(self) -> None:
        """Leading '+' is removed."""
        df = pd.DataFrame({"col": ["+evil", "good"]})
        result = CSVParsingSkill._strip_formula_prefixes(df)
        assert result["col"].iloc[0] == "evil"

    def test_strips_minus_sign(self) -> None:
        """Leading '-' is removed."""
        df = pd.DataFrame({"col": ["-1 UNION SELECT", "valid"]})
        result = CSVParsingSkill._strip_formula_prefixes(df)
        # Note: lstrip("-") removes all leading dashes
        assert not result["col"].iloc[0].startswith("-")

    def test_does_not_modify_numeric_columns(self) -> None:
        """Numeric dtype columns are not touched."""
        df = pd.DataFrame({"num": [1.0, 2.0], "text": ["=evil", "ok"]})
        result = CSVParsingSkill._strip_formula_prefixes(df)
        assert result["num"].dtype in [float, "float64"]
        assert result["text"].iloc[0] == "evil"

    def test_handles_none_values(self) -> None:
        """NaN/None values in string columns are left unchanged."""
        df = pd.DataFrame({"col": ["=evil", None, "good"]})
        result = CSVParsingSkill._strip_formula_prefixes(df)
        assert result["col"].iloc[0] == "evil"
        assert result["col"].iloc[1] is None or pd.isna(result["col"].iloc[1])

    def test_normal_strings_unchanged(self) -> None:
        """Strings not starting with formula chars are not modified."""
        df = pd.DataFrame({"col": ["Product A", "Widget B", "100 units"]})
        result = CSVParsingSkill._strip_formula_prefixes(df)
        pd.testing.assert_frame_equal(df, result)


# ===========================================================================
# Test: _validate_headers
# ===========================================================================


class TestValidateHeaders:
    """Tests for CSVParsingSkill._validate_headers()."""

    def test_passes_when_all_headers_present(self) -> None:
        """No exception when all required columns are present."""
        df = pd.DataFrame(columns=["a", "b", "c", "extra"])
        CSVParsingSkill._validate_headers(df, ["a", "b", "c"])  # Should not raise

    def test_raises_on_single_missing_column(self) -> None:
        """CSVSchemaError raised when one required column is absent."""
        df = pd.DataFrame(columns=["a", "b"])
        with pytest.raises(CSVSchemaError) as exc_info:
            CSVParsingSkill._validate_headers(df, ["a", "b", "c"])
        assert "c" in str(exc_info.value)

    def test_error_lists_all_missing_columns(self) -> None:
        """Error message includes all missing columns, not just the first."""
        df = pd.DataFrame(columns=["a"])
        with pytest.raises(CSVSchemaError) as exc_info:
            CSVParsingSkill._validate_headers(df, ["a", "b", "c", "d"])
        error_msg = str(exc_info.value)
        assert "b" in error_msg
        assert "c" in error_msg

    def test_raises_on_empty_dataframe(self) -> None:
        """CSVSchemaError raised for a DataFrame with no columns."""
        df = pd.DataFrame()
        with pytest.raises(CSVSchemaError):
            CSVParsingSkill._validate_headers(df, PRODUCTS_HEADERS)

    def test_no_exception_when_expected_is_empty(self) -> None:
        """No exception if expected headers list is empty."""
        df = pd.DataFrame(columns=["a", "b"])
        CSVParsingSkill._validate_headers(df, [])  # Should not raise


class TestCSVParsingColumnAliases:
    """Tests for column alias mapping in CSVParsingSkill."""

    SEARCH_LOGS_HEADERS = ["query", "results_count", "clicks", "conversions", "date"]

    def test_canonical_columns(self) -> None:
        """CSV containing only canonical columns succeeds and leaves them intact."""
        csv_data = "query,results_count,clicks,conversions,date\ncat toys,10,5,1,2024-01-01"
        df = CSVParsingSkill.load_from_string(csv_data, self.SEARCH_LOGS_HEADERS)
        assert list(df.columns) == self.SEARCH_LOGS_HEADERS
        assert df.loc[0, "query"] == "cat toys"
        assert df.loc[0, "results_count"] == 10

    def test_alias_columns(self) -> None:
        """CSV containing aliases successfully maps them to canonical names."""
        csv_data = "search_term,searches,clicks,conversions,date\ncat toys,10,5,1,2024-01-01"
        df = CSVParsingSkill.load_from_string(csv_data, self.SEARCH_LOGS_HEADERS)
        assert list(df.columns) == self.SEARCH_LOGS_HEADERS
        assert df.loc[0, "query"] == "cat toys"
        assert df.loc[0, "results_count"] == 10

    def test_mixed_aliases(self) -> None:
        """CSV with a mix of canonical columns and aliases maps the aliases successfully."""
        csv_data = "search_term,results_count,clicks,conversions,date\ncat toys,10,5,1,2024-01-01"
        df = CSVParsingSkill.load_from_string(csv_data, self.SEARCH_LOGS_HEADERS)
        assert list(df.columns) == self.SEARCH_LOGS_HEADERS
        assert df.loc[0, "query"] == "cat toys"

    def test_duplicate_alias_and_canonical(self) -> None:
        """CSV containing both the canonical and alias columns fails validation."""
        csv_data = "query,search_term,results_count,clicks,conversions,date\ncat toys,dog food,10,5,1,2024-01-01"
        with pytest.raises(CSVSchemaError, match="both canonical column 'query' and its alias 'search_term'"):
            CSVParsingSkill.load_from_string(csv_data, self.SEARCH_LOGS_HEADERS)

    def test_missing_columns(self) -> None:
        """CSV with missing required columns raises CSVSchemaError after mapping."""
        csv_data = "search_term,clicks,conversions,date\ncat toys,5,1,2024-01-01"
        with pytest.raises(CSVSchemaError) as exc_info:
            CSVParsingSkill.load_from_string(csv_data, self.SEARCH_LOGS_HEADERS)
        # Verify that it maps 'search_term' -> 'query', and then reports 'results_count' as missing
        assert "results_count" in str(exc_info.value)

