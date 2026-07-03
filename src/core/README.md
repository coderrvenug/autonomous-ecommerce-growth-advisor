# `src/core` — Core Infrastructure Layer

The `core` package provides the foundational cross-cutting concerns that every other layer depends on. It has **zero internal imports from other `src.*` sub-packages** — it sits at the bottom of the dependency DAG.

## Modules

| Module | Purpose | Key exports |
|---|---|---|
| [`settings.py`](./settings.py) | Pydantic Settings — env var loading & validation | `Settings`, `get_settings()` |
| [`constants.py`](./constants.py) | Compile-time constants — no magic strings anywhere | `CSV_SCHEMAS`, `DEFAULT_MODEL_ID`, etc. |
| [`exceptions.py`](./exceptions.py) | Typed exception hierarchy | `GrowthAdvisorError` and 8 subclasses |
| [`types.py`](./types.py) | Domain-specific type aliases | `SessionId`, `AgentId`, `DomainName`, etc. |
| [`logging.py`](./logging.py) | Structured logging + `RunContext` manager | `configure_logging()`, `RunContext` |
| [`health.py`](./health.py) | Component health checks & startup report | `check_system_health()`, `HealthCheckResult` |
| [`startup.py`](./startup.py) | Application bootstrap orchestration | `bootstrap_application()`, `ApplicationContainer` |

---

## Settings

```python
from src.core.settings import get_settings

settings = get_settings()           # Singleton, validated at first call
print(settings.workspace_dir)       # /tmp/growth-advisor
print(settings.max_csv_size_bytes)  # 5242880 (5 MB)
print(settings.parsed_model_overrides)  # {}
```

**Required environment variables:**

| Variable | Default | Description |
|---|---|---|
| `GEMINI_API_KEY` | **required** | Gemini API key |
| `WORKSPACE_DIR` | `/tmp/growth-advisor` | CSV upload sandbox root |
| `SQLITE_DB_PATH` | `<WORKSPACE_DIR>/advisor.db` | SQLite database file path |
| `LOG_LEVEL` | `INFO` | Python logging level |
| `LOG_FORMAT` | `text` | `text` or `json` |
| `MAX_CSV_SIZE_MB` | `5` | Upload file size limit (MB) |
| `AGENT_MODEL_OVERRIDES` | `{}` | JSON overrides for agent models |
| `ENV` | `development` | `development` or `production` |

---

## Exception Hierarchy

```
GrowthAdvisorError                  ← catch this to handle any app error
├── ConfigurationError              ← bad env vars or settings
├── SecurityViolationError          ← base for all security failures
│   ├── PromptInjectionError        ← injection in CSV text or output
│   ├── CSVInjectionError           ← formula characters (=, @, +, -)
│   └── PermissionViolationError    ← path outside sandbox (critical)
├── CSVSchemaError                  ← missing columns or oversized file
├── ModelProviderError              ← LLM call failure
├── MCPConnectionError              ← MCP daemon unreachable
├── PersistenceError                ← SQLite I/O failure
└── WorkflowAbortError              ← workflow halted by a security gate
```

---

## Structured Logging

```python
from src.core.logging import configure_logging, RunContext, get_logger

# At startup
configure_logging(level="INFO", fmt="text")

# In application code
logger = get_logger(__name__)

with RunContext(run_id="abc123", agent_id="search_insights", node="3"):
    logger.info("Analysis started")
    # Log record automatically includes: run_id, session_id, agent_id, node
```

**MCP servers use `configure_mcp_logging()` — all output goes to stderr, never stdout.**

---

## Health Checks

```python
from src.core.health import check_system_health

report = check_system_health(
    workspace_dir="/tmp/growth-advisor",
    db_path="/tmp/growth-advisor/advisor.db",
    api_key=settings.gemini_api_key,
)
print(report.overall_status)   # 'healthy', 'degraded', or 'unhealthy'
print(report.failed_components)  # e.g. ['sqlite_database']
```

---

## Application Bootstrap

```python
from src.core.startup import bootstrap_application

container = bootstrap_application()
# container.settings       — validated Settings
# container.health_report  — startup health check results
# container.model_provider — configured ModelProvider
```

---

## Design Principles

1. **Fail fast**: Settings validation raises at construction time — bad config is caught before any processing starts.
2. **No hidden global state**: `get_settings()` uses `lru_cache` transparently. Clear it in tests with `get_settings.cache_clear()`.
3. **MCP stdio safety**: `configure_mcp_logging()` always routes to `stderr` — `stdout` stays clean for JSON-RPC payloads.
4. **Typed throughout**: Every public function is fully typed. Run `mypy . --strict` to verify.
