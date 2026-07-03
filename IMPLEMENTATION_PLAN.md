# Implementation Plan: Autonomous E-commerce Growth Advisor

This document establishes the production-quality engineering execution plan for building the **Autonomous E-commerce Growth Advisor**. It serves as the step-by-step developer guide to implement, verify, and package the codebase.

---

## 1. Executive Summary

### 1.1. Project Objective
Build an **Autonomous E-commerce Growth Advisor** that ingests operational store CSV datasets, evaluates them via a specialized multi-agent graph, and produces a prioritized portfolio of actionable growth recommendations mapped to estimated financial opportunities.

### 1.2. MVP Scope
* **Ingestion**: Four CSV files (`products.csv`, `inventory.csv`, `search_logs.csv`, `promotions.csv`).
* **Specialist Analysis**: Search conversions, safety stock/stockouts, and promotional ROI.
* **Orchestration**: Sequential routing using a programmatic Google ADK Workflow.
* **Outputs**: A structured Security Assessment, Prioritized Recommendation Cards, and a compiled Executive Growth Briefing.
* **Infrastructure**: Process-isolated Filesystem and SQLite MCP servers, packaged in Docker, running a Streamlit UI.

### 1.3. Implementation Philosophy
* **Deterministic Calculations**: Run all data manipulation, sums, and KPIs in Python/Pandas skills; use LLMs strictly for text synthesis and recommendation copywriting.
* **Frictionless Deployment**: Run the application and its daemon MCP servers in a single Docker container managed by `supervisord`.
* **Zero Trust Security**: Run validation and injection detection *before* any business agent parses data.

### 1.4. Architectural Constraints
* **Process Isolation**: The main application communicates with Filesystem and SQLite storage *only* via process-isolated MCP servers over stdio pipes. Direct database imports (`sqlite3`) are prohibited.
* **Model Standard**: All LLM tasks are executed on `gemini-2.5-flash` using a central configuration registry.

### 1.5. Success Criteria
* **DoD Compliance**: 100% test coverage for KPI mathematics, zero Ruff lint errors, and strict Mypy verification.
* **Kaggle Alignment**: Seamless demo capability showing agent thought traces and execution status.

---

## 2. Sprint Plan

We split the project into 4 logical execution phases.

```
Sprint Sequence:
Phase 1: Bootstrapping & MCP Servers (Setup repository, formatters, and process daemons)
             ↓
Phase 2: Core Skills & Calculations (Deterministic Pandas KPI libraries & text safety checks)
             ↓
Phase 3: ADK Agent Network & Workflow (Domain specialists, Growth Strategist, & workflow graph)
             ↓
Phase 4: Streamlit UI, Observability & Packaging (Frontend, demo dashboard, Docker orchestration)
```

### Phase 1: Ingestion, Database & MCP Bootstrapping
* **Purpose**: Establish project dependencies, linting configurations, and separate process MCP servers.
* **Deliverables**: Ruff/Mypy files, Filesystem MCP server daemon, SQLite schema and database MCP daemon, integration tests.
* **Dependencies**: Python 3.11 environment.
* **Git Commits**: `feat: bootstrap workspace configurations`, `feat: implement filesystem mcp server`, `feat: implement sqlite mcp server`.
* **Definition of Done**: Filesystem and SQLite MCP servers run as independent CLI processes, parse JSON-RPC commands, and pass unit tests.
* **Suggested Branch**: `phase-1-mcp-bootstrap`
* **PR Title**: `Phase 1: Ingest, Database Schema and MCP Process Daemons`
* **Effort Estimate**: 8 Hours.

