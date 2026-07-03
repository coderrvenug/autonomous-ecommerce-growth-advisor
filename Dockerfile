# ===========================================================================
# Dockerfile — Autonomous E-commerce Growth Advisor
# Base: python:3.11-slim
# Process Manager: supervisord (3 processes)
# Ref: IMPLEMENTATION_PLAN.md §11.1 | Engineering Plan S8.1
# ===========================================================================

FROM python:3.11-slim

# ---------------------------------------------------------------------------
# System dependencies
# ---------------------------------------------------------------------------
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

# ---------------------------------------------------------------------------
# Non-root user for least-privilege execution
# Ref: PROJECT_CONTEXT.md §7 Security Principles (Least Privilege)
# ---------------------------------------------------------------------------
RUN useradd --no-create-home --shell /bin/bash advisor

# ---------------------------------------------------------------------------
# Application setup
# ---------------------------------------------------------------------------
WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# ---------------------------------------------------------------------------
# Runtime directories
# Ref: PROJECT_CONTEXT.md §6.1 Filesystem MCP (/tmp/growth-advisor/<session-id>/)
# ---------------------------------------------------------------------------
RUN mkdir -p /tmp/growth-advisor && chown advisor:advisor /tmp/growth-advisor

# ---------------------------------------------------------------------------
# Drop to non-root user
# ---------------------------------------------------------------------------
USER advisor

# ---------------------------------------------------------------------------
# Expose Streamlit port
# Ref: IMPLEMENTATION_PLAN.md §11.1 Exposed Port: 8501
# ---------------------------------------------------------------------------
EXPOSE 8501

# ---------------------------------------------------------------------------
# Health check — verifies Streamlit is responding
# Ref: IMPLEMENTATION_PLAN.md §11.3 Health Checks
# ---------------------------------------------------------------------------
HEALTHCHECK --interval=30s --timeout=10s --start-period=30s --retries=3 \
    CMD curl --fail http://localhost:8501/_stcore/health || exit 1

# ---------------------------------------------------------------------------
# Entry point — supervisord launches all three processes
# ---------------------------------------------------------------------------
CMD ["supervisord", "-c", "supervisord.conf", "-n"]
