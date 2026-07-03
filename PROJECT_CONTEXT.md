# Project Context: Autonomous E-commerce Growth Advisor

This document serves as the persistent knowledge base and source of truth for the **Autonomous E-commerce Growth Advisor** repository. It contains the engineering guidelines, architecture patterns, and conventions governing this project.

---

## 1. Project Vision

### 1.1. Business Problem
Merchants and Growth Managers are faced with an overwhelming amount of raw operational e-commerce data (inventory levels, click-through rates, promotional campaigns, and catalog lists). Standard dashboards display metrics but do not explain *why* issues occur or *how* to solve them. Growth managers spend significant time manually correlating spreadsheets, resulting in lost sales opportunities and inefficient capital allocation.

### 1.2. Target Users
* **Marcus Vance (Primary - Senior Growth Manager)**: Needs direct, actionable recommendations ordered by financial ROI to make quick merchandising decisions.
* **Sarah Chen (Secondary - Director of E-commerce)**: Needs high-level executive summaries and aggregate revenue opportunity forecasts.

### 1.3. MVP Scope
The application ingests four core datasets (`products.csv`, `inventory.csv`, `search_logs.csv`, `promotions.csv`) via a Streamlit web uploader. It evaluates three domain areas:
* **Search Performance**: Friction points, low conversion query terms, and zero-results search traffic.
* **Inventory Health**: Stockouts (revenue opportunity loss) and overstock (dead capital holding costs).
* **Promotion Effectiveness**: Campaign lift, cannibalization rates, and margin trends.

### 1.4. Success Criteria
* **Actionability**: 100% of outputs are presented as concrete business cases (Heuristic Opportunity $\rightarrow$ Estimated Impact $\rightarrow$ Action Plan) instead of raw tables.
* **Security Integrity**: Abort execution instantly if any file validation, prompt injection payload, or safety auditing rules are triggered.
* **ADK Alignment**: Clear demonstration of multi-agent coordination, sequential execution graphs, and decoupled state management.

---

## 2. Architecture Overview

The system is constructed as a **hybrid Agent + Skill model** within the Google Agent Development Kit (ADK). Business goals, task execution, session state, and reasoning are delegated to first-class, stateful ADK Agents. Programmatic routing and state transitions are governed by a deterministic ADK Workflow.

### 2.1. System Architecture Diagram

This diagram outlines the process-level boundaries of the architecture, showing the separate OS processes for the Filesystem MCP and SQLite MCP servers.

```mermaid
graph TD
    User([Growth Manager]) <--> |Upload CSVs / Chat| StreamlitUI[Streamlit Web App Process]
    StreamlitUI <--> |Invokes Graph| ADKWorkflow[ADK Workflow Runtime]
    
    subgraph Main Python Process [ADK Sandbox Process]
        ADKWorkflow <--> |Orchestrates| CoordinatorNode[Deterministic Workflow Orchestration]
        CoordinatorNode <--> |Validates Safety| SecurityAgent[Trust & Security Advisor]
        CoordinatorNode --> |1. Run| SearchAgent[Search Insights Advisor]
        CoordinatorNode --> |2. Run| InventoryAgent[Inventory Health Advisor]
        CoordinatorNode --> |3. Run| PromoAgent[Promotion Advisor]
        CoordinatorNode --> |4. Run| StrategistAgent[Growth Strategist]
    end

    subgraph Filesystem MCP Server [Isolated Process]
        fs_core[Filesystem Manager Daemon]
    end

    subgraph SQLite MCP Server [Isolated Process]
        db_core[SQLite Database Daemon]
    end

    %% Process communication via stdin/stdout
    Main/ADKWorkflow <--> |JSON-RPC over stdio| Filesystem
    Main/ADKWorkflow <--> |JSON-RPC over stdio| SQLite
    
    ADKWorkflow <--> |API Calls| GeminiAPI[Vertex AI Gemini API]
```

### 2.2. Workflow Diagram

This diagram displays the sequential execution routing managed by the deterministic ADK Workflow.

```mermaid
graph LR
    Start([User CSV Ingestion]) --> SecurityGate{Trust & Security Advisor}
    SecurityGate --> |Pass: Secure| SearchNode[Search Insights Advisor]
    SecurityGate --> |Fail: Abort| Stop([Abort Execution])
    
    SearchNode --> InventoryNode[Inventory Health Advisor]
    InventoryNode --> PromoNode[Promotion Advisor]
    PromoNode --> StrategistNode[Growth Strategist]
    
    StrategistNode --> OutboundSecurity{Security Scan}
    OutboundSecurity --> |Pass: Clean| Persistence[Save to SQLite MCP]
    OutboundSecurity --> |Fail: Abort| Stop
    
    Persistence --> Render([Render Streamlit UI])
```

