# ADR-003: LLM Strategy and ModelProvider Abstraction

## Status
Approved

## Context
For the Kaggle MVP, our primary goal is architectural demonstration of multi-agent capabilities, skills, and security, rather than optimizing for absolute model reasoning performance. Standardizing on a single cost-effective, high-speed model keeps token costs low, reduces execution latency, and simplifies deployment. However, the system must remain extensible so that agents can easily be upgraded to larger models (like `gemini-2.5-pro`) in the future without modifying their core business reasoning, prompt definitions, or execution loops.

## Decision
We will execute the following LLM strategy:

1. **Standardize on `gemini-2.5-flash`**: All agents in the MVP will default to using `gemini-2.5-flash` for reasoning, analysis, and generation tasks. No other model will be invoked in the active MVP pipeline.
2. **Implement a `ModelProvider` Abstraction**: We will build a unified wrapper class or utility that manages model instantiation and configuration. 
3. **Agent-Model Configuration Decoupling**: Each agent configuration will define its model as a configurable string identifier (e.g. `agent.model_id = "default"`). The `ModelProvider` will resolve these strings. In the future, upgrading an agent simply requires updating a configuration file (e.g. mapping `"trust_security"` to `"gemini-2.5-pro"`) rather than refactoring the agent's initialization code or workflow nodes.

## Consequences

### Consequences (Pros)
* **High Efficiency**: `gemini-2.5-flash` is extremely fast and provides low latency.
* **Low Operating Cost**: Lower token cost, ensuring the prototype can be run repeatedly during grading and development without exceeding quotas.
* **Upgrade Ready**: Decouples configuration from code, making it trivial to test alternative models later.

### Consequences (Cons)
* **Capability Limitation**: Complex security modeling (like STRIDE auditing) and synthesis reasoning might occasionally suffer from smaller model reasoning capacity compared to `gemini-2.5-pro`.
* **Abscence of Model Diversity**: Limits demonstration of running heterogeneous model pipelines in the MVP.