### Phase 2: Reusable Skills & Calculations
* **Purpose**: Implement the mathematical engine and safety validators as decoupled skills.
* **Deliverables**: `csv_parsing`, `kpi_calculation`, `report_formatting`, `injection_detection`, and `permission_validation` modules.
* **Dependencies**: Phase 1.
* **Git Commits**: `feat: implement csv parsing and formula scrub`, `feat: implement pandas kpi calculations`, `feat: implement prompt injection detection`.
* **Definition of Done**: 100% test coverage on `kpi_calculation` formulas and verification that the injection detector blocks malformed strings.
* **Suggested Branch**: `phase-2-reusable-skills`
* **PR Title**: `Phase 2: In-Memory Calculators and Input Guardrails`
* **Effort Estimate**: 10 Hours.

### Phase 3: ADK Agent Network & Sequential Workflow
* **Purpose**: Integrate ADK agents and connect them to a programmatic workflow graph.
* **Deliverables**: Trust & Security, Search, Inventory, Promotion, and Strategist agents. Sequential ADK Workflow routing script.
* **Dependencies**: Phase 2.
* **Git Commits**: `feat: configure adk agents and modelprovider`, `feat: implement sequential growth workflow`.
* **Definition of Done**: Running the workflow CLI compiles a mock output JSON containing domain findings and writes execution logs to SQLite.
* **Suggested Branch**: `phase-3-adk-workflow`
* **PR Title**: `Phase 3: Multi-Agent Orchestration and Synthesis`
* **Effort Estimate**: 12 Hours.

### Phase 4: UI, Packaging & Demo
* **Purpose**: Build the Streamlit interface, integrate the observability dashboard, and bundle into Docker.
* **Deliverables**: `streamlit_app.py`, `Dockerfile`, `supervisord.conf`, logging configurations.
* **Dependencies**: Phase 3.
* **Git Commits**: `feat: implement streamlit user interface`, `feat: dockerize application with supervisord process manager`.
* **Definition of Done**: Docker container boots, runs Streamlit and MCP servers, and processes uploaded CSVs end-to-end.
* **Suggested Branch**: `phase-4-ui-delivery`
* **PR Title**: `Phase 4: Streamlit Frontend and Docker Packaging`
* **Effort Estimate**: 10 Hours.

---

## 3. Work Breakdown Structure (WBS)

### Phase 1 WBS (MCP & Storage)
* **TSK-1.1**: Initialize project layout, create `.gitignore`, setup `pyproject.toml` (Ruff and Mypy settings), and write `requirements.txt`.
  * *Dependencies*: None. *Risk*: Low. *Complexity*: Simple.
  * *Acceptance*: `ruff check .` and `mypy .` run successfully.
  * *Commit*: `chore: initialize repository layout and configs`
* **TSK-1.2**: Implement `Filesystem MCP Server` as a separate Python script using `mcp` library, exposing `read_file`, `write_file`, and `list_dir` tools under `/tmp/growth-advisor/`.
  * *Dependencies*: TSK-1.1. *Risk*: Med. *Complexity*: Medium.
  * *Acceptance*: Script executes from CLI and responds to JSON-RPC initialization request over stdio.
  * *Commit*: `feat: implement filesystem mcp process daemon`
* **TSK-1.3**: Implement `SQLite MCP Server` exposing database creation, schema creation, `save_run`, `save_recommendations`, and `get_history` tools.
  * *Dependencies*: TSK-1.1. *Risk*: Med. *Complexity*: Medium.
  * *Acceptance*: Creates database file locally and parses inserts correctly.
  * *Commit*: `feat: implement sqlite mcp database daemon`

### Phase 2 WBS (Skills & Core Logic)
* **TSK-2.1**: Implement `csv_parsing` skill to read local files via Filesystem MCP, verify matching headers, and strip arithmetic prefixes (`=`, `@`, `+`, `-`).
  * *Dependencies*: TSK-1.2. *Risk*: Low. *Complexity*: Simple.
  * *Acceptance*: Safely loads products CSV, rejecting malformed structures or injected formulas.
  * *Commit*: `feat: implement csv parsing and formula sanitizer skill`
