"""
src.skills.csv_parsing — CSV Parsing & Validation Skill
=========================================================
Loads, validates, and sanitises CSV files. Supports two access modes:

  Mode A (via FilesystemMCPSkill, default): Reads files through the MCP daemon.
           This is MANDATORY for agents running inside the workflow.
  Mode B (raw string, for testing): Accepts pre-loaded content via load_from_string().
           Only used by unit tests — never by workflow agents.

CONSTRAINT: load_and_validate() MUST NOT call open() directly.
            All file content must arrive through self._filesystem_mcp.read_file().

Responsibilities:
  - Validate that all required column headers are present
  - Enforce the 5 MB file size limit
  - Strip arithmetic formula prefixes (=, @, +, -) to prevent CSV injection
  - Return a clean, fully-typed pandas DataFrame

Owner: Trust & Security Advisor
Consumers: TrustSecurityAdvisor (Node 1 schema validation)

Ref: Engineering Plan S3.1
     PROJECT_CONTEXT.md §4 Skill Matrix (CSV Parsing)
     PROJECT_CONTEXT.md §7 Security Principles (Input Validation)
     ADR-002 Skill 1 | ADR-005 Core Security Checks §1
     IMPLEMENTATION_PLAN.md TSK-2.1, §5.1
"""

from __future__ import annotations

import io
import logging
from typing import TYPE_CHECKING

import pandas as pd

from src.core.constants import CSV_FORMULA_PREFIX_CHARS, CSV_MAX_FILE_SIZE_BYTES
from src.core.exceptions import CSVSchemaError

if TYPE_CHECKING:
    from src.skills.filesystem_mcp import FilesystemMCPSkill

logger = logging.getLogger(__name__)


# Column alias mapping for canonical schema validation
# Ref: OBJECTIVE - Column alias support
COLUMN_ALIASES: dict[str, str] = {
    "search_term": "query",
    "searches": "results_count",
}


