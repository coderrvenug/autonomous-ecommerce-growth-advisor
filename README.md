# Autonomous E-commerce Growth Advisor

> **Google × Kaggle AI Agents Capstone — Agents for Business Track**
> Team: AgentForge

An autonomous multi-agent system that ingests merchant data and delivers a
prioritised Executive Growth Briefing — identifying revenue opportunities
across search, inventory, and promotions with estimated financial impact
per recommendation, all secured by dual-gate AI safety controls.

---

## The Problem

E-commerce revenue leaks from three parallel sources that are rarely
correlated in real time:

- **Inventory**: stockouts silently lose sales while overstock locks up
  working capital and accrues daily holding cost.
- **Search**: high-intent queries return zero results or low-CTR listings —
  customers arrive ready to buy and leave empty-handed.
- **Promotions**: discount campaigns run without systematic ROI evaluation,
  eroding margin without measurable lift.

These three data sources live in separate tools, owned by separate teams,
reviewed on separate cadences. A growth manager reconciling them manually
spends hours to produce insights that are already stale. Worse, a single LLM
asked to do all three simultaneously suffers from context contamination —
the math is wrong, the priorities are mixed, and there is no trust boundary
before a flawed recommendation reaches a live campaign.

---

## Why Agents — Not Just a Prompt

This is not a single-prompt problem. It decomposes naturally into five
distinct reasoning tasks, each with different data, different domain logic,
and a different definition of "correct":

| Task | Why a separate agent |
|---|---|
| Security validation | Must run before any LLM sees user data — deterministic, not probabilistic |
| Search analysis | Different data (query logs, CTR), different reasoning (intent gaps) |
| Inventory analysis | Different data (stock levels), different logic (holding cost, velocity) |
| Promotion analysis | Different data (campaign results), different reasoning (lift vs margin) |
| Strategic synthesis | Must not generate new data — only prioritise across the other four outputs |

A single agent collapses these boundaries. A multi-agent system with a
deterministic orchestrator preserves them — and makes it possible to insert
a real security gate between user input and any LLM call.

---

## Architecture

```mermaid
flowchart TD
    A([User uploads 4 CSV files]) --> B

    subgraph workflow ["8-Node ADK Workflow — deterministic orchestration"]
        B["Node 1 🔒 Inbound Security Gate\nTrust & Security Advisor\nCSV validation · injection scan · permission audit"]
        B -->|PASS| C
        B -->|FAIL| Z1([Abort — security rejection shown to user])

        C["Node 2 🔧 Data Pre-Aggregation\nDeterministic Python + Pandas\nKPI calculation · schema normalisation"]

        subgraph parallel ["Parallel specialist analysis"]
            D["Node 3 🔍 Search Insights Advisor\nZero-result queries · low CTR\nRevenue opportunity per query"]
            E["Node 4 📦 Inventory Health Advisor\nStockout alerts · overstock cost\nDaily revenue impact per SKU"]
            F["Node 5 🎯 Promotion Advisor\nLift vs margin analysis\nROI classification per campaign"]
        end

        C --> D & E & F

        D & E & F --> G

        G["Node 6 🧠 Growth Strategist\nCross-domain synthesis\nImpact × Complexity prioritisation\nExecutive briefing generation"]

        G --> H

        H["Node 7 🔒 Outbound Security Gate\nTrust & Security Advisor\nOutput injection scan · data leakage check"]
        H -->|PASS| I
        H -->|FAIL| Z2([Abort — outbound rejection shown to user])

        I["Node 8 💾 SQLite MCP Persistence\nRun metadata · recommendations\nMarkdown briefing · history log"]
    end

    I --> J([Streamlit Dashboard\nKPI cards · ranked actions · domain charts\nExecutive briefing · download])
```

### Design Principles

- **Deterministic orchestration**: the workflow coordinator is pure Python —
  no LLM decides which agent runs next, eliminating non-deterministic routing.
- **Security as a first-class citizen**: the Trust & Security Advisor runs at
  both the inbound boundary (before any LLM sees user data) and the outbound
  boundary (before any output reaches the UI or database), per ADR-005.
