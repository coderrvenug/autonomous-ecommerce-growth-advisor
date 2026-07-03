"""
src.core.exceptions — Typed Exception Hierarchy
=================================================
All failure modes in the Growth Advisor system raise a typed exception from
this hierarchy. Catching the base class GrowthAdvisorError in top-level
handlers provides a safety net while still allowing callers to discriminate
between specific failure categories.

Hierarchy:
    GrowthAdvisorError                  (base — all system errors)
    ├── ConfigurationError              (bad settings / missing env vars)
    ├── SecurityViolationError          (base for all security failures)
    │   ├── PromptInjectionError        (injection detected in CSV or output)
    │   ├── CSVInjectionError           (formula characters in CSV cells)
    │   └── PermissionViolationError    (path outside sandbox boundary)
    ├── CSVSchemaError                  (missing/wrong CSV columns)
    ├── ModelProviderError              (LLM call failures)
    ├── MCPConnectionError              (MCP daemon unreachable)
    ├── PersistenceError                (SQLite write/read failures)
    └── WorkflowAbortError              (workflow halted by a gate failure)

Ref: PROJECT_CONTEXT.md §1.4 Success Criteria (Security Integrity)
     ADR-005 (First-Class Security Workflow)
     Engineering Plan S5.1 (security gate failure scenarios)
"""

from __future__ import annotations

# ===========================================================================
# Base
# ===========================================================================


