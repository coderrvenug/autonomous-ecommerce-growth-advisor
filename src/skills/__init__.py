"""
src.skills — Reusable Stateless Capability Modules
====================================================
Skills are stateless, independently testable capability providers consumed by
ADK Agents. They must NEVER contain business reasoning — that belongs to agents.

Skill inventory (Ref: PROJECT_CONTEXT.md §4 Skill Matrix | ADR-002):
  csv_parsing           — Load, validate, formula-strip CSV files
  kpi_calculation       — Deterministic e-commerce math (CTR, safety stock, lift)
  injection_detection   — Hybrid regex+LLM prompt injection scanner
  permission_validation — Runtime sandbox permission auditor
  recommendation_generation — LLM-powered advisory card generator
  report_formatting     — Deterministic Markdown template assembler
  filesystem_mcp        — Client-side Filesystem MCP skill wrapper
  sqlite_mcp            — Client-side SQLite MCP skill wrapper
"""
