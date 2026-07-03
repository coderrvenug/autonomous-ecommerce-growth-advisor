"""
src.models.security — Security-Related Pydantic Models
========================================================
Defines the shared data contracts for security assessment results produced by
the Trust & Security Advisor agent.

Models:
  InjectionScanResult    — Output of the Prompt Injection Detection skill
  PermissionCheckResult  — Output of the Tool Permission Validation skill
  SecurityAssessment     — Aggregated output of the Trust & Security Advisor

Ref: Engineering Plan S3.5 (InjectionScanResult)
     Engineering Plan S3.6 (PermissionCheckResult)
     Engineering Plan S5.1 (SecurityAssessment)
     PROJECT_CONTEXT.md §3 Agent Matrix (Trust & Security Advisor output format)
     ADR-005 (First-Class Security Workflow)
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class InjectionScanResult(BaseModel):
    """
    Output of the Prompt Injection Detection skill (src.skills.injection_detection).

    Produced by: InjectionDetectionSkill.scan()
    Consumed by: TrustSecurityAdvisor._aggregate_assessment()

    Ref: Engineering Plan S3.5
    """

    status: Literal["pass", "fail"] = Field(
        description="Whether injection was detected. 'fail' means injection found."
    )
    method: Literal["regex", "llm", "clean"] = Field(
        description=(
            "Detection method used. 'regex' = fast-path match, "
            "'llm' = semantic escalation, 'clean' = no scan needed."
        )
    )
    risk_tier: Literal["low", "medium", "high"] = Field(
        description="Assessed risk severity of the scanned content."
    )
    detail: str = Field(
        description="Human-readable explanation of the scan result."
    )


class PermissionCheckResult(BaseModel):
    """
    Output of the Tool Permission Validation skill (src.skills.permission_validation).

    Produced by: PermissionValidationSkill.validate_path_operation()
    Consumed by: TrustSecurityAdvisor._aggregate_assessment()

    Ref: Engineering Plan S3.6
    """

    allowed: bool = Field(
        description="Whether the requested path operation is permitted."
    )
    reason: str = Field(
        description="Human-readable explanation of the permission decision."
    )
    checked_path: str = Field(
        description="The resolved absolute path that was evaluated."
    )
    operation: str = Field(
        description="The operation type that was checked: 'read' or 'write'."
    )


class SecurityAssessment(BaseModel):
    """
    Aggregated security assessment produced by the Trust & Security Advisor.

    Produced by: TrustSecurityAdvisor.run_inbound_check() and run_outbound_check()
    Consumed by: GrowthAdvisorState.security_assessment
                 ReportFormattingSkill.format_security_assessment()
                 Streamlit UI security status badge

    Output format: JSON (per PROJECT_CONTEXT.md §3 Agent Matrix)
    Ref: Engineering Plan S5.1 | ADR-005
    """

    status: Literal["pass", "fail"] = Field(
        description="Overall security gate result. 'fail' aborts the workflow."
    )
    assessment: str = Field(
        description="Human-readable summary of all security checks performed."
    )
    risk_tier: Literal["low", "medium", "high", "critical"] = Field(
        description="Highest risk tier encountered across all checks."
    )
    checks_performed: list[str] = Field(
        default_factory=list,
        description="Names of all security checks that were executed.",
    )
    failed_checks: list[str] = Field(
        default_factory=list,
        description="Names of checks that returned a failure result.",
    )
    timestamp: str = Field(
        description="ISO 8601 timestamp of when the assessment was performed."
    )
