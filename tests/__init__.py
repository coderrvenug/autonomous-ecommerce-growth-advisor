"""
tests — Growth Advisor Test Suite Root
========================================
All tests live under this package, organised into five sub-packages:

  unit/        — Fast, isolated unit tests (no I/O, no LLM calls)
  integration/ — MCP server & database integration tests
  security/    — Injection detection & permission validation tests
  workflow/    — Agent and workflow graph tests
  e2e/         — End-to-end pipeline smoke tests

Run the full suite:
    pytest tests/ --cov=src

Run only fast unit tests (CI / pre-commit):
    pytest tests/unit/ -v

Ref: PROJECT_CONTEXT.md §11 Definition of Done
"""