---

## 3. Agent Responsibility Matrix

| Agent Name | LLM Core | Primary Responsibility | Input Parameters | Output Format |
| :--- | :--- | :--- | :--- | :--- |
| **Trust & Security Advisor** | `gemini-2.5-flash` | Performs file validation, prompt injection scanning, and permission validation. Generates a structured Security Assessment. | Raw uploaded CSV metadata, workspace files, dynamic inputs/outputs. | JSON: `{status: "pass"\|"fail", assessment: string, risk_tier: string}` |
| **Search Insights Advisor** | `gemini-2.5-flash` | Runs deterministic Pandas searches, calculates CTR/conversions, and uses LLM to generate synonym recommendations and intent analysis. | `search_logs.csv` and `products.csv` aggregates. | JSON: list of Search issues with advisory recommendation cards. |
| **Inventory Health Advisor** | `gemini-2.5-flash` | Runs safety stock and stockout calculations in Pandas, and uses LLM to reason on reorder alerts and lead time bottleneck plans. | `inventory.csv` and `products.csv` aggregates. | JSON: list of Inventory issues with advisory recommendation cards. |
| **Promotion Advisor** | `gemini-2.5-flash` | Calculates lift and margins in Pandas, and uses LLM to classify promotion ROI and cannibalization effects. | `promotions.csv` and `products.csv` aggregates. | JSON: list of Promotion issues with advisory recommendation cards. |
| **Growth Strategist** | `gemini-2.5-flash` | Synthesizes recommendations from all three specialist advisors, prioritizes items (Impact/Complexity Matrix), and drafts the unified Markdown growth briefing. | JSON outputs from Search, Inventory, and Promotion advisors. | Markdown text: Executive Growth Briefing. |

---

## 4. Skill Matrix

| Skill Name | Purpose | Owning Package | Consuming Agents / Modules | Paradigm |
| :--- | :--- | :--- | :--- | :--- |
| **CSV Parsing** | Loads, formats, and structural verifies CSV headers and columns. | `src.skills.csv_parsing` | `Trust & Security Advisor`, programmatic Workflow engine | Deterministic |
| **KPI Calculation** | Runs exact mathematical formulas (CTR, Safety Stock, Lost sales margins, Lift). | `src.skills.kpi_calculation` | `Search Insights Advisor`, `Inventory Health Advisor`, `Promotion Advisor`, `Growth Strategist` | Deterministic |
| **Recommendation Generation** | Transforms anomaly data points into formatted action cards. | `src.skills.recommendation_generation` | `Search Insights Advisor`, `Inventory Health Advisor`, `Promotion Advisor` | LLM-powered |
| **Report Formatting** | Aggregates findings into executive summary templates. | `src.skills.report_formatting` | `Growth Strategist`, `Trust & Security Advisor` | Deterministic |
| **Filesystem MCP Access** | Interacts safely with isolated runtime temp files. | `src.skills.filesystem_mcp` | programmatic Workflow engine, `Trust & Security Advisor` | Deterministic (Process-Isolated Server) |
| **SQLite MCP Access** | Connects to the DB to execute session inserts/queries. | `src.skills.sqlite_mcp` | programmatic Workflow engine, `Growth Strategist` | Deterministic (Process-Isolated Server) |
| **Prompt Injection Detection** | Analyzes text boundaries for instruction-override patterns. | `src.skills.injection_detection` | `Trust & Security Advisor` | Hybrid |
| **Tool Permission Validation** | Audits tool execution environments for sandboxed boundaries. | `src.skills.permission_validation` | `Trust & Security Advisor` | Deterministic |

---

## 5. Execution Sequence

The following step-by-step sequence details the workflow of a single execution run:

1. **Ingestion & Inbound Security Gate**:
   * Marcus uploads CSV datasets via the Streamlit UI.
   * The files are saved inside a session-isolated directory.
   * The **Trust & Security Advisor** executes first. It calls the **CSV Parsing** skill (verifies headers, format, strips formulas), the **Prompt Injection Detection** skill (scans for injection text), and the **Tool Permission Validation** skill (verifies sandbox limits).
   * It outputs a formal **Security Assessment** payload. If the status is `fail`, the workflow halts immediately and displays an error.
2. **Deterministic Data Pre-Aggregation**:
   * The programmatic workflow uses localized Pandas routines to summarize the raw CSV data, extracting high-level metrics (e.g., safety stocks, lift percentages, zero-results terms) to keep context windows small.