- **Math never touches an LLM**: all KPI calculations (CTR, days cover,
  holding cost, promo lift) run in deterministic Pandas/Python skills —
  agents reason over pre-computed numbers, not raw CSVs, per ADR-002.
- **Process isolation for data access**: Filesystem and SQLite operations
  route through MCP server instances, enforcing OS-level privilege boundaries
  between the LLM runtime and persistent storage, per ADR-002 and ADR-004.

---

## Course Concepts Demonstrated

| Kaggle Rubric Criterion | Implementation | Where to look |
|---|---|---|
| **Agent / Multi-agent system (ADK)** | 5 first-class `LlmAgent` instances orchestrated by a programmatic 8-node `ADKWorkflow` graph | `src/agents/` · `src/workflow/growth_workflow.py` |
| **MCP Server** | In-process Filesystem MCP + SQLite MCP servers exposing sandboxed file and database operations over JSON-RPC stdio | `src/mcp/filesystem_server.py` · `src/mcp/sqlite_server.py` |
| **Security features** | Dual-gate architecture: inbound CSV injection scan + permission validation, outbound output injection scan; STRIDE threat modelling at design time | `src/agents/security_agent.py` · `src/skills/injection_detection.py` · `src/skills/permission_validation.py` |
| **Agent skills** | 7 decoupled, stateless skill modules consumed by multiple agents — CSV parsing, KPI calculation, recommendation generation, report formatting, injection detection, permission validation, MCP access | `src/skills/` |
| **Deployability** | Single-container Docker deployment with Supervisord process management and health checks | `Dockerfile` · `supervisord.conf` |

---

## The Five Agents

### 1. Trust & Security Advisor
Runs at nodes 1 and 7. Calls three deterministic skills:
- **CSV Parsing Skill**: schema validation, formula-injection stripping (`=`, `@`, `+`, `-` prefixes per OWASP CSV injection guidance), file size enforcement (5 MB hard limit).
- **Prompt Injection Detection Skill**: regex + semantic pattern matching across all free-text CSV columns and generated outputs.
- **Permission Validation Skill**: confirms the execution environment is running with low-privilege file access, workspace is writable, no path-traversal possible.

If either gate returns `FAIL`, the workflow aborts immediately. No LLM has seen user data in the inbound failure case.

### 2. Search Insights Advisor
Reads pre-aggregated search KPIs from Node 2. Identifies three issue types with revenue opportunity estimates:
- `ZERO_RESULTS`: queries with clear purchase intent returning no products.
- `LOW_CTR`: high-impression queries with below-benchmark click rates.
- `TRENDING_GAP`: rapidly growing queries with no promoted product.

### 3. Inventory Health Advisor
Reads inventory KPIs from Node 2. Classifies each SKU and computes daily revenue impact:
- `STOCKOUT`: stock ≤ reorder point — daily loss = (weekly velocity ÷ 7) × price.
- `OVERSTOCK`: days cover > 90 — holding cost = stock × price × 0.05% per day.
- `SLOW_MOVER`: weekly velocity declined > 25% week-on-week.

### 4. Promotion Advisor
Reads promotion KPIs from Node 2. Classifies each campaign:
- `POSITIVE`: sales lift > 20% — recommend scaling.
- `NEGATIVE`: lift < 0% — recommend stopping.
- `NEUTRAL`: flags for review; margin impact calculated for each.

### 5. Growth Strategist
Receives structured JSON findings from all three specialist advisors. Applies an Impact × Complexity prioritisation matrix to produce a ranked action list and a 2–3 sentence executive summary. Never generates new data — synthesis only.

---

## The 7 Skills

| Skill | Type | Consumers |
|---|---|---|
| CSV Parsing | Deterministic (Pandas) | Security Advisor |
| KPI Calculation | Deterministic (Python) | Search, Inventory, Promotion Advisors · Strategist |
| Recommendation Generation | LLM-powered | Search, Inventory, Promotion Advisors |
| Report Formatting | Deterministic (Markdown) | Growth Strategist · Security Advisor |
| Prompt Injection Detection | Hybrid (Regex + semantic) | Security Advisor |
| Tool Permission Validation | Deterministic (Python) | Security Advisor |
| SQLite MCP Access | Deterministic (MCP) | Workflow coordinator · Growth Strategist |