class CSVParsingSkill:
    """
    Loads, validates, and sanitises CSV files via the Filesystem MCP skill.

    CONSTRAINT: This class MUST NOT call open() directly.
    All file access routes through self._filesystem_mcp.

    Usage (agents):
        skill = CSVParsingSkill(filesystem_mcp=mcp_skill)
        df = skill.load_and_validate("/workspace/session/products.csv", ["product_id", "name"])

    Usage (tests only — bypasses MCP):
        df = CSVParsingSkill.load_from_string(csv_content, ["product_id", "name"])

    Ref: Engineering Plan S3.1 | PROJECT_CONTEXT.md §6 MCP Usage
    """

    def __init__(self, filesystem_mcp: "FilesystemMCPSkill") -> None:
        """
        Args:
            filesystem_mcp: Client-side Filesystem MCP skill wrapper.
                            Provides sandboxed file read access.
        """
        self._filesystem_mcp = filesystem_mcp

    # -------------------------------------------------------------------------
    # Public API — MCP-backed (for workflow agents)
    # -------------------------------------------------------------------------

    def load_and_validate(
        self,
        file_path: str,
        expected_headers: list[str],
        max_bytes: int = CSV_MAX_FILE_SIZE_BYTES,
    ) -> pd.DataFrame:
        """
        Load a CSV from the Filesystem MCP, validate headers, and strip formulas.

        Steps:
          1. Read raw content via self._filesystem_mcp.read_file(file_path)
          2. Enforce file-size limit on encoded byte length
          3. Parse content with pd.read_csv(io.StringIO(raw_content))
          4. Validate all expected_headers are present
          5. Strip formula-injection prefixes from string columns
          6. Return clean DataFrame

        Args:
            file_path:        Sandboxed absolute path to the CSV file.
            expected_headers: Column names that must be present in the CSV.
            max_bytes:        Maximum allowed file size in bytes (default 5 MB).

        Returns:
            Validated, sanitised pandas DataFrame.

        Raises:
            CSVSchemaError: If size limit exceeded, columns missing, or parse failure.

        Ref: Engineering Plan S3.1 | ADR-005 Core Security Checks §1
        """
        logger.debug("Loading CSV via MCP. path=%s", file_path)

        # Step 1: Read raw content through MCP (no open() call here)
        raw_content: str = self._filesystem_mcp.read_file(file_path)

        # Step 2: Enforce size limit before parsing
        byte_size = len(raw_content.encode("utf-8"))
        if byte_size > max_bytes:
            raise CSVSchemaError(
                f"CSV file exceeds maximum allowed size. "
                f"File: {byte_size:,} bytes, limit: {max_bytes:,} bytes.",
                context={"file_path": file_path, "size_bytes": byte_size, "max_bytes": max_bytes},
            )

        return self._parse_and_clean(raw_content, expected_headers, source=file_path)

    # -------------------------------------------------------------------------
    # Public API — string-backed (for unit tests only)
    # -------------------------------------------------------------------------

    @staticmethod
    def load_from_string(
        content: str,
        expected_headers: list[str],
        max_bytes: int = CSV_MAX_FILE_SIZE_BYTES,
    ) -> pd.DataFrame:
        """
        Parse and validate CSV content from a raw string.

        This method bypasses the Filesystem MCP and must ONLY be used in unit
        tests. Workflow agents must use load_and_validate() instead.

        Args:
            content:          Raw CSV string content.
            expected_headers: Column names that must be present.
            max_bytes:        Size limit applied to encoded bytes.

        Returns:
            Validated, sanitised pandas DataFrame.

        Raises:
            CSVSchemaError: If validation fails.
        """
        byte_size = len(content.encode("utf-8"))
        if byte_size > max_bytes:
            raise CSVSchemaError(
                f"CSV content exceeds maximum allowed size. "
                f"Content: {byte_size:,} bytes, limit: {max_bytes:,} bytes.",
                context={"size_bytes": byte_size, "max_bytes": max_bytes},
            )
        return CSVParsingSkill._parse_and_clean(content, expected_headers, source="<string>")

    # -------------------------------------------------------------------------
    # Internal helpers
    # -------------------------------------------------------------------------

    @staticmethod
    def _parse_and_clean(
        raw_content: str,
        expected_headers: list[str],
        source: str = "<unknown>",
    ) -> pd.DataFrame:
        """
        Parse raw CSV string, validate headers, strip formula prefixes.

        Args:
            raw_content:      Raw CSV text.
            expected_headers: Required column names.
            source:           File path or label for error messages.

        Returns:
            Clean DataFrame.

        Raises:
            CSVSchemaError: On parse failure or missing columns.
        """
        # Parse CSV
        try:
            df = pd.read_csv(io.StringIO(raw_content))
        except Exception as exc:
            raise CSVSchemaError(
                f"Failed to parse CSV content from '{source}': {exc}",
                context={"source": source, "error": str(exc)},
            ) from exc

        # Apply column aliases
        rename_map = {}
        for col in df.columns:
            if col in COLUMN_ALIASES:
                canonical = COLUMN_ALIASES[col]
                if canonical in df.columns:
                    raise CSVSchemaError(
                        f"CSV contains both canonical column '{canonical}' and its alias '{col}'.",
                        context={"alias": col, "canonical": canonical, "columns": list(df.columns)}
                    )
                rename_map[col] = canonical
                logger.info("Applying column alias: %s -> %s", col, canonical)

        if rename_map:
            df = df.rename(columns=rename_map)

        # Validate headers
        CSVParsingSkill._validate_headers(df, expected_headers)

        # Strip formula-injection prefixes
        df = CSVParsingSkill._strip_formula_prefixes(df)

        logger.debug(
            "CSV loaded and validated. source=%s rows=%d cols=%d",
            source,
            len(df),
            len(df.columns),
        )
        return df

    @staticmethod
    def _strip_formula_prefixes(df: pd.DataFrame) -> pd.DataFrame:
        """
        Strip formula-injection characters from the start of string cell values.

        Removes =, @, +, - prefixes from all object-typed (string) columns to
        prevent spreadsheet formula injection attacks. Non-string columns are
        left unchanged.

        Args:
            df: Input DataFrame.

        Returns:
            DataFrame with formula prefixes stripped from string columns.

        Ref: PROJECT_CONTEXT.md §7 Security Principles (Input Validation)
             src.core.constants.CSV_FORMULA_PREFIX_CHARS
        """
        prefix_chars = "".join(CSV_FORMULA_PREFIX_CHARS)

        for col in df.select_dtypes(include=["str", "object"]).columns:
            df[col] = df[col].apply(
                lambda val: val.lstrip(prefix_chars)
                if isinstance(val, str)
                else val
            )

        return df

    @staticmethod
    def _validate_headers(df: pd.DataFrame, expected: list[str]) -> None:
        """
        Raise CSVSchemaError if any expected column is missing from the DataFrame.

        Comparison is case-sensitive (column names must match exactly as defined
        in src.core.constants.CSV_SCHEMAS).

        Args:
            df:       Loaded DataFrame.
            expected: List of required column names.

        Raises:
            CSVSchemaError: Listing all missing columns.

        Ref: src.core.constants.CSV_SCHEMAS | Engineering Plan S3.1
        """
        actual = set(df.columns.tolist())
        required = set(expected)
        missing = sorted(required - actual)

        if missing:
            raise CSVSchemaError(
                f"CSV is missing required columns: {missing}. "
                f"Present columns: {sorted(actual)}",
                missing_columns=missing,
                context={"missing": missing, "present": sorted(actual)},
            )
