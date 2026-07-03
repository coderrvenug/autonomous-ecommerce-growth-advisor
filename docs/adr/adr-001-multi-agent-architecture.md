# ADR-001: Multi-Agent Architecture for Google ADK Demonstration

## Status
Approved

## Context
We are designing the Autonomous E-commerce Growth Advisor for the Google/Kaggle AI Agents Capstone. A core judging criterion is demonstrating advanced agentic capabilities, collaboration, and orchestration using Google's Agent Development Kit (ADK). 
While a single consolidated agent or a basic script could perform the domain analysis, it would fail to showcase the agentic orchestration power of Google ADK. We need an architecture that models real-world business domains with distinct agent personas while maintaining a low implementation overhead for the MVP.

## Decision
We will implement a multi-agent system containing the following first-class ADK Agents:

1. **Trust & Security Advisor**: Performs file validation, input sanitization, and runtime safety audits.
2. **Search Insights Advisor**: Specializes in query logs and search conversions.
3. **Inventory Health Advisor**: Specializes in stock velocities, holding costs, and stockout projections.
4. **Promotion Advisor**: Specializes in promotional ROI, sales lift, and margin erosion.
5. **Growth Strategist**: Synthesizes domain outputs, prioritizes recommendations, and generates the final executive summary.

### Orchestration Model
* **Programmatic Coordinator**: The workflow will be orchestrated by a programmatic **Python ADK Workflow class** (acting as the Growth Coordinator), rather than an LLM-based coordinator. This ensures 100% deterministic routing, zero coordinator latency, and lower token costs.
* **MVP Sequential Execution**: The specialist agents (`Search Insights Advisor`, `Inventory Health Advisor`, `Promotion Advisor`) will be executed sequentially to ensure stability and ease of debugging in the Streamlit runtime.
* **Parallel Preparedness**: Specialist agents remain completely decoupled from each other. They read inputs from independent datasets and write their findings to separate keys on the shared ADK Workflow Context (`state.search_findings`, etc.). This allows us to transition to parallel execution later by merely updating the graph definition in ADK (e.g. changing sequential nodes to parallel nodes) without modifying agent implementations, tools, or prompt logic.

### Retention of LLM Specialists (TDA Directive)
Although the ARB proposed converting the specialist advisors to raw Python scripts to optimize latency, the Technical Design Authority (TDA) has rejected this proposal. To maximize our score under the Kaggle Capstone judging criteria, we must retain first-class, LLM-powered specialist agents with custom system prompts and domain reasoning. Latency will be managed by utilizing low-temperature, small-context queries and pre-aggregated metrics.

## Consequences

### Consequences (Pros)
* **High Capstone Alignment**: Demonstrates multi-agent delegation, reasoning, and workflow graphs within the Google ADK framework.
* **De-risked MVP**: Running specialists sequentially simplifies session state management and avoids concurrency conflicts.
* **Future-Proof**: Clear paths to concurrency without refactoring agent business logic.
* **Deterministic Orchestration**: Eliminates non-deterministic LLM routing errors.

### Consequences (Cons)
* **Execution Latency**: Sequential execution of multiple LLM agents runs one request after another, resulting in higher execution times for the one-click analysis than a single consolidated script.