Skills are stateless, unit-tested independently, and shared across agents
without duplication — per ADR-002.

---

## Repository Structure

```
growth-advisor/
├── src/
│   ├── models/         Shared Pydantic data models
│   ├── config/         ModelProvider & agent configuration registry
│   ├── mcp/            Sandboxed Filesystem & SQLite MCP servers
│   ├── skills/         7 stateless, reusable capability modules
│   ├── agents/         5 ADK Agent implementations
│   ├── workflow/        8-node deterministic ADK Workflow coordinator
│   └── ui/             Streamlit web application
│       ├── streamlit_app.py    Main app entry point
│       ├── session.py          Session UUID & workspace management
│       └── components.py       Reusable UI component renderers
├── tests/
│   ├── unit/           390+ unit tests (skills, agents, MCP, models)
│   ├── integration/    35 workflow integration tests
│   ├── security/       Injection detection & permission validation
│   └── e2e/            End-to-end pipeline tests
├── docs/adr/           6 Architecture Decision Records
├── data/mock/          Sample CSV datasets for demo
├── Dockerfile          Single-container deployment
└── supervisord.conf    Process supervisor configuration
```

---

## Prerequisites

- Python 3.11+
- A `GEMINI_API_KEY` from [Google AI Studio](https://aistudio.google.com/app/apikey)
- Docker (for containerised deployment only)

---

## Local Setup
# Option 1 (Recommended): Using uv ⚡

### Clone the repository

```bash
git clone <repository-url>
cd growth-advisor
```

### Create a virtual environment

```bash
uv venv
```

### Activate the environment

**Windows**

```bash
.venv\Scripts\activate
```

**macOS/Linux**

```bash
source .venv/bin/activate
```

### Install dependencies

```bash
uv sync
```

### Configure environment

Create a `.env` file:
cp .env.example .env
# Open .env and set: GEMINI_API_KEY=your-actual-key-here

```text
GEMINI_API_KEY=your_api_key_here
```

### Start the application

```bash
uv run streamlit run src/ui/streamlit_app.py
```

Open:

```
http://localhost:8501
```

---

# Option 2: Using pip
```bash
# 1. Clone the repository
git clone <repo-url>
cd growth-advisor

# 2. Create and activate virtual environment
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Configure environment — never commit the real .env file
cp .env.example .env
# Open .env and set: GEMINI_API_KEY=your-actual-key-here

# 5. Run the web application
streamlit run src/ui/streamlit_app.py
```

Navigate to **http://localhost:8501**

---

## Running the Demo

The fastest way to see the full pipeline is to use the included mock data:

```bash
# The mock files are already in data/mock/
ls data/mock/
# products.csv   inventory.csv   search_logs.csv   promotions.csv
```

1. Open **http://localhost:8501**
2. Upload all four files from `data/mock/` using the file upload panel
3. Click **Run analysis**
4. Watch the 8-node pipeline execute in real time via the agent trace panel
5. Review the Executive Growth Briefing, ranked action table, and domain charts

**What the demo scenario demonstrates:**
- The Inventory Advisor flags overstock on a specific SKU with daily holding cost
- The Search Advisor identifies zero-result queries representing missed revenue
- The Promotion Advisor classifies one campaign as negative ROI and recommends stopping it
- The Growth Strategist cross-references all three and surfaces the highest-impact action
- The security gate runs visibly at both inbound and outbound boundaries

---

## Required CSV Schemas

| File | Required Columns |
|---|---|
| `products.csv` | `product_id`, `name`, `category`, `price`, `cost` |
| `inventory.csv` | `product_id`, `stock_level`, `reorder_point`, `lead_time_days`, `daily_sales_velocity` |
| `search_logs.csv` | `query`, `results_count`, `clicks`, `conversions`, `date` |
| `promotions.csv` | `promo_id`, `product_id`, `discount_pct`, `start_date`, `end_date`, `sales_before`, `sales_during` |

Maximum file size: **5 MB per file**. Column aliases are supported —
see `src/skills/csv_parsing.py` for the full alias map.

---

## Docker Deployment

```bash
# Build
docker build -t growth-advisor:latest .

# Run
docker run -p 8501:8501 \
  -e GEMINI_API_KEY=your-key-here \
  growth-advisor:latest
```

Navigate to **http://localhost:8501**

The container runs Streamlit, the Filesystem MCP server, and the SQLite MCP
server under Supervisord. All three processes start automatically on
`docker run`. Health check is configured at `/_stcore/health`.

---

## Running Tests

```bash
# Full suite with coverage report
pytest tests/ --cov=src --cov-report=term-missing

# Unit tests only — no LLM calls, fast
pytest tests/unit/ -v

# Security tests
pytest tests/security/ -v

# Integration tests — requires GEMINI_API_KEY
pytest tests/integration/ -v
```

**Current status: 487 passing · 89% coverage · 0 failures**

---

## Code Quality

```bash
ruff check .          # Lint
ruff check . --fix    # Auto-fix formatting
mypy .                # Strict type checking
```

---

## Architecture Decision Records

| ADR | Decision | Status |
|---|---|---|
| [ADR-001](docs/adr/adr-001-multi-agent-architecture.md) | 5-agent sequential pipeline; programmatic coordinator; parallel-ready specialist design | Approved |
| [ADR-002](docs/adr/adr-002-agent-skill-hybrid-model.md) | Hybrid Agent + Skill model; MCP servers as process-isolated data boundaries | Approved |
| [ADR-003](docs/adr/adr-003-llm-strategy-model-provider.md) | Standardise on `gemini-2.5-flash`; `ModelProvider` abstraction for future upgrades | Approved |
| [ADR-004](docs/adr/adr-004-sqlite-persistence.md) | SQLite with WAL mode; agents access DB only via MCP skill contracts | Approved |
| [ADR-005](docs/adr/adr-005-first-class-security-workflow.md) | Security as first-class workflow citizen; dual-gate architecture; STRIDE at design time | Approved |
| [ADR-006](docs/adr/adr-006-kaggle-mvp-scope-priority.md) | Single-user local Streamlit MVP; focus on agent quality over platform features | Approved |

---

## Kaggle Submission Rubric Self-Assessment

| Category | Criterion | Points | Evidence |
|---|---|---|---|
| **Pitch** | Core concept & value | 10 | Clear business problem, measurable revenue impact, agents justified by architecture |
| **Pitch** | YouTube video | 10 | Demo covers all 5 beats: problem → why agents → architecture → live demo → build |
| **Pitch** | Writeup | 10 | This README + Kaggle Writeup narrative |
| **Implementation** | Technical implementation | 50 | 5 ADK agents · 8-node workflow · 7 skills · dual security gate · Plotly charts |
| **Implementation** | Documentation | 20 | README · 6 ADRs · inline code comments · setup guide · test coverage |

---

## Known Limitations

- **Sequential LLM execution**: specialist agents run sequentially in the MVP
  (ADR-001). The workflow graph is structured to support parallel execution
  with a single configuration change — no agent code changes required.
- **Single-user session**: the MVP targets a single local user (ADR-006).
  Multi-tenancy would require authentication and session isolation layers.
- **Mock data only**: the demo uses synthetic CSV data. Live integration with
  Shopify, WooCommerce, or an inventory management API is outside MVP scope.
- **LLM non-determinism**: agent outputs vary between runs on identical inputs.
  All numeric calculations are isolated in deterministic skills to minimise
  variance in the financial estimates.

---

## ⚠️ Security Notice

This repository does not contain any API keys, passwords, or credentials.
The `.env` file is listed in `.gitignore` and must never be committed.
All sensitive configuration is loaded from environment variables at runtime.

---

*Built for the Google × Kaggle AI Agents: Intensive Vibe Coding Capstone — July 2026*