* **TSK-2.2**: Implement `kpi_calculation` skill using Pandas to compute metrics (CTR, Safety stock gaps, Stockout loss margins, Promotional lift).
  * *Dependencies*: TSK-2.1. *Risk*: Low. *Complexity*: Medium.
  * *Acceptance*: Calculations are mathematically correct and verified by Pytest unit tests.
  * *Commit*: `feat: implement pandas kpi calculations skill`
* **TSK-2.3**: Implement `injection_detection` skill scanning inputs and outputs for prompt injection patterns.
  * *Dependencies*: TSK-1.1. *Risk*: Med. *Complexity*: Medium.
  * *Acceptance*: Blocks common injection strings.
  * *Commit*: `feat: implement prompt injection detection skill`
* **TSK-2.4**: Implement `permission_validation` skill checking runtime folder read/write privileges.
  * *Dependencies*: TSK-1.2. *Risk*: Low. *Complexity*: Simple.
  * *Acceptance*: Raises an error if write permission is requested outside of designated workspace.
  * *Commit*: `feat: implement sandbox tool permission checker skill`

### Phase 3 WBS (Agents & Workflow)
* **TSK-3.1**: Build `ModelProvider` class and configuration registry mapping agent IDs to Gemini API keys and settings.
  * *Dependencies*: TSK-1.1. *Risk*: Low. *Complexity*: Simple.
  * *Acceptance*: Dynamically instantiates `gemini-2.5-flash` clients.
  * *Commit*: `feat: implement model provider registry`
* **TSK-3.2**: Implement `Trust & Security Advisor` agent consuming parsing, permission, and injection skills to return Security Assessments.
  * *Dependencies*: TSK-2.3, TSK-2.4. *Risk*: Med. *Complexity*: Medium.
  * *Acceptance*: Validates test input, producing a structured JSON safety decision.
  * *Commit*: `feat: implement trust and security advisor agent`
* **TSK-3.3**: Implement specialist business agents (`Search Insights`, `Inventory Health`, `Promotion`) as stateful ADK agents utilizing Pandas KPI calculations and LLM prompt templates.
  * *Dependencies*: TSK-2.2, TSK-3.1. *Risk*: Med. *Complexity*: Medium.
  * *Acceptance*: Specialist runs and outputs structured lists of recommendations.
  * *Commit*: `feat: implement domain specialist agents`
* **TSK-3.4**: Implement `Growth Strategist` agent to synthesize all anomalies, compile total ROI, and generate Markdown briefings.
  * *Dependencies*: TSK-3.3. *Risk*: Med. *Complexity*: Medium.
  * *Acceptance*: Generates human-readable Markdown matching PRD output requirements.
  * *Commit*: `feat: implement growth strategist synthesis agent`
* **TSK-3.5**: Implement the deterministic `Growth Workflow` graph using ADK, routing execution sequentially through the safety gate, specialists, and strategist.
  * *Dependencies*: TSK-3.2, TSK-3.4. *Risk*: High. *Complexity*: High.
  * *Acceptance*: Runs from start to finish via CLI, writing final payloads to SQLite MCP.
  * *Commit*: `feat: implement sequential adk growth workflow graph`

### Phase 4 WBS (UI & Packaging)
* **TSK-4.1**: Implement Streamlit UI presenting a file upload dashboard, analysis progress bar, recommendation cards, and copyable briefing text.
  * *Dependencies*: TSK-3.5. *Risk*: Med. *Complexity*: Medium.
  * *Acceptance*: Streams output text and refreshes analysis successfully.
  * *Commit*: `feat: implement streamlit user interface`
* **TSK-4.2**: Add the interactive demo side-panel to Streamlit displaying agent execution traces and inputs/outputs.
  * *Dependencies*: TSK-4.1. *Risk*: Low. *Complexity*: Simple.
  * *Acceptance*: Visualizes ADK workflow context history keys.
  * *Commit*: `feat: add agent trace visualization to streamlit`
