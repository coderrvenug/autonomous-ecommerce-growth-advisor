# ADR-004: SQLite Persistence and Database Isolation

## Status
Approved

## Context
The Autonomous E-commerce Growth Advisor needs to preserve historical analysis runs, executive reports, recommendations, and execution metrics (like execution time, safety checks status, and tokens consumed). However, we must not persist raw uploaded CSV datasets, both to conserve disk space and to prevent unauthorized data exposure.
To align with our clean architecture principles, database operations must be isolated so that the persistence layer can be swapped out later (e.g., to PostgreSQL or Google Cloud SQL) without changing the agent implementations themselves.

## Decision
We will execute the following persistence design:

1. **Use SQLite**: A local, single-file SQLite database will store session data and analysis history.
2. **Persistence Scope**:
   * **Persisted**: Analysis run ID, timestamp, status (Success/Failure), execution metadata (execution duration, safety audit results), prioritized recommendations list (JSON format), and generated Markdown executive summaries.
   * **NOT Persisted**: Raw contents of `products.csv`, `inventory.csv`, `search_logs.csv`, or `promotions.csv`.
3. **Database Access via SQLite MCP Skill**: Agents and the workflow controller will read/write to the database *only* by invoking the SQLite MCP Skill. This skill defines high-level data contracts (e.g. `save_analysis_run`, `get_analysis_history`) rather than exposing raw, unstructured SQL execution to the business agents.
4. **Driver Decoupling**: If the database provider changes, we only need to rewrite the underlying implementation of the SQLite MCP Skill tool, leaving agent code completely untouched.

## Consequences

### Consequences (Pros)
* **Lightweight and Portable**: No separate database server installation is required, making the app highly deployable within Docker.
* **Audit Trail**: Provides a visible history of advisor insights for Growth Managers.
* **Clean Decoupling**: Agents remain database-agnostic.

### Consequences (Cons)
* **Concurrent Write Limitations**: SQLite does not handle high-volume concurrent writes well, though this is negligible for a single-user local MVP.
* **Data Serialization**: Storing structured recommendation lists as JSON text in SQLite columns requires serialization/deserialization helper logic.
