# `src/mcp` — Process-Isolated MCP Server Daemons

The `mcp` package contains two standalone server implementations that expose
sandboxed I/O operations via the **Model Context Protocol (MCP)**.

Per **ADR-006** (Kaggle MVP), both servers run **in-process** rather than as
subprocess stdio daemons. The API contract is identical to what a full MCP
subprocess would expose — upgrading to subprocess mode requires only swapping
the skill constructors.

> [!IMPORTANT]
> Agents and skills **MUST NOT** import `sqlite3` or call `open()` directly.
> All I/O routes through these server classes via the `src/skills/` client wrappers.

---

## Architecture

```
Agent code
    │
    ▼
FilesystemMCPSkill     SQLiteMCPSkill       (src/skills/)
    │                       │
    ▼                       ▼
FilesystemMCPServer    SQLiteMCPServer      (src/mcp/)   ← THIS PACKAGE
    │                       │
    ▼                       ▼
OS filesystem           sqlite3 library
```

---

## Servers

### [`filesystem_server.py`](./filesystem_server.py) — FilesystemMCPServer

Sandboxed file operations using `os.path.realpath()` boundary enforcement.

**Security model:**
- Every path is resolved with `os.path.realpath()` before use
- `../` traversal sequences are neutralised by realpath
- Any path outside `workspace_root` raises `PermissionViolationError`
- File reads are capped at `CSV_MAX_FILE_SIZE_BYTES` (5 MB)
- Write operations create parent dirs only within the workspace boundary

**Tools:**

| Method | Input | Output | Raises |
|---|---|---|---|
| `read_file(path)` | File path | UTF-8 string | `PermissionViolationError`, `FileNotFoundError`, `MCPConnectionError` |
| `write_file(path, content)` | Path + string | `True` | `PermissionViolationError`, `MCPConnectionError` |
| `list_dir(path)` | Directory path | `list[str]` filenames | `PermissionViolationError`, `FileNotFoundError` |
| `ensure_session_dir(session_id)` | Session UUID | Session dir path | `PermissionViolationError`, `MCPConnectionError` |

---

### [`sqlite_server.py`](./sqlite_server.py) — SQLiteMCPServer

SQLite persistence with WAL mode and parameterized queries.

**Schema:**

```sql
CREATE TABLE analysis_runs (
    id               TEXT PRIMARY KEY,       -- UUID4
    session_id       TEXT NOT NULL,
    timestamp        TEXT NOT NULL,          -- ISO 8601 UTC
    status           TEXT NOT NULL,          -- 'success'|'failed'|'aborted'
    duration_seconds REAL,
    safety_status    TEXT                    -- 'pass'|'fail'
);

CREATE TABLE recommendations (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id           TEXT REFERENCES analysis_runs(id),
    domain           TEXT NOT NULL,          -- 'search'|'inventory'|'promotion'
    priority         INTEGER NOT NULL,
    opportunity_json TEXT NOT NULL           -- JSON-serialized RecommendationCard
);

CREATE TABLE executive_briefings (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id           TEXT REFERENCES analysis_runs(id),
    markdown_text    TEXT NOT NULL
);
```

**Tools:**

| Method | Returns | Description |
|---|---|---|
| `save_run(session_id, status, duration_seconds, safety_status)` | `run_id: str` | Insert new analysis run |
| `save_recommendations(run_id, domain, priority, opportunity_json)` | `True` | Insert recommendation card |
| `save_briefing(run_id, markdown_text)` | `True` | Insert executive briefing |
| `get_history(limit=10)` | `str` (JSON) | Most recent runs, newest first |
| `get_run_with_briefing(run_id)` | `dict \| None` | Run + briefing for Streamlit panel |
| `get_recommendations_for_run(run_id)` | `list[dict]` | All cards ordered by priority |

**Security:**
- All queries use parameterized `?` placeholders — zero raw SQL interpolation
- Raw CSV data is **never** persisted (ADR-004 §Decision 2)
- WAL journal mode prevents reader/writer blocking
- 5-second busy timeout prevents immediate `SQLITE_BUSY` errors

---

## What Is NOT Persisted

Per **ADR-004 §Decision 2**, the following are explicitly excluded:

- ❌ `products.csv` raw content
- ❌ `inventory.csv` raw content
- ❌ `search_logs.csv` raw content
- ❌ `promotions.csv` raw content
- ❌ Any user-uploaded binary data

---

## Kaggle MVP Note (ADR-006)

For the Kaggle MVP, both servers are used **in-process** via the skill layer.
The client skills (`FilesystemMCPSkill`, `SQLiteMCPSkill`) accept the server
object as a dependency injection parameter, making it trivial to swap to a
subprocess implementation in production without changing any agent code.

Future subprocess deployment:
```bash
# Filesystem MCP server
WORKSPACE_DIR=/tmp/growth-advisor python -m src.mcp.filesystem_server

# SQLite MCP server
SQLITE_DB_PATH=/tmp/growth-advisor/advisor.db python -m src.mcp.sqlite_server
```

---

## Test Coverage

| File | Tests | Coverage |
|---|---|---|
| `filesystem_server.py` | `tests/unit/test_mcp_filesystem.py` | 92% |
| `sqlite_server.py` | `tests/unit/test_mcp_sqlite.py` | 90% |

Run MCP tests:
```bash
python -m pytest tests/unit/test_mcp_filesystem.py tests/unit/test_mcp_sqlite.py -v
```
