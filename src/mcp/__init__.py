"""
src.mcp — Process-Isolated MCP Server Daemons
===============================================
Contains the two standalone MCP server scripts that run as separate OS processes.
These are NOT imported by business agents directly — agents communicate with them
only through the client-side skill wrappers in src.skills.

CRITICAL CONSTRAINT: Agents and skills MUST NOT import sqlite3 or call open()
directly. All I/O must route through these MCP daemons via the skill layer.

Ref: PROJECT_CONTEXT.md §6 MCP Usage
     ADR-002 (Skills 5 & 6 — process-isolated MCP Access)
     IMPLEMENTATION_PLAN.md §6 MCP Implementation Plan
"""