* **TSK-4.3**: Write `supervisord.conf` and `Dockerfile` to launch Streamlit, SQLite MCP, and Filesystem MCP servers together.
  * *Dependencies*: TSK-1.2, TSK-1.3, TSK-4.1. *Risk*: Med. *Complexity*: Medium.
  * *Acceptance*: Docker container builds and opens the port successfully.
  * *Commit*: `ops: containerize application and process daemons`

---

## 4. Repository Build Order

We build the repository from the bottom up to ensure dependencies are fully verified at each step, minimizing testing risk:

```
[Bootstrap Configs]
       ↓
[MCP Servers (Filesystem & SQLite Process Daemons)]
       ↓
[Reusable Skills (Pandas KPI, CSV Parsing, Injection Detection)]
       ↓
[ModelProvider Setup]
       ↓
[ADK Agents (Security, Specialists, Strategist)]
       ↓
[ADK Workflow Routing Graph]
       ↓
[Streamlit Frontend & Demo UI]
       ↓
[Docker & Supervisord Orchestration]
```

### Why this Order Minimizes Risk
* **Decoupled Data Storage First**: Setting up Filesystem and SQLite MCP servers first guarantees that data access contracts are locked before writing file loaders or database write skills.
* **Deterministic Logic Before AI**: Building Pandas KPI skills and CSV parsing skills next ensures we have robust unit tests for e-commerce math before feeding data to LLMs.
* **Agents depend on Skills**: By the time we write agent prompts, their dependent capabilities (like permission checks or KPI calculations) are already built and tested.
* **Workflow Orchestrates Ready Agents**: The ADK graph can only be wired once individual agent inputs/outputs are defined.
* **UI consumes Workflow**: The Streamlit interface is just a rendering wrapper that sits on top of a fully tested execution graph.

---

## 5. Skills Implementation Plan

### 5.1. CSV Parsing (`src/skills/csv_parsing.py`)
* **Purpose**: Parse user CSV files safely, verify columns, and strip malicious formula characters.
* **Owner**: `Trust & Security Advisor`
* **Inputs**: File path string, expected headers list.
* **Outputs**: Pandas DataFrame or error code.
* **Dependencies**: `Filesystem MCP Access`.
* **Tests**: Test loading a clean file, a file with missing headers (must fail), and a file containing injection math `=cmd...` (formula characters must be stripped).
* **DoD**: Code compiles under strict Mypy, passes coverage tests, and is integrated.
* **Implementation Order**: 1

### 5.2. KPI Calculation (`src/skills/kpi_calculation.py`)
* **Purpose**: Deterministic Pandas calculations for e-commerce business math.
* **Owner**: `Search Insights Advisor`, `Inventory Health Advisor`, `Promotion Advisor`, `Growth Strategist`.
* **Inputs**: Aggregated data dictionaries.
* **Outputs**: Computed margins, Safety stocks, lift rates, and revenue opportunity metrics.
* **Dependencies**: None.
* **Tests**: Pure unit test formulas using mock DataFrames (verifying Safety Stock is mathematically correct).
* **DoD**: 100% test coverage for all calculations.
* **Implementation Order**: 2

### 5.3. Prompt Injection Detection (`src/skills/injection_detection.py`)
* **Purpose**: Scan text boundaries for hijack strings.
* **Owner**: `Trust & Security Advisor`.
* **Inputs**: Raw string text.
* **Outputs**: Safety score (`pass`/`fail`).
* **Dependencies**: `ModelProvider`.
* **Tests**: Verify detection of common prompt injection vectors (e.g. "Ignore previous instructions").
* **DoD**: Successfully blocks test injection vectors.
* **Implementation Order**: 3

