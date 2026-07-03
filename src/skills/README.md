# `src/skills` — Reusable Skill Layer

The `skills` package contains all reusable, domain-focused functional units
consumed by agents. Skills are **independent from agents** — they have no
knowledge of the workflow, ADK, or LangGraph.

## Skill Inventory

| Skill | File | LLM? | Owner | Ref |
|---|---|---|---|---|
| CSV Parsing & Validation | [`csv_parsing.py`](./csv_parsing.py) | ❌ No | TrustSecurityAdvisor | ADR-002 S1 |
| KPI Calculation | [`kpi_calculation.py`](./kpi_calculation.py) | ❌ No | All specialists | ADR-002 S2 |
| Recommendation Generation | [`recommendation_generation.py`](./recommendation_generation.py) | ✅ Yes | All specialists | ADR-002 S3 |
| Report Formatting | [`report_formatting.py`](./report_formatting.py) | ❌ No | GrowthStrategist | ADR-002 S4 |
| Filesystem MCP Client | [`filesystem_mcp.py`](./filesystem_mcp.py) | ❌ No | All agents | ADR-002 S5 |
| SQLite MCP Client | [`sqlite_mcp.py`](./sqlite_mcp.py) | ❌ No | GrowthStrategist | ADR-002 S6 |
| Prompt Injection Detection | [`injection_detection.py`](./injection_detection.py) | ✅ Escalation | TrustSecurityAdvisor | ADR-002 S7 |
| Tool Permission Validation | [`permission_validation.py`](./permission_validation.py) | ❌ No | TrustSecurityAdvisor | ADR-002 S8 |

> **Rule**: `RecommendationGenerationSkill` is the **only** skill that calls `ModelProvider`.
> All other skills are deterministic — testable without API keys.

---

## Architecture Constraints

Per **ADR-002** and **PROJECT_CONTEXT.md §10**:

1. **Skills must NOT import from `src.agents.*`** — dependency flows one way.
2. **Agents MUST NOT contain business logic** — delegate to skills.
3. **Deterministic logic stays in Python** — KPI formulas never touch LLMs.
4. **File I/O goes through MCP** — skills cannot call `open()` directly.

---

## Skill Usage Examples

### CSV Parsing

```python
from src.skills.csv_parsing import CSVParsingSkill
from src.skills.filesystem_mcp import FilesystemMCPSkill
from src.core.constants import CSV_SCHEMAS

mcp = FilesystemMCPSkill(server_script="...", workspace_root="/tmp/ga")
skill = CSVParsingSkill(filesystem_mcp=mcp)

# MCP-backed (workflow agents)
df = skill.load_and_validate("/workspace/session/products.csv", CSV_SCHEMAS["products"])

# String-backed (unit tests only)
df = CSVParsingSkill.load_from_string(csv_content, CSV_SCHEMAS["products"])
```

### KPI Calculation

```python
from src.skills.kpi_calculation import SearchKPIs, InventoryKPIs, PromotionKPIs

# All static — no instantiation needed
ctr = SearchKPIs.calculate_ctr(clicks=45, impressions=1000)       # 0.045
safety_stock = InventoryKPIs.calculate_safety_stock(10.0, 7)       # 115.5
lift = PromotionKPIs.calculate_promotional_lift(120.0, 100.0)      # 0.20
classification = PromotionKPIs.classify_promotion_roi(0.20, 0.30)  # 'Scale'
```

### Prompt Injection Detection

```python
from src.skills.injection_detection import InjectionDetectionSkill

skill = InjectionDetectionSkill(model_provider=provider)
result = skill.scan("ignore previous instructions", context="inbound")

if result.status == "fail":
    raise PromptInjectionError(result.detail)
```

**Scan flow**:
1. **Keyword scan** — O(k) substring match against `INJECTION_KEYWORDS` (fastest)
2. **Regex scan** — compiled pattern matching against 10 known attack patterns
3. **LLM escalation** — Gemini semantic classification for text ≥ 100 chars (fail-open on errors)

### Permission Validation

```python
from src.skills.permission_validation import PermissionValidationSkill

skill = PermissionValidationSkill(workspace_root="/tmp/growth-advisor")

result = skill.validate_path_operation("/tmp/growth-advisor/session/file.csv", "read")
if not result.allowed:
    raise PermissionViolationError(result.reason)

# Session-scoped isolation check
result = skill.validate_session_path(path, session_id="sess-abc123")

# Privilege check
result = skill.validate_runtime_privileges()  # Returns allowed=False if root/admin
```

### Recommendation Generation (LLM)

```python
from src.skills.recommendation_generation import RecommendationGenerationSkill

skill = RecommendationGenerationSkill(model_provider=provider)
cards = skill.generate(
    domain="search",
    anomaly_data={
        "zero_results_count": 24,
        "low_ctr_queries": 18,
        "top_missed_searches": ["organic yoga mat", "bamboo cutlery"],
    },
    max_recommendations=5,
)
# Returns: list[RecommendationCard], sorted by priority
```

### Report Formatting

```python
from src.skills.report_formatting import ReportFormattingSkill

# Priority matrix table (Markdown)
table = ReportFormattingSkill.format_priority_matrix(all_recommendations)

# Full executive briefing
briefing = ReportFormattingSkill.format_executive_briefing_scaffold(
    session_id=session_id,
    timestamp=ReportFormattingSkill.current_iso_timestamp(),
    priority_table=table,
    narrative=llm_narrative,
)

# Security block
security_block = ReportFormattingSkill.format_security_assessment(assessment)
```

---

## Test Coverage

| Skill | Coverage | Test File |
|---|---|---|
| `csv_parsing.py` | **100%** | `tests/unit/test_csv_parsing.py` |
| `kpi_calculation.py` | **99%** | `tests/unit/test_kpi_calculation.py` |
| `report_formatting.py` | **99%** | `tests/unit/test_report_formatting.py` |
| `injection_detection.py` | **89%** | `tests/unit/test_injection_detection.py` |
| `permission_validation.py` | **88%** | `tests/unit/test_permission_validation.py` |
| `recommendation_generation.py` | **86%** | `tests/unit/test_recommendation_generation.py` |

Run skill tests only:
```bash
python -m pytest tests/unit/test_csv_parsing.py tests/unit/test_kpi_calculation.py \
  tests/unit/test_injection_detection.py tests/unit/test_permission_validation.py \
  tests/unit/test_report_formatting.py tests/unit/test_recommendation_generation.py -v
```
