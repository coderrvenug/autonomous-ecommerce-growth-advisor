# Autonomous E-commerce Growth Advisor

> **Google × Kaggle AI Agents Capstone Project**
> An AI-powered multi-agent system that ingests merchant CSV data and delivers a prioritized Executive Growth Briefing with estimated financial impact per recommendation.

---

## ✅ Implementation Status

| Milestone | Component | Status |
|---|---|---|
| M1 | Repository Scaffold | ✅ Complete |
| M2 | Core Infrastructure (Settings, Logging, Health) | ✅ Complete |
| M3 | Skill Layer (7 reusable skills) | ✅ Complete |
| M4 | Agent Layer (5 ADK agents) | ✅ Complete |
| M4b | Workflow Coordinator (8-node pipeline) | ✅ Complete |
| M5 | MCP Layer (Filesystem + SQLite servers + skills) | ✅ Complete |
| **M6** | **Streamlit Web Application** | ✅ **Complete** |

**Test suite: 487 passing · 89% coverage · 0 failures**

---

## Architecture Overview

The system runs as a **single Streamlit process** (Kaggle MVP per ADR-006) with in-process MCP server instances. The ADK Workflow graph orchestrates **5 specialist agents** sequentially through **8 nodes** with security gates at both inbound and outbound boundaries.

```
User Upload (CSV × 4)
        │
        ▼
[Node 1: 🔒 Inbound Security Gate]  ← TrustSecurityAdvisor
        │
        ▼
[Node 2: 🔧 Data Pre-Aggregation]   ← Deterministic Python
        │
   ┌────┴────────────────────────────┐
   ▼              ▼                  ▼
[Node 3: 🔍 Search] [Node 4: 📦 Inventory] [Node 5: 🎯 Promotion]
        │
        ▼
[Node 6: 🧠 Growth Strategist]       ← Executive Briefing synthesis
        │
        ▼
[Node 7: 🔒 Outbound Security Gate] ← Output injection scan
        │
        ▼
[Node 8: 💾 Persistence]            ← SQLite MCP
        │
        ▼
  Streamlit UI Display
```

See [PROJECT_CONTEXT.md](./PROJECT_CONTEXT.md) for the full architecture and [docs/adr/](./docs/adr/) for all Architecture Decision Records.

---

## Repository Structure

```
growth-advisor/
├── src/
│   ├── models/        # Shared Pydantic data models
│   ├── config/        # ModelProvider & agent configuration registry
│   ├── mcp/           # Sandboxed Filesystem & SQLite MCP servers
│   ├── skills/        # 7 stateless, reusable capability modules
│   ├── agents/        # 5 ADK Agent implementations
│   ├── workflow/      # 8-node deterministic ADK Workflow coordinator
│   └── ui/            # Streamlit web application (3 modules)
│       ├── streamlit_app.py  — Main app entry point
│       ├── session.py        — Session UUID & workspace management
│       └── components.py     — 12 reusable UI component renderers
├── tests/
│   ├── unit/          # 390+ unit tests (skills, agents, MCP, models)
│   ├── integration/   # 35 workflow integration tests
│   ├── security/      # Injection detection & permission validation
│   ├── workflow/      # Agent & coordinator tests
│   └── e2e/           # End-to-end pipeline tests
├── docs/adr/          # 6 Architecture Decision Records
├── Dockerfile         # Single-container deployment
└── supervisord.conf   # Process supervisor configuration
```

---

## Quick Start (Local Development)