3. **Specialist Evaluation Chain**:
   * **Search Insights Advisor**: Runs Pandas queries to find conversion gaps, then calls Gemini (via the **Recommendation Generation** skill) to draft synonym fixes and search remedies.
   * **Inventory Health Advisor**: Runs stockout lost-revenue queries, then calls Gemini (via the **Recommendation Generation** skill) to reason on reorder timing and safety inventory plans.
   * **Promotion Advisor**: Runs lift calculation queries, then calls Gemini (via the **Recommendation Generation** skill) to reason on ROI classification.
4. **Strategy Synthesis**:
   * The **Growth Strategist** gathers all raw anomalies and recommendations from the specialists.
   * It calculates the combined ROI, maps items to the Prioritization Matrix, and calls Gemini to draft the unified Markdown **Executive Growth Briefing**.
5. **Outbound Security Gate**:
   * The **Trust & Security Advisor** scans the synthesized Markdown text using the **Prompt Injection Detection** skill to prevent system prompt leakage or indirect injection.
6. **Persistence**:
   * The workflow Coordinator calls the **SQLite MCP Access** skill to save execution metadata, the security assessment, domain recommendations, and the executive growth briefing.
7. **Display**:
   * The Streamlit UI renders the growth briefing and recommendations to Marcus.

---

## 6. MCP Usage

The system interacts with system resources through Model Context Protocol (MCP) tool schemas. **Agents are prohibited from accessing filesystem or database APIs directly using Python standard libraries (e.g. `open()`, `sqlite3.connect()`).** All database or file operations must flow through designated MCP skills.
To enforce strict OS-level privilege boundaries, these services run as **separate, process-isolated servers** in the Docker container, communicating with the main ADK process over standard input/output (stdio) channels.

### 6.1. Filesystem MCP
* **Usage**: Streamlit uploader saves files to `/tmp/growth-advisor/<session-id>/`. The `Trust & Security Advisor` and workflow Coordinator invoke the `Filesystem MCP Access` skill tool to locate, validate, read, and delete these CSVs.
* **Boundary Rules**: Absolute read/write boundaries are locked strictly to the workspace session directory. Directory traversals (`../`) are rejected.

### 6.2. SQLite MCP
* **Usage**: Storing run metrics, executive report markdown, and JSON lists of recommendations.
* **Boundary Rules**: Agents can query database states only using the `SQLite MCP Access` skill. Raw SQLite connections are prohibited in the agent prompts. If the database engine is migrated to Cloud SQL in the future, only the underlying skill driver configuration changes.

---

## 7. Security Principles

Security is a core architectural layer of the workflow.

* **STRIDE Threat Modeling**: Documented and reviewed offline as a design-time security blueprint to ensure systemic integrity. STRIDE does not run as an LLM node at transaction runtime.
* **Prompt Injection Detection**: 
  * **Inbound Check**: Scans user CSV text rows (e.g., search log queries) before routing.
  * **Outbound Check**: Scans the generated executive summary before displaying to prevent direct or indirect hijacking.
* **Tool Permission Validation**: Audits the runtime to verify that execution operates under low-privilege settings (e.g., verifying that the file handler does not have write access outside of `/tmp`).
* **Input Validation**: CSV parser enforces file upload limits (max 5MB) and rejects non-CSV headers. Strips arithmetic formulas (`=`, `@`, `+`, `-`) to prevent CSV injection.
* **Least Privilege**: The Docker runtime blocks root access. MCP file utilities are configured to block absolute host directories.
* **Safe Tool Invocation**: ADK parameters are statically typed and passed inside JSON schemas, preventing CLI shell injection.

---

## 8. Coding Standards

### 8.1. Runtime
* **Python Version**: Python 3.11.

### 6.2. Linting & Formatting
* **Formatter & Linter**: **Ruff** (replaces black, flake8, and isort). Rules enforced:
  * `I` (isort import ordering)
  * `F` (Pyflakes syntax)
  * `E`, `W` (pycodestyle errors/warnings)
  * Line length: Maximum 100 characters.

### 6.3. Typing
* Enforce strict static typing. All functions must define inputs/outputs using `typing` hints. 
* Checked using **Mypy** under `--strict` mode.

### 6.4. Testing
* **Test Runner**: **Pytest**.
* Coverage requirements: Unit tests must cover 100% of the deterministic math inside `src.skills.kpi_calculation`.
* Prompt evaluations must test security skills against injection payloads.

### 6.5. Logging
* Standardize on Python's `logging` library.
* Use structured logging format for agent traces (Run ID, Agent Name, State Node, Timestamp, Level).

---

## 9. Architecture Decision Records (ADRs)