### 5.4. Tool Permission Validation (`src/skills/permission_validation.py`)
* **Purpose**: Deterministic runtime checks of file write permissions.
* **Owner**: `Trust & Security Advisor`.
* **Inputs**: Path string, requested operation (`read`/`write`).
* **Outputs**: Boolean.
* **Dependencies**: `Filesystem MCP Access`.
* **Tests**: Verify write operations to forbidden folders are blocked.
* **DoD**: Execution halts if directory boundaries are breached.
* **Implementation Order**: 4

### 5.5. Recommendation Generation (`src/skills/recommendation_generation.py`)
* **Purpose**: Formats business anomaly metrics into advisory cards.
* **Owner**: Specialist Advisors.
* **Inputs**: Calculated KPI anomalies dictionary.
* **Outputs**: Formatted recommendation objects.
* **Dependencies**: `ModelProvider`.
* **Tests**: Test output maps to requested JSON keys.
* **DoD**: Generates valid recommendation JSON.
* **Implementation Order**: 5

### 5.6. Report Formatting (`src/skills/report_formatting.py`)
* **Purpose**: Synthesize markdown templates for the Growth Strategist.
* **Owner**: `Growth Strategist`.
* **Inputs**: Priority opportunities list.
* **Outputs**: Markdown briefing text.
* **Dependencies**: None.
* **Tests**: Check table structure and layout formatting.
* **DoD**: Formats Markdown tables correctly.
* **Implementation Order**: 6

---

## 6. MCP Implementation Plan

### 6.1. Filesystem MCP Server (`src/mcp/filesystem_server.py`)
* **Responsibilities**: Expose tools (`read_file`, `write_file`, `list_dir`) to work with CSV uploads in `/tmp/growth-advisor/`.
* **Security**: Absolute path filtering. Rejects directory traversal payloads containing `..`.
* **Testing**: Expose server locally, invoke via command line, send JSON-RPC tool calls.
* **Failure Scenarios**: File not found (return custom error code), permission denied (return security error).
* **Acceptance Criteria**: Running the server process and calling `read_file` returns file contents safely without process crashes.

### 6.2. SQLite MCP Server (`src/mcp/sqlite_server.py`)
* **Responsibilities**: Store run history metrics and synthesized briefings. Expose schema creation, `save_run`, and `get_history` tools.
* **Security**: No raw user SQL strings allowed; inputs must be bound to parameterized queries inside the tool.
* **Testing**: Invoke SQLite tool calls and inspect DB contents locally.
* **Failure Scenarios**: Database locked (implement retry loop), SQL syntax error (return structural validation error).
* **Acceptance Criteria**: Saves execution logs and retrieves past runs successfully.

---

## 7. Agent Implementation Plan

### 7.1. Trust & Security Advisor
* **Responsibilities**: Validate uploads, scan for injection, verify permissions, and output Security Assessments.
* **Inputs**: File path metadata, raw text buffers.
* **Outputs**: JSON Security Assessment.
* **Skills Consumed**: `CSV Ingestion`, `Prompt Injection Detection`, `Tool Permission Validation`, `Filesystem MCP Access`.
* **Context Consumed**: Inbound CSV records.
* **Context Produced**: `state.security_assessment`.
* **Failure Scenarios**: Blocked uploads, active injection payloads.
* **Testing Strategy**: Mock uploads containing injection and confirm workflow halts.
* **Implementation Order**: 1

### 7.2. Search Insights Advisor
* **Responsibilities**: Detect zero-results search opportunities and conversion gaps.
* **Inputs**: Pre-aggregated query log data.
* **Outputs**: List of Search opportunities.
* **Skills Consumed**: `KPI Calculation`, `Recommendation Generation`.
* **Context Consumed**: Aggregated search log dictionaries.
* **Context Produced**: `state.search_findings`.
* **Failure Scenarios**: Empty logs (log warning, proceed).
* **Testing Strategy**: Assert zero-results search terms appear in output.
* **Implementation Order**: 2