class GrowthAdvisorError(Exception):
    """
    Base class for all Growth Advisor application errors.

    Catching this class in top-level exception handlers catches any
    application-domain error without masking unexpected Python errors.

    Attributes:
        message: Human-readable error description.
        context: Optional dict with additional debugging context.
    """

    def __init__(self, message: str, context: dict[str, object] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.context: dict[str, object] = context or {}

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(message={self.message!r}, context={self.context!r})"


# ===========================================================================
# Configuration Errors
# ===========================================================================


class ConfigurationError(GrowthAdvisorError):
    """
    Raised when required configuration is missing or invalid.

    Examples:
      - GEMINI_API_KEY not set
      - WORKSPACE_DIR is a relative path
      - AGENT_MODEL_OVERRIDES is not valid JSON

    Ref: src.core.settings (field validators)
    """


# ===========================================================================
# Security Errors
# Ref: ADR-005 | PROJECT_CONTEXT.md §7 Security Principles
# ===========================================================================


class SecurityViolationError(GrowthAdvisorError):
    """
    Base class for all security-related failures.

    Any subclass being raised causes the ADK workflow to immediately abort
    and return a SecurityAssessment with status='fail'.

    Ref: ADR-005 | PROJECT_CONTEXT.md §1.4 Success Criteria (Security Integrity)
    """

    def __init__(
        self,
        message: str,
        risk_tier: str = "high",
        context: dict[str, object] | None = None,
    ) -> None:
        super().__init__(message, context)
        self.risk_tier = risk_tier


class PromptInjectionError(SecurityViolationError):
    """
    Raised when a prompt injection attempt is detected.

    Trigger locations:
      - Inbound: CSV text columns scanned by InjectionDetectionSkill
      - Outbound: Executive briefing scanned before display/persistence

    Ref: ADR-005 Core Security Checks §1 & §2
         Engineering Plan S3.5 (InjectionDetectionSkill)
    """

    def __init__(
        self,
        message: str,
        scan_context: str = "unknown",
        detected_pattern: str = "",
        context: dict[str, object] | None = None,
    ) -> None:
        super().__init__(message, risk_tier="high", context=context)
        self.scan_context = scan_context        # 'inbound' or 'outbound'
        self.detected_pattern = detected_pattern


class CSVInjectionError(SecurityViolationError):
    """
    Raised when formula-injection characters are found in CSV cell values
    and cannot be safely stripped (e.g., the entire cell is a formula).

    Characters: =, @, +, -  (per PROJECT_CONTEXT.md §7 Input Validation)

    Ref: ADR-005 | Engineering Plan S3.1 (CSVParsingSkill._strip_formula_prefixes)
    """

    def __init__(
        self,
        message: str,
        column: str = "",
        row_index: int = -1,
        context: dict[str, object] | None = None,
    ) -> None:
        super().__init__(message, risk_tier="medium", context=context)
        self.column = column
        self.row_index = row_index


class PermissionViolationError(SecurityViolationError):
    """
    Raised when a file or database operation would breach the sandbox boundary.

    Examples:
      - Path resolves outside WORKSPACE_DIR
      - Directory traversal attempt (../)
      - Write operation attempted on a read-only path

    Ref: PROJECT_CONTEXT.md §7 Security Principles (Least Privilege)
         Engineering Plan S3.6 (PermissionValidationSkill)
    """

    def __init__(
        self,
        message: str,
        attempted_path: str = "",
        operation: str = "",
        context: dict[str, object] | None = None,
    ) -> None:
        super().__init__(message, risk_tier="critical", context=context)
        self.attempted_path = attempted_path
        self.operation = operation


# ===========================================================================
# Data Errors
# ===========================================================================


class CSVSchemaError(GrowthAdvisorError):
    """
    Raised when a user-uploaded CSV fails schema validation.

    Examples:
      - Missing required column
      - File exceeds MAX_CSV_SIZE_BYTES
      - File is not parseable as CSV

    Ref: Engineering Plan S3.1 (CSVParsingSkill.load_and_validate)
    """

    def __init__(
        self,
        message: str,
        dataset_name: str = "",
        missing_columns: list[str] | None = None,
        context: dict[str, object] | None = None,
    ) -> None:
        super().__init__(message, context)
        self.dataset_name = dataset_name
        self.missing_columns: list[str] = missing_columns or []


# ===========================================================================
# Infrastructure Errors
# ===========================================================================


class ModelProviderError(GrowthAdvisorError):
    """
    Raised when an LLM call fails or the ModelProvider cannot construct a model.

    Examples:
      - Invalid GEMINI_API_KEY
      - Rate limit exceeded (after retries)
      - Unsupported model_id

    Ref: ADR-003 | Engineering Plan S4.1 (ModelProvider.get_model)
    """

    def __init__(
        self,
        message: str,
        agent_id: str = "",
        model_id: str = "",
        context: dict[str, object] | None = None,
    ) -> None:
        super().__init__(message, context)
        self.agent_id = agent_id
        self.model_id = model_id


class MCPConnectionError(GrowthAdvisorError):
    """
    Raised when an MCP daemon process is unreachable or returns an error.

    Examples:
      - Filesystem MCP server process not running
      - SQLite MCP server crashed and did not restart
      - JSON-RPC response parse failure

    Ref: PROJECT_CONTEXT.md §6 MCP Usage
         ADR-002 (Skills 5 & 6 — process-isolated MCP Access)
    """

    def __init__(
        self,
        message: str,
        server_name: str = "",
        tool_name: str = "",
        context: dict[str, object] | None = None,
    ) -> None:
        super().__init__(message, context)
        self.server_name = server_name  # 'filesystem' or 'sqlite'
        self.tool_name = tool_name


class PersistenceError(GrowthAdvisorError):
    """
    Raised when a SQLite persistence operation fails.

    Examples:
      - SQLite database locked (busy timeout exceeded)
      - Constraint violation in analysis_runs table
      - JSON serialization failure for recommendations

    Ref: ADR-004 | ARCHITECTURE_READINESS_REVIEW.md §3.2 (WAL mode)
    """

    def __init__(
        self,
        message: str,
        operation: str = "",
        table: str = "",
        context: dict[str, object] | None = None,
    ) -> None:
        super().__init__(message, context)
        self.operation = operation  # 'insert', 'select', 'schema_init'
        self.table = table


# ===========================================================================
# Workflow Errors
# ===========================================================================


class WorkflowAbortError(GrowthAdvisorError):
    """
    Raised to signal that the ADK workflow should halt immediately.

    This is raised by the workflow coordinator when a security gate or
    critical validation step fails. It is caught at the top-level workflow
    runner which transitions workflow_status to 'aborted'.

    Ref: PROJECT_CONTEXT.md §5 Execution Sequence (Security Gate → Abort)
         ADR-005 (Inbound / Outbound gateway abort behaviour)
    """

    def __init__(
        self,
        message: str,
        failed_node: str = "",
        cause: Exception | None = None,
        context: dict[str, object] | None = None,
    ) -> None:
        super().__init__(message, context)
        self.failed_node = failed_node
        self.cause = cause


class SecurityGateError(WorkflowAbortError):
    """
    Raised by TrustSecurityAdvisor when any security check fails.

    This is the specific exception type raised at inbound and outbound
    security gates. It is a subclass of WorkflowAbortError so it is caught
    by the top-level workflow handler which sets workflow_status='aborted'.

    Raised by:
      TrustSecurityAdvisor.run_inbound_check()  (Node 1)
      TrustSecurityAdvisor.run_outbound_check() (Node 7)

    Ref: ADR-005 (First-Class Security Workflow — abort behaviour)
         Engineering Plan S5.1
    """

    def __init__(
        self,
        message: str,
        context: dict[str, object] | None = None,
    ) -> None:
        super().__init__(
            message,
            failed_node="trust_security",
            context=context,
        )