### Prerequisites
- **Python 3.11+**
- A valid `GEMINI_API_KEY` from [Google AI Studio](https://aistudio.google.com/)

### Setup

```bash
# 1. Clone the repository
git clone <repo-url>
cd growth-advisor

# 2. Create virtual environment
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Configure environment
cp .env.example .env
# Edit .env — set GEMINI_API_KEY=your-actual-key
```

### Run the Web Application

```bash
streamlit run src/ui/streamlit_app.py
```

Navigate to **http://localhost:8501**

### Generate Sample Data for Testing

```bash
python scripts/generate_mock_data.py --output data/mock --num-products 50
```

---

## Web Application Features

### 📂 File Upload Panel (Sidebar)
- Upload all four CSV datasets via drag-and-drop
- Per-file validation status badges
- Files are staged to session-scoped workspace directories

### 🔬 One-Click AI Analysis
- Launches the full 8-node ADK workflow
- Security gates validate inputs before any LLM call
- Real-time progress tracking via node trace

### ⚙️ Live Pipeline Progress
- 8-node execution trace displayed in real time
- Per-node status, agent name, and duration
- Progress bar from Node 1 → Node 8

### 💡 Recommendation Dashboard
- Cross-domain summary KPI metrics
- Tabbed view: All Opportunities / Search / Inventory / Promotion
- Styled recommendation cards with: title, heuristic, estimated impact, action plan, confidence badge

### 📄 Executive Briefing Viewer
- Full Markdown briefing rendered inline
- One-click Markdown download
- Session metadata: timestamp, total recommendations

### 📊 Execution Metrics
- Total duration, nodes completed, workflow status
- Expandable node trace table with per-node timing

### 📚 Historical Analysis Viewer
- Sidebar history panel listing past runs (newest first)
- Click any run to drill into its briefing and recommendation table
- Powered by SQLiteMCPSkill.get_history()

### 🛡️ Security Status
- Inbound + outbound gate result displayed prominently
- Risk tier and failed checks listed on gate failure

---

## Required CSV Schemas

| File | Required Columns | Accepted Aliases |
|------|------------------|------------------|
| `products.csv` | product_id, name, category, price, cost | (None) |
| `inventory.csv` | product_id, stock_level, reorder_point, lead_time_days, daily_sales_velocity | (None) |
| `search_logs.csv` | query, results_count, clicks, conversions, date | `search_term` -> `query`, `searches` -> `results_count` |
| `promotions.csv` | promo_id, product_id, discount_pct, start_date, end_date, sales_before, sales_during | (None) |

Maximum file size: **5 MB per file**

---

## Running Tests

```bash
# Full test suite with coverage
pytest tests/ --cov=src

# Unit tests only (fast — no LLM calls)
pytest tests/unit/ -v

# Workflow integration tests
pytest tests/integration/ -v

# MCP layer tests (filesystem + SQLite)
pytest tests/unit/test_mcp_filesystem.py tests/unit/test_mcp_sqlite.py -v

# Security tests
pytest tests/unit/test_injection_detection.py tests/unit/test_permission_validation.py -v
```

---

## Code Quality

```bash
# Lint & format check
ruff check .

# Auto-fix formatting
ruff check . --fix

# Strict type checking
mypy .
```

---

## Docker Deployment

```bash
# Build image
docker build -t growth-advisor:latest .

# Run container
docker run -p 8501:8501 \
  -e GEMINI_API_KEY=your-key-here \
  growth-advisor:latest
```

Navigate to **http://localhost:8501**

---

## Kaggle Submission Rubric

| Rubric Criterion | Implementation | Source |
|---|---|---|
| **Google ADK** | 5-agent sequential 8-node workflow graph | [growth_workflow.py](src/workflow/growth_workflow.py) |
| **MCP Integration** | In-process Filesystem + SQLite MCP servers | [src/mcp/](src/mcp/) |
| **Security** | Dual-gate injection scanning + permission validation | [security_agent.py](src/agents/security_agent.py) |
| **Agent Skills** | 7 decoupled, reusable skill modules | [src/skills/](src/skills/) |
| **Streamlit UI** | Full dashboard with upload, progress, cards, briefing | [streamlit_app.py](src/ui/streamlit_app.py) |
| **Persistence** | SQLite history with run metadata and briefings | [sqlite_server.py](src/mcp/sqlite_server.py) |
| **Testing** | 487 passing unit + integration tests | [tests/](tests/) |

---

## Architecture Decision Records

| ADR | Title | Status |
|---|---|---|
| [ADR-001](docs/adr/adr-001-multi-agent-architecture.md) | Multi-Agent Architecture | ✅ Approved |
| [ADR-002](docs/adr/adr-002-agent-skill-hybrid-model.md) | Hybrid Agent + Skill Model | ✅ Approved |
| [ADR-003](docs/adr/adr-003-llm-strategy-model-provider.md) | LLM Strategy & ModelProvider | ✅ Approved |
| [ADR-004](docs/adr/adr-004-sqlite-persistence.md) | SQLite Persistence & Isolation | ✅ Approved |
| [ADR-005](docs/adr/adr-005-first-class-security-workflow.md) | First-Class Security Workflow | ✅ Approved |
| [ADR-006](docs/adr/adr-006-kaggle-mvp-scope-priority.md) | Kaggle MVP Scope & Priorities | ✅ Approved |