* **[ADR-001: Multi-Agent Architecture](file:///c:/Users/rvenu/AppData/Local/Programs/antigravity/agy2-projects/growth-advisor/docs/adr/adr-001-multi-agent-architecture.md)** (Approved)
  * *Summary*: Implements five specialized ADK Agents. Employs sequential routing via a programmatic Python coordinator to ensure routing determinism and eliminate latency, while keeping specialists LLM-powered to maximize Kaggle scores.
* **[ADR-002: Hybrid Agent + Skill Model](file:///c:/Users/rvenu/AppData/Local/Programs/antigravity/agy2-projects/growth-advisor/docs/adr/adr-002-agent-skill-hybrid-model.md)** (Approved)
  * *Summary*: Establishes a clear boundary separating stateful agent business reasoning from stateless, reusable skills (such as KPI calculators, parsers, and process-isolated MCP tools).
* **[ADR-003: LLM Strategy and ModelProvider Abstraction](file:///c:/Users/rvenu/AppData/Local/Programs/antigravity/agy2-projects/growth-advisor/docs/adr/adr-003-llm-strategy-model-provider.md)** (Approved)
  * *Summary*: Standardizes on `gemini-2.5-flash` for the MVP execution while introducing the `ModelProvider` config layer to allow seamless individual agent upgrades to `gemini-2.5-pro` later.
* **[ADR-004: SQLite Persistence and Database Isolation](file:///c:/Users/rvenu/AppData/Local/Programs/antigravity/agy2-projects/growth-advisor/docs/adr/adr-004-sqlite-persistence.md)** (Approved)
  * *Summary*: Integrates a local SQLite instance to persist metadata, runs, reports, and recommendations without saving raw e-commerce CSV files.
* **[ADR-005: First-Class Security Workflow Integration](file:///c:/Users/rvenu/AppData/Local/Programs/antigravity/agy2-projects/growth-advisor/docs/adr/adr-005-first-class-security-workflow.md)** (Approved)
  * *Summary*: Places the `Trust & Security Advisor` as a mandatory pre-execution inbound validator (prompt injection, schema validation) and post-execution outbound check. Removes runtime STRIDE modeling steps.
* **[ADR-006: Kaggle MVP Scope and Implementation Priorities](file:///c:/Users/rvenu/AppData/Local/Programs/antigravity/agy2-projects/growth-advisor/docs/adr/adr-006-kaggle-mvp-scope-priority.md)** (Approved)
  * *Summary*: Prioritizes engineering design quality, skills isolation, and security controls over commercial e-commerce features (like Shopify API sync or client billing).

---

## 10. Project Principles

1. **Every feature must contribute to at least one Kaggle judging criterion** (Agentic workflow graph, Google ADK utilization, MCP tool usage, or Security/STRIDE checks).
2. **Every agent must have a single well-defined responsibility** (e.g. `Promotion Advisor` focuses strictly on promotional margins and lift; it does not generate summaries or evaluate search).
3. **Skills should encapsulate reusable capabilities and should only exist when they are reusable by multiple agents** (e.g., `KPI Calculation` is used by all specialist agents and the strategist).
4. **Use deterministic Python for calculations whenever possible** (never ask the LLM to sum revenue column values or calculate inventory reorder points).
5. **Use Gemini only where reasoning, synthesis or natural language generation provides clear value** (e.g. drafting reports or assessing search intents).
6. **All external resource access must occur through MCP** (no direct filesystem or sqlite packages are imported in business agents).
7. **Security validation must occur before recommendations are generated** (the `Trust & Security Advisor` blocks execution on validation failure).
8. **Keep the implementation as simple as possible while clearly demonstrating Google ADK, Antigravity, MCP, Skills and Security** (avoid cloud orchestration pipelines or multi-tenant database clusters).
9. **Avoid unnecessary abstractions, frameworks or infrastructure** (use Streamlit's basic state management instead of custom state synchronization servers).
10. **Every architectural change should preserve maintainability, testability and extensibility** (ensure mock data scripts exist for development).
11. **Prefer composition over duplication** (reuse skills across agents instead of replicating processing steps).
12. **Every new implementation should include acceptance criteria and verification steps** (no feature is deployed without associated verification checklists).
13. **Every agent should expose its reasoning, inputs, outputs, and execution status in a way that can be visualized during the demo.**

---

## 11. Definition of Done (DoD)

Before any task, issue, or branch is considered complete, it must pass the following quality gates:

1. **Successful Build**: The application, all packages, and Docker runtimes compile and execute without errors.
2. **Lint Verification**: Running `ruff check .` returns no warnings or violations.
3. **Strict Type Checking**: Running `mypy .` reports zero typing errors under strict mode.
4. **Test Suite Passes**: `pytest` returns green on all unit, integration, and prompt evaluation tests.
5. **Documentation Updated**: Target README files and `PROJECT_CONTEXT.md` are updated if any parameters are altered.
6. **ADR Consistency**: No structural architectural changes are introduced unless a new Architecture Decision Record has been approved and added to the ADR index.
