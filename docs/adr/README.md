# Architecture Decision Records (ADRs)

This directory contains the Architecture Decision Records for the **Autonomous E-commerce Growth Advisor** project.

## Index

* **[ADR-001: Multi-Agent Architecture](file:///c:/Users/rvenu/AppData/Local/Programs/antigravity/agy2-projects/growth-advisor/docs/adr/adr-001-multi-agent-architecture.md)**
  * *Details the six first-class ADK Agents, sequential execution in MVP, and design for parallel execution preparedness.*
* **[ADR-002: Hybrid Agent + Skill Model](file:///c:/Users/rvenu/AppData/Local/Programs/antigravity/agy2-projects/growth-advisor/docs/adr/adr-002-agent-skill-hybrid-model.md)**
  * *Separates stateful agent reasoning from reusable, stateless skills. Identifies nine candidate skills and their consumer agents.*
* **[ADR-003: LLM Strategy and ModelProvider Abstraction](file:///c:/Users/rvenu/AppData/Local/Programs/antigravity/agy2-projects/growth-advisor/docs/adr/adr-003-llm-strategy-model-provider.md)**
  * *Standardizes the system on `gemini-2.5-flash` for the MVP while decoupling agent implementations from the model choice using a ModelProvider wrapper.*
* **[ADR-004: SQLite Persistence and Database Isolation](file:///c:/Users/rvenu/AppData/Local/Programs/antigravity/agy2-projects/growth-advisor/docs/adr/adr-004-sqlite-persistence.md)**
  * *Exposes DB updates through an MCP skill layer to store execution history and recommendation reports, without storing raw CSV data.*
* **[ADR-005: First-Class Security Workflow Integration](file:///c:/Users/rvenu/AppData/Local/Programs/antigravity/agy2-projects/growth-advisor/docs/adr/adr-005-first-class-security-workflow.md)**
  * *Integrates the Trust & Security Advisor directly into the execution graph, establishing inbound upload validation, STRIDE checking, and outbound sanitization.*
* **[ADR-006: Kaggle MVP Scope and Implementation Priorities](file:///c:/Users/rvenu/AppData/Local/Programs/antigravity/agy2-projects/growth-advisor/docs/adr/adr-006-kaggle-mvp-scope-priority.md)**
  * *Defines the boundaries for the Kaggle Capstone, focusing on clean engineering, skills, and observability over commercial enterprise integrations.*