### 7.3. Inventory Health Advisor
* **Responsibilities**: Detect safety stock gaps, stockout revenue losses, and holding costs.
* **Inputs**: Pre-aggregated stock levels and lead times.
* **Outputs**: List of Inventory opportunities.
* **Skills Consumed**: `KPI Calculation`, `Recommendation Generation`.
* **Context Consumed**: Aggregated inventory logs.
* **Context Produced**: `state.inventory_findings`.
* **Failure Scenarios**: Missing pricing (fallback to product cost base, log warning).
* **Testing Strategy**: Test item with zero inventory generates correct stockout value.
* **Implementation Order**: 3

### 7.4. Promotion Advisor
* **Responsibilities**: Evaluate discount lift and campaign ROI.
* **Inputs**: Pre-aggregated sales lift data.
* **Outputs**: List of Promotion opportunities.
* **Skills Consumed**: `KPI Calculation`, `Recommendation Generation`.
* **Context Consumed**: Aggregated promotions metrics.
* **Context Produced**: `state.promotion_findings`.
* **Failure Scenarios**: Negative lift calculation.
* **Testing Strategy**: Verify low-margin campaigns are classified as "Retire".
* **Implementation Order**: 4

### 7.5. Growth Strategist
* **Responsibilities**: Prioritize findings and compile Markdown executive briefings.
* **Inputs**: Decoupled findings from Search, Inventory, and Promotion advisors.
* **Outputs**: Executive Growth Briefing (Markdown).
* **Skills Consumed**: `Report Formatting`, `SQLite MCP Access`.
* **Context Consumed**: Combined specialist output keys.
* **Context Produced**: `state.executive_briefing`.
* **Failure Scenarios**: Formatting error (log error, output raw text).
* **Testing Strategy**: Verify priority matrix layout contains all input recommendations.
* **Implementation Order**: 5

---

## 8. Workflow Implementation Plan

We implement the execution graph using the **Google ADK Workflow engine** in programmatic Python:

### 8.1. State Definition
We establish a central `State` class in ADK:
```python
from google.adk import WorkflowState

class GrowthAdvisorState(WorkflowState):
    session_id: str
    uploaded_files: list
    security_assessment: dict
    search_findings: list
    inventory_findings: list
    promotion_findings: list
    executive_briefing: str
```

### 8.2. Graph Nodes & Transitions
* **Node 1: Security Gate**: Runs the `Trust & Security Advisor`. If status is `fail`, routes to **Node Abort**, ending execution.
* **Node 2: Data Pre-processing**: Deterministic Pandas aggregation.
* **Node 3: Search Analysis**: Runs `Search Insights Advisor`.
* **Node 4: Inventory Analysis**: Runs `Inventory Health Advisor`.
* **Node 5: Promotion Analysis**: Runs `Promotion Advisor`.
* **Node 6: Strategic Synthesis**: Runs `Growth Strategist`.
* **Node 7: Output Security Gate**: Scans final report text.
* **Node 8: Persistence Node**: Saves run metadata, assessment, and report via SQLite MCP.

### 8.3. Error Handling & Observability
* **Global Try-Catch**: Any unexpected crash logs the stack trace to stdio and updates SQLite run status to `FAILED`.
* **Observability Dashboard**: Streamlit reads the workflow context history metadata to display the active agent, inputs, outputs, and execution status.

### 8.4. Future Parallelisation Strategy
Because the specialist nodes (Nodes 3, 4, 5) write to isolated keys on the shared state and do not share inter-dependencies, we can parallelize execution later by replacing:
```python
workflow.add_sequence([search_node, inventory_node, promotion_node])
```
with an ADK fork-join construct:
```python
workflow.add_fork([search_node, inventory_node, promotion_node])
```
without changing agent implementations.

---

## 9. Testing Strategy

### 9.1. Test Suites Overview

