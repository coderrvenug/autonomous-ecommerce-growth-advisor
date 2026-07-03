# ADR-006: Kaggle MVP Scope and Implementation Priorities

## Status
Approved

## Context
A major risk for Kaggle and capstone projects is scope creep. Attempting to build a production-grade enterprise platform (with user authentication, background queue workers, Shopify API sync, full dashboard charts, and real-time database clusters) increases execution complexity. It increases risk of missing deadlines and makes it harder to review the core agentic behaviors. 
The judges prioritize clean agentic architectures, clear separation of concerns, demonstrable agent collaboration, and robust security guidelines.

## Decision
We will prioritize architectural clarity and agent collaboration over platform features.

### Scope Guidelines
* **Target Audience**: Single growth manager (local Streamlit session).
* **Core Focus**:
  * Clean, readable code displaying the Google ADK workflow graphs.
  * Explicit usage of MCP standards (using mock or sandboxed local tools).
  * Robust unit/integration testing of skills and agent prompts.
  * Comprehensive documentation (PROJECT_CONTEXT, ADRs).
* **Excluded (Out of Scope for MVP)**:
  * User authentication, user access control, or tenancy boundaries.
  * Multi-model setups (standardized on `gemini-2.5-flash`).
  * Live writeback API integrations with Shopify, WooCommerce, or inventory management systems.
  * Real-time concurrent graph branches (handled sequentially in the MVP).

## Consequences

### Consequences (Pros)
* **High Predictability**: Ensures completion well before the Kaggle deadline.
* **Demonstrable Quality**: Allows deep focus on refining system prompts and security guards rather than wrestling with Streamlit concurrency or database drivers.
* **Clear Evaluation**: Evaluators can trace exactly how ADK, MCP, and Gemini models interact.

### Consequences (Cons)
* **Production Gaps**: The MVP cannot be deployed immediately to production without adding authentication, tenancy, and API sync layers.
