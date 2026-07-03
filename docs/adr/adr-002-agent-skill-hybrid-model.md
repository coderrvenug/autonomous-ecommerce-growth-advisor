# ADR-002: Hybrid Agent + Skill Model

## Status
Approved

## Context
To prevent agent bloat and promote code reuse, we need to draw a clear line between "Agents" and "Skills". 
* **Agents** represent business entities, domain expertise, conversational interfaces, and reasoning nodes. 
* **Skills** are reusable, modular capabilities that can be called by multiple agents to perform stateless operations. 
Embedding calculations, parsing, and specialized security patterns inside agents leads to duplicated code, fragile testing, and higher token usage.

## Decision
We will adopt a hybrid Agent + Skill architecture. Business goals and reasoning are delegated to first-class ADK Agents, while technical capabilities are isolated into reusable Skills.

### Candidate Skills & Consumers

1. **CSV Parsing**
   * *Type*: Deterministic (Python/Pandas).
   * *Consumers*: `Trust & Security Advisor` (validates structure).
   * *Purpose*: Handles loading, schema mapping, and validation of raw user CSV data.

2. **KPI Calculation**
   * *Type*: Deterministic (Python).
   * *Consumers*: `Search Insights Advisor`, `Inventory Health Advisor`, `Promotion Advisor`, and the `Growth Strategist`.
   * *Purpose*: Executes mathematical logic (such as safety stock, daily velocity, CTR, promo lift) with absolute precision, avoiding LLM math errors.

3. **Recommendation Generation**
   * *Type*: LLM-powered (`gemini-2.5-flash`).
   * *Consumers*: `Search Insights Advisor`, `Inventory Health Advisor`, and `Promotion Advisor`.
   * *Purpose*: Converts quantitative data anomalies into structured business advisory action cards.

4. **Report Formatting**
   * *Type*: Deterministic (Python/Markdown).
   * *Consumers*: `Growth Strategist` and `Trust & Security Advisor`.
   * *Purpose*: Standardizes layout structure (e.g. compiling opportunity tables and markdown files).

5. **Filesystem MCP Access**
   * *Type*: Deterministic (Separate Process MCP Server).
   * *Consumers*: programmatic Workflow engine, `Trust & Security Advisor`.
   * *Purpose*: Exposes secure, sandboxed local file storage boundaries. Implemented as a separate, process-isolated daemon communicating over JSON-RPC (stdio) to enforce strict OS-level privilege boundaries.

6. **SQLite MCP Access**
   * *Type*: Deterministic (Separate Process MCP Server).
   * *Consumers*: programmatic Workflow engine, `Growth Strategist`.
   * *Purpose*: Handles database query execution. Implemented as a separate, process-isolated daemon communicating over JSON-RPC (stdio) to enforce strict database access boundaries.

7. **Prompt Injection Detection**
   * *Type*: Hybrid (Regex + LLM safety checks).
   * *Consumers*: `Trust & Security Advisor`.
   * *Purpose*: Screens incoming CSV text columns and outgoing generated text outputs for malicious hijacking instructions.

8. **Tool Permission Validation**
   * *Type*: Deterministic (Python policy validator).
   * *Consumers*: `Trust & Security Advisor`.
   * *Purpose*: Assesses the execution environment to ensure that MCP tools are running within authorized, low-privilege security contexts.

### Removal of Runtime STRIDE Modeling
The proposed runtime "STRIDE Threat Modeling" skill has been removed. Running LLM-based threat audits during a live file upload transaction is an inefficient use of resources and does not block security exploits. Threat modeling remains an offline design-time activity, while live security is handled by deterministic validators and semantic injection scans.

## Consequences

### Consequences (Pros)
* **Code Reusability**: Eliminates duplicate parsing and calculation logic.
* **Accuracy**: Mathematical models are isolated in deterministic Python skills instead of relying on LLM logic.
* **Separation of Concerns**: Agents focus purely on reasoning and synthesis while skills execute tactical routines.
* **Strict Security Isolation**: Exposing database and file boundaries through separate OS processes ensures that a compromise of the main LLM runtime cannot trivially elevate privileges.

### Consequences (Cons)
* **Deployment Complexity**: Requires orchestrating multiple running processes (Streamlit app, Filesystem server, SQLite server) inside our Docker environment using a process manager like `supervisord` or `docker-compose`.