| Category | Purpose | Scope | Tools | Success Criteria |
| :--- | :--- | :--- | :--- | :--- |
| **Unit Tests** | Verify business logic math and parsing rules. | `kpi_calculation.py`, `csv_parsing.py`. | Pytest | 100% mathematical accuracy on KPI formulas. |
| **Integration Tests** | Validate MCP connection structures. | `filesystem_server.py`, `sqlite_server.py`. | Pytest, client mock | JSON-RPC calls succeed without process crash. |
| **Workflow Tests** | Validate sequential graph execution routing. | ADK Workflow graph nodes. | ADK test runner | Invalid inputs route to abort; clean runs persist to DB. |
| **Security Tests** | Verify injection detection and sandbox controls. | `injection_detection.py`, `permission_validation.py`. | Injection payloads | Blocks 100% of standard injection strings. |
| **End-to-End Tests** | Validate Streamlit upload to rendering pipeline. | Streamlit web client. | Playwright / Browser Agent | Page renders the prioritized matrix and executive summary. |

---

## 10. Security Checklist

* [ ] **Input Validation**: Stripping math formula characters in the CSV parsing skill.
* [ ] **Prompt Injection (Inbound)**: Security Advisor scans free-text columns of CSV files before processing.
* [ ] **Prompt Injection (Outbound)**: Security Advisor scans final generated executive briefings before display.
* [ ] **Tool Permissions**: Deterministic sandbox policy checks prevent file write access outside `/tmp/`.
* [ ] **Least Privilege**: The Docker containers execute under low-privilege users.
* [ ] **Secrets Management**: Read API keys and database credentials from environment variables (`.env`), never hardcoded in source control.
* [ ] **Audit Logs**: SQLite persistence records safety audit statuses and execution durations.
* [ ] **MCP Process Isolation**: Separate background processes handle Filesystem and SQLite storage.

---

## 11. Deployment Plan

### 11.1. Docker Configuration
We package the application in a single Docker image:
* **Base Image**: `python:3.11-slim`.
* **Process Manager**: **Supervisord**. It launches:
  1. Streamlit web application on port 8501.
  2. Filesystem MCP server process.
  3. SQLite MCP server process.
* **Exposed Port**: `8501` (Streamlit).

### 11.2. Environment Variables
* `GEMINI_API_KEY`: API access key for Vertex AI / Gemini.
* `WORKSPACE_DIR`: Path string pointing to sandboxed `/tmp/growth-advisor/`.
* `SQLITE_DB_PATH`: Location of local db file (`/tmp/growth-advisor/advisor.db`).

### 11.3. Health Checks
A standard `HEALTHCHECK` directive in the Dockerfile executes `curl --fail http://localhost:8501/_stcore/health` to confirm Streamlit is responding.

---

## 12. Kaggle Submission Checklist

| Judged Deliverable | Rubric Requirement | Verification Metric | Location |
| :--- | :--- | :--- | :--- |
| **Google ADK** | Demonstrate multi-agent graphs and orchestration. | Programmatic Workflow graph containing 5 distinct ADK nodes. | `src/workflow/growth_workflow.py` |
| **MCP** | Decoupled tool execution over process boundaries. | Isolated stdio process daemons running SQLite and Filesystem servers. | `src/mcp/` |
| **Antigravity** | Clean codebase alignment with workspace configurations. | Complete `PROJECT_CONTEXT.md` handbook matching ADR indices. | Root folder |
| **Security** | STRIDE audit + active guardrails. | First-class Inbound/Outbound security gates blocking prompt injection. | `src/agents/security_agent.py` |
| **Agent Skills** | Decoupled business capabilities. | Decoupled `kpi_calculation` and `csv_parsing` tested via unit runs. | `src/skills/` |
| **Demo UI** | Visualized reasoning and thought trace dashboard. | Streamlit side-panel rendering inputs, outputs, and status. | `src/ui/streamlit_app.py` |

---

## 13. Implementation Risks & Mitigations

