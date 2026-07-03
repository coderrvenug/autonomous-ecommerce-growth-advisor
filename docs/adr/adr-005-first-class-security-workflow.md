# ADR-005: First-Class Security Workflow Integration

## Status
Approved

## Context
AI agents are susceptible to prompt injection, data extraction attacks, and unauthorized tool execution. Designing security as an afterthought leads to vulnerabilities, especially when agents parse arbitrary text fields from user-uploaded files. Security reviews must be woven directly into the core execution graph, acting as strict gates before any business logic executes and before any final reports are shown to the user.

## Decision
We will establish security as a first-class citizen in the system architecture by implementing a dedicated **Trust & Security Advisor** agent that sits at both the inbound and outbound boundaries of the ADK workflow graph.

### Core Security Checks & Locations

1. **Inbound Gateway (Post-Upload)**
   * *When*: Immediately after files are uploaded and saved to the temp directory.
   * *Security Check*: The `Trust & Security Advisor` executes and calls the **CSV Parsing** skill (to check structure and schema matching), the **Prompt Injection Detection** skill (to scan text columns for malicious strings), and the **Tool Permission Validation** skill (to confirm the execution environment matches a low-privilege context).
   * *Outcome*: If any check fails, the workflow aborts instantly, and an error is logged.

2. **Outbound Gateway (Pre-Render & Persistence)**
   * *When*: Immediately after the `Growth Strategist` has compiled the final recommendations report, before it is written to the database or displayed in the Streamlit UI.
   * *Security Check*: The `Trust & Security Advisor` performs a final text scan using the **Prompt Injection Detection** skill on the generated report to ensure no data leaks or system prompt leakage occurred during the synthesis phase.

### Removal of Runtime STRIDE modeling (TDA Directive)
Following Technical Design Authority audit, runtime STRIDE modeling has been removed from the active execution path. STRIDE remains an offline design-time blueprint. Live transaction safety is maintained entirely by deterministic input validators and semantic prompt injection checks.

## Consequences

### Consequences (Pros)
* **Robust Defense-in-Depth**: Mitigates prompt injection and CSV injection attacks before they reach downstream business agents.
* **Audit Compliance**: All runs are verified and logged with an explicit safety status.
* **No Afterthought Security**: Hardcoded security gates prevent execution bypasses.
* **Efficiency**: Removing the STRIDE LLM check reduces latency and token consumption.

### Consequences (Cons)
* **Performance Overhead**: Adding two security gates increases total API latency.
* **Potential False Positives**: Safe text entries in search logs could trigger injection alerts, requiring tuning of detection thresholds.
