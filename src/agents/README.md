# `src/agents` — First-Class ADK Agent Implementations

The `agents` package contains all five ADK agent implementations. Each agent
owns **business reasoning** for its domain and delegates all technical work
to the reusable `skills` package.

## Agent Roster

| Agent | File | Node | Role | LLM? |
|---|---|---|---|---|
| **TrustSecurityAdvisor** | [`security_agent.py`](./security_agent.py) | 1 (in) + 7 (out) | Dual security gateway | ✅ Escalation |
| **SearchInsightsAdvisor** | [`search_agent.py`](./search_agent.py) | 3 | Search quality analysis | ✅ Via Rec skill |
| **InventoryHealthAdvisor** | [`inventory_agent.py`](./inventory_agent.py) | 4 | Inventory health analysis | ✅ Via Rec skill |
| **PromotionAdvisor** | [`promotion_agent.py`](./promotion_agent.py) | 5 | Promotional ROI analysis | ✅ Via Rec skill |
| **GrowthStrategist** | [`strategist_agent.py`](./strategist_agent.py) | 6 | Synthesis + executive briefing | ✅ Narrative |

> All agents use `gemini-2.5-flash` via `ModelProvider` (ADR-003).

---

## Architecture Rules

Per **ADR-001** and **ADR-002**:

1. **Agents MUST NOT perform KPI arithmetic** — delegate to `kpi_calculation.py`
2. **Agents MUST NOT call `open()` directly** — CSV access goes through `CSVParsingSkill`
3. **Agents MUST NOT call `sqlite3` directly** — DB access through `SQLiteMCPSkill`
4. **`RecommendationGenerationSkill` handles all specialist LLM calls** — agents don't call the LLM for KPI card generation
5. **`GrowthStrategist` makes ONE direct LLM call** — for the executive narrative synthesis

---

## Agent Descriptions

### TrustSecurityAdvisor (Nodes 1 & 7)

The system's security gatekeeper. Runs at both the **inbound boundary** (after upload)
and the **outbound boundary** (before report display/persistence).

```python
# Inbound gate — aborts workflow on failure
assessment = advisor.run_inbound_check(file_paths=state.uploaded_file_paths, session_id=state.session_id)

# Outbound gate — aborts report delivery on injection in generated text
outbound = advisor.run_outbound_check(briefing_markdown=state.executive_briefing.full_markdown)
```

Orchestrates three security skills:
- `CSVParsingSkill` → schema validation
- `InjectionDetectionSkill` → prompt injection scan (keyword + regex + LLM)
- `PermissionValidationSkill` → workspace boundary + privilege checks

Raises `SecurityGateError` (a subclass of `WorkflowAbortError`) on any failure.

---

### SearchInsightsAdvisor (Node 3)

Analyses `search_logs.csv` for catalogue gaps and relevance failures.

```python
cards = advisor.analyse(search_logs_path="/workspace/session/search_logs.csv")
# Returns: list[RecommendationCard] written to state.search_findings
```

Skill delegation:
- `CSVParsingSkill.load_and_validate()` → secure file loading
- `SearchKPIs.find_zero_results_queries()` → catalogue gap detection
- `SearchKPIs.find_low_ctr_queries()` → relevance failure detection
- `RecommendationGenerationSkill.generate(domain="search")` → advisory cards

---

### InventoryHealthAdvisor (Node 4)

Analyses `inventory.csv` + `products.csv` for stockouts, overstock, and supply chain risks.

```python
cards = advisor.analyse(
    inventory_path="/workspace/session/inventory.csv",
    products_path="/workspace/session/products.csv",
)
# Returns: list[RecommendationCard] written to state.inventory_findings
```

Skill delegation:
- `CSVParsingSkill.load_and_validate()` → two-CSV loading
- `InventoryKPIs.find_stockout_items()` → revenue-at-risk identification
- `InventoryKPIs.find_overstock_items()` → excess capital detection
- `RecommendationGenerationSkill.generate(domain="inventory")` → advisory cards

---

### PromotionAdvisor (Node 5)

Analyses `promotions.csv` + `products.csv` for ROI performance across all promotions.

```python
cards = advisor.analyse(
    promotions_path="/workspace/session/promotions.csv",
    products_path="/workspace/session/products.csv",
)
# Returns: list[RecommendationCard] written to state.promotion_findings
```

ROI classification:
- **Scale** — lift ≥ 20% AND margin ≥ 10%
- **Maintain** — adequate performance, neither Scale nor Retire
- **Retire** — lift < 5% OR margin < 0% (selling below cost)

---

### GrowthStrategist (Node 6)

Synthesises all domain findings into the final `ExecutiveBriefing`.

```python
briefing = strategist.synthesise(
    session_id=state.session_id,
    search_findings=state.search_findings,
    inventory_findings=state.inventory_findings,
    promotion_findings=state.promotion_findings,
)
# Returns: ExecutiveBriefing written to state.executive_briefing
```

Pipeline:
1. `ReportFormattingSkill.format_priority_matrix()` — sorted Markdown table (deterministic)
2. `ReportFormattingSkill.format_domain_section()` × 3 — per-domain context blocks
3. `ModelProvider.generate_with_retry(agent_id="growth_strategist")` — executive narrative
4. `ReportFormattingSkill.format_executive_briefing_scaffold()` — full document assembly

Falls back to a structured placeholder narrative if the LLM call fails.

---

## Test Coverage

| Agent | Coverage | Test File |
|---|---|---|
| `strategist_agent.py` | **100%** | `tests/unit/test_strategist_agent.py` |
| `security_agent.py` | **93%** | `tests/unit/test_security_agent.py` |
| `promotion_agent.py` | **91%** | `tests/unit/test_promotion_agent.py` |
| `search_agent.py` | **90%** | `tests/unit/test_search_agent.py` |
| `inventory_agent.py` | **87%** | `tests/unit/test_inventory_agent.py` |

Run agent tests only:
```bash
python -m pytest tests/unit/test_security_agent.py tests/unit/test_search_agent.py \
  tests/unit/test_inventory_agent.py tests/unit/test_promotion_agent.py \
  tests/unit/test_strategist_agent.py -v
```