* **Technical Risk: Stdio Stream Collisions**
  * *Description*: Main process stdio output mixing with MCP JSON-RPC logs, breaking the communications pipeline.
  * *Mitigation*: Ensure the MCP servers redirect standard python logger outputs to stderr, keeping stdout clean exclusively for JSON-RPC payloads.
* **Schedule Risk: Model Rate Limits**
  * *Description*: Running sequential agent calls during the demo exceeds Gemini API quotas.
  * *Mitigation*: Implement caching on Pandas aggregates so repeat analysis runs with the same datasets do not trigger fresh LLM calls.
* **Architecture Risk: Concurrency Conflicts in Streamlit**
  * *Description*: Concurrent Streamlit users overwriting each other's uploaded files.
  * *Mitigation*: Key the workspace folders using session UUIDs (`/tmp/growth-advisor/<session-id>/`).

---

## 14. Daily Execution Plan

### Day 1: Scaffolding, Models & MCP Servers
* **Objective**: Configure project structures, Mypy/Ruff rules, and separate process MCP servers.
* **Deliverables**: Configurations, `filesystem_server.py`, `sqlite_server.py`.
* **Duration**: 8 Hours.
* **Commits**: `chore: setup ruff/mypy`, `feat: implement filesystem mcp server`, `feat: implement sqlite mcp server`.
* **Validation**: Launch MCP servers from command line and verify they initialize over stdio.

### Day 2: Reusable Skills & Mathematics
* **Objective**: Implement in-memory calculators, parsers, and prompt injection filters.
* **Deliverables**: `csv_parsing.py`, `kpi_calculation.py`, `injection_detection.py`, `permission_validation.py`.
* **Duration**: 8 Hours.
* **Commits**: `feat: implement csv parser skill`, `feat: implement pandas business calculations`, `feat: implement injection detection skill`.
* **Validation**: Run `pytest tests/unit/` to verify mathematical accuracy of KPIs and injection filters.

### Day 3: Agent Personas & ADK Workflow Integration
* **Objective**: Build the 5 ADK agents and connect them into the sequential workflow graph.
* **Deliverables**: Security, Search, Inventory, Promotion, and Strategist agents. `growth_workflow.py`.
* **Duration**: 8 Hours.
* **Commits**: `feat: implement adk agents`, `feat: implement sequential workflow graph`.
* **Validation**: Run `python -m src.workflow.growth_workflow` via CLI and confirm data flows to database.

### Day 4: Streamlit UI & Demo Visualizations
* **Objective**: Create the web interface and the agent visualization panel.
* **Deliverables**: `streamlit_app.py`.
* **Duration**: 8 Hours.
* **Commits**: `feat: implement streamlit user interface`, `feat: implement agent trace visualizer`.
* **Validation**: Start Streamlit locally, upload mock CSVs, and verify recommendations render correctly.

### Day 5: Dockerization, Security Scan & Final Verification
* **Objective**: Bundle the project with Supervisord and run end-to-end integration tests.
* **Deliverables**: `Dockerfile`, `supervisord.conf`, `pytest` integration test suite.
* **Duration**: 8 Hours.
* **Commits**: `ops: dockerize application`, `test: implement e2e test suite`.
* **Validation**: Build Docker container, launch locally, and run E2E browser tests to verify zero regressions.

---

## 15. Definition of Done (DoD)

A task or milestone is completed only when it satisfies the following criteria:

* **Code Quality**: `ruff check .` returns no warnings or formatting errors. `mypy --strict .` reports zero typing issues.
* **Test Coverage**: 100% unit test coverage on core math calculations; all integration and workflow runs pass.
* **Security Verification**: Input scanner successfully blocks prompt injection text strings. MCP file operations reject absolute path traversal payloads.
* **Kaggle Validation**: Verified that all ADK Workflow, Skills, separate MCP servers, and Demo trace requirements are fully implemented.
* **Documentation**: `PROJECT_CONTEXT.md` is fully synchronized with changes.
* **Artifact Consistency**: The active implementation plan has been reviewed, approved, and updated.
