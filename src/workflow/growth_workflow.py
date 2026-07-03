"""
src.workflow.growth_workflow — Growth Advisor Workflow Coordinator
==================================================================
Implements the deterministic 8-node sequential workflow that orchestrates
all five ADK agents. This is the programmatic Growth Coordinator described
in ADR-001 §Orchestration Model.

Node execution sequence (Ref: PROJECT_CONTEXT.md §5 Execution Sequence):
  Node 1: inbound_security_gate   — Trust & Security Advisor (CSV + injection + perms)
  Node 2: data_preprocessing      — Deterministic Pandas pre-aggregation
  Node 3: search_analysis         — Search Insights Advisor
  Node 4: inventory_analysis      — Inventory Health Advisor
  Node 5: promotion_analysis      — Promotion Advisor
  Node 6: strategic_synthesis     — Growth Strategist
  Node 7: outbound_security_gate  — Trust & Security Advisor (briefing scan)
  Node 8: persistence             — SQLite MCP (save run + recommendations + briefing)

Design decisions (Ref: ADR-001 §Orchestration Model):
  - Programmatic coordinator: routing is pure Python, never LLM
  - Sequential MVP: specialists run one-by-one; state isolation keeps future
    parallelism a config-only change
  - Each node writes exclusively to its designated state key
  - SecurityGateError / WorkflowAbortError in any node → immediate abort
  - All timing and trace data appended to state.node_trace for Streamlit observability

Usage:
    coordinator = GrowthAdvisorWorkflow(
        model_provider=provider,
        filesystem_mcp=fs_mcp,
        sqlite_mcp=db_mcp,
        workspace_root="/tmp/growth-advisor",
    )
    final_state = coordinator.run(
        session_id="sess-uuid",
        uploaded_file_paths=["/tmp/growth-advisor/sess-uuid/products.csv", ...],
    )

Ref: Engineering Plan S6.1–S6.3
     PROJECT_CONTEXT.md §5 Execution Sequence
     ADR-001 (Programmatic Coordinator)
     ADR-005 (First-Class Security Workflow)
"""

from __future__ import annotations

import logging
import os
import time
import uuid
from datetime import datetime, timezone
from typing import Any

import pandas as pd

from src.agents.inventory_agent import InventoryHealthAdvisor
from src.agents.promotion_agent import PromotionAdvisor
from src.agents.search_agent import SearchInsightsAdvisor
from src.agents.security_agent import TrustSecurityAdvisor
from src.agents.strategist_agent import GrowthStrategist
from src.core.constants import CSV_SCHEMAS
from src.core.exceptions import SecurityGateError, WorkflowAbortError
from src.models.state import GrowthAdvisorState
from src.skills.csv_parsing import CSVParsingSkill
from src.skills.kpi_calculation import InventoryKPIs

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Expected CSV filename suffixes → schema mapping
# Ref: PROJECT_CONTEXT.md §1.3 MVP Scope (four CSV datasets)
# ---------------------------------------------------------------------------
_SCHEMA_FILENAME_MAP: dict[str, str] = {
    "products": "products",
    "inventory": "inventory",
    "search_logs": "search_logs",
    "promotions": "promotions",
}


class GrowthAdvisorWorkflow:
    """
    Deterministic 8-node sequential ADK Workflow coordinator.

    The Growth Coordinator is a pure Python programmatic orchestrator —
    it never calls an LLM for routing decisions. All routing is deterministic:
    nodes execute in a fixed order, state flows forward, and any security gate
    failure aborts the run immediately.

    Agents are instantiated once and reused across nodes (stateless design).
    State is a GrowthAdvisorState Pydantic model passed forward by value
    through each node function.

    Ref: ADR-001 §Orchestration Model | Engineering Plan S6.1
    """

    def __init__(
        self,
        model_provider: Any,
        filesystem_mcp: Any,
        sqlite_mcp: Any,
        workspace_root: str,
    ) -> None:
        """
        Construct the workflow coordinator and all five agent instances.

        Args:
            model_provider:  ModelProvider for all LLM calls.
            filesystem_mcp:  FilesystemMCPSkill for sandboxed file I/O.
            sqlite_mcp:      SQLiteMCPSkill for persistence (Node 8).
            workspace_root:  Absolute path to the sandboxed workspace root.
        """
        self._model_provider = model_provider
        self._filesystem_mcp = filesystem_mcp
        self._sqlite_mcp = sqlite_mcp
        self._workspace_root = workspace_root

        # Shared CSVParsingSkill (shared because all agents load CSVs)
        self._csv_skill = CSVParsingSkill(filesystem_mcp=filesystem_mcp)

        # Instantiate all five agents once (stateless — safe to reuse)
        self._security_advisor = TrustSecurityAdvisor(
            model_provider=model_provider,
            filesystem_mcp=filesystem_mcp,
            workspace_root=workspace_root,
        )
        self._search_advisor = SearchInsightsAdvisor(
            model_provider=model_provider,
            csv_skill=self._csv_skill,
        )
        self._inventory_advisor = InventoryHealthAdvisor(
            model_provider=model_provider,
            csv_skill=self._csv_skill,
        )
        self._promotion_advisor = PromotionAdvisor(
            model_provider=model_provider,
            csv_skill=self._csv_skill,
        )
        self._strategist = GrowthStrategist(model_provider=model_provider)

        logger.info(
            "GrowthAdvisorWorkflow initialised. workspace=%s", workspace_root
        )

    # =========================================================================
    # Public entry point
    # =========================================================================

    def run(
        self,
        session_id: str,
        uploaded_file_paths: list[str],
    ) -> GrowthAdvisorState:
        """
        Execute the full 8-node sequential workflow.

        This is the single entry point for the Streamlit UI and integration tests.
        It creates the initial GrowthAdvisorState and drives it through all 8 nodes
        in deterministic order.

        Args:
            session_id:           UUID string for this analysis session.
            uploaded_file_paths:  List of 4 absolute paths to uploaded CSV files,
                                  ordered: [products, inventory, search_logs, promotions].

        Returns:
            Final GrowthAdvisorState with workflow_status='complete' on success,
            or workflow_status='aborted' if a security gate or critical error fired.

        Raises:
            Never raises — all exceptions are caught and reflected in state.workflow_status.

        Ref: Engineering Plan S6.1 | ADR-001 §Orchestration Model
        """
        workflow_start = time.monotonic()
        logger.info(
            "GrowthAdvisorWorkflow.run() started. session=%s files=%d",
            session_id,
            len(uploaded_file_paths),
        )

        # Initialise shared workflow state
        state = GrowthAdvisorState(
            session_id=session_id,
            uploaded_file_paths=uploaded_file_paths,
        )

        # Sequential node execution — each node mutates state in place
        node_pipeline = [
            self._node_inbound_security_gate,
            self._node_data_preprocessing,
            self._node_search_analysis,
            self._node_inventory_analysis,
            self._node_promotion_analysis,
            self._node_strategic_synthesis,
            self._node_outbound_security_gate,
            self._node_persistence,
        ]

        for node_fn in node_pipeline:
            if state.workflow_status == "aborted":
                logger.warning(
                    "Workflow aborted before %s. session=%s", node_fn.__name__, session_id
                )
                break
            try:
                state = node_fn(state)
            except (SecurityGateError, WorkflowAbortError) as exc:
                logger.error(
                    "Workflow aborted by security gate. node=%s session=%s error=%s",
                    node_fn.__name__,
                    session_id,
                    exc,
                )
                state = self._abort(state, node_fn.__name__, exc)
                break
            except Exception as exc:
                logger.error(
                    "Unhandled error in workflow node. node=%s session=%s error=%s",
                    node_fn.__name__,
                    session_id,
                    exc,
                    exc_info=True,
                )
                state = self._abort(state, node_fn.__name__, exc)
                break

        total_ms = int((time.monotonic() - workflow_start) * 1000)
        logger.info(
            "GrowthAdvisorWorkflow.run() finished. session=%s status=%s duration_ms=%d",
            session_id,
            state.workflow_status,
            total_ms,
        )
        return state

    # =========================================================================
    # Node 1 — Inbound Security Gate
    # =========================================================================

    def _node_inbound_security_gate(
        self, state: GrowthAdvisorState
    ) -> GrowthAdvisorState:
        """
        Node 1: Trust & Security Advisor — inbound gate.

        Validates CSV schemas, scans text columns for prompt injection,
        and checks runtime permissions. Raises SecurityGateError on any failure.

        Input state keys:  uploaded_file_paths, session_id
        Output state keys: security_report

        Ref: Engineering Plan S6.2 Node 1 | ADR-005 §1
        """
        node_start = time.monotonic()
        logger.info("Node 1 [inbound_security_gate] started. session=%s", state.session_id)

        assessment = self._security_advisor.run_inbound_check(
            file_paths=state.uploaded_file_paths,
            session_id=state.session_id,
        )

        # Write output to state key
        state = state.model_copy(update={"security_report": assessment})
        state = self._append_trace(
            state,
            node="inbound_security_gate",
            agent="TrustSecurityAdvisor",
            status="pass",
            duration_ms=int((time.monotonic() - node_start) * 1000),
            input_keys=["uploaded_file_paths", "session_id"],
            output_keys=["security_report"],
        )

        logger.info(
            "Node 1 [inbound_security_gate] complete. status=%s", assessment.status
        )
        return state

    # =========================================================================
    # Node 2 — Data Pre-Aggregation (Deterministic Pandas)
    # =========================================================================

    def _node_data_preprocessing(
        self, state: GrowthAdvisorState
    ) -> GrowthAdvisorState:
        """
        Node 2: Deterministic data pre-aggregation.

        Resolves the mapping from uploaded file paths → CSV schema names
        and stores it in the node trace for downstream agent nodes to use.
        No LLM is called in this node.

        This node also validates that all 4 required file types are present.
        If fewer than 4 files are uploaded, a warning is logged (not an abort).

        Input state keys:  uploaded_file_paths
        Output state keys: (node_trace enriched with file_schema_map)

        Ref: Engineering Plan S6.2 Node 2
        """
        node_start = time.monotonic()
        logger.info("Node 2 [data_preprocessing] started. session=%s", state.session_id)

        file_paths = state.uploaded_file_paths
        file_count = len(file_paths)

        if file_count < 4:
            logger.warning(
                "Node 2: Expected 4 CSV files, received %d. session=%s",
                file_count,
                state.session_id,
            )

        # Build file_schema_map so downstream nodes know which path → which schema
        schema_names = list(CSV_SCHEMAS.keys())  # ['products','inventory','search_logs','promotions']
        file_schema_map = {
            schema_names[i]: file_paths[i]
            for i in range(min(len(schema_names), len(file_paths)))
            if file_paths[i] != ""
        }

        logger.debug("file_schema_map: %s", file_schema_map)

        state = self._append_trace(
            state,
            node="data_preprocessing",
            agent="Deterministic",
            status="pass",
            duration_ms=int((time.monotonic() - node_start) * 1000),
            input_keys=["uploaded_file_paths"],
            output_keys=[],
            extra={"file_schema_map": file_schema_map, "file_count": file_count},
        )

        # Store file_schema_map in the trace extras for downstream nodes
        # Downstream nodes read paths directly from state.uploaded_file_paths
        logger.info(
            "Node 2 [data_preprocessing] complete. mapped_files=%d", len(file_schema_map)
        )
        return state

    # =========================================================================
    # Node 3 — Search Analysis
    # =========================================================================

    def _node_search_analysis(
        self, state: GrowthAdvisorState
    ) -> GrowthAdvisorState:
        """
        Node 3: Search Insights Advisor.

        Loads search_logs.csv, computes KPIs, generates recommendation cards.

        Input state keys:  uploaded_file_paths[2] (search_logs)
        Output state keys: search_findings

        Ref: Engineering Plan S6.2 Node 3
        """
        node_start = time.monotonic()
        logger.info("Node 3 [search_analysis] started. session=%s", state.session_id)

        search_logs_path = self._get_file_path(state, schema_index=2)
        if not search_logs_path:
            logger.info("Node 3 [search_analysis] skipped: search_logs.csv not uploaded.")
            state = self._append_trace(
                state,
                node="search_analysis",
                agent="SearchInsightsAdvisor",
                status="skipped",
                duration_ms=0,
                input_keys=[],
                output_keys=["search_findings"],
            )
            return state

        cards = self._search_advisor.analyse(search_logs_path=search_logs_path)
        metrics = getattr(self._search_advisor, "last_metrics", {})

        state = state.model_copy(
            update={
                "search_findings": cards,
                "search_health_score": metrics.get("search_health_score"),
                "search_analysed_queries": metrics.get("total_queries_analysed"),
                "search_average_ctr": metrics.get("average_ctr"),
                "search_average_conversion": metrics.get("average_conversion_rate"),
                "search_top_queries": metrics.get("top_performing_searches", []),
            }
        )
        state = self._append_trace(
            state,
            node="search_analysis",
            agent="SearchInsightsAdvisor",
            status="pass",
            duration_ms=int((time.monotonic() - node_start) * 1000),
            input_keys=["uploaded_file_paths[2]"],
            output_keys=["search_findings"],
            extra={
                "cards_generated": len(cards),
                "search_health_score": metrics.get("search_health_score"),
            },
        )

        logger.info(
            "Node 3 [search_analysis] complete. cards=%d session=%s",
            len(cards),
            state.session_id,
        )
        return state

    # =========================================================================
    # Node 4 — Inventory Analysis
    # =========================================================================

    def _node_inventory_analysis(
        self, state: GrowthAdvisorState
    ) -> GrowthAdvisorState:
        """
        Node 4: Inventory Health Advisor.

        Loads inventory.csv + products.csv, computes KPIs, generates recommendation cards.

        Input state keys:  uploaded_file_paths[0] (products), uploaded_file_paths[1] (inventory)
        Output state keys: inventory_findings

        Ref: Engineering Plan S6.2 Node 4
        """
        node_start = time.monotonic()
        logger.info("Node 4 [inventory_analysis] started. session=%s", state.session_id)

        inventory_path = self._get_file_path(state, schema_index=1)
        if not inventory_path:
            logger.info("Node 4 [inventory_analysis] skipped: inventory.csv not uploaded.")
            state = self._append_trace(
                state,
                node="inventory_analysis",
                agent="InventoryHealthAdvisor",
                status="skipped",
                duration_ms=0,
                input_keys=[],
                output_keys=["inventory_findings"],
            )
            return state

        products_path = self._get_file_path(state, schema_index=0)

        # ── Preprocessing Pipeline: Load DataFrames ───────────────────────────
        try:
            inventory_df = self._csv_skill.load_and_validate(
                file_path=inventory_path,
                expected_headers=CSV_SCHEMAS["inventory"],
            )
        except Exception as exc:
            logger.error("Node 4: Failed to load inventory CSV: %s", exc)
            inventory_df = pd.DataFrame()

        if not products_path and inventory_path:
            products_path = self._resolve_fallback_products_path(inventory_path)

        products_df = None
        if products_path:
            try:
                products_df = self._csv_skill.load_and_validate(
                    file_path=products_path,
                    expected_headers=CSV_SCHEMAS["products"],
                )
            except Exception as exc:
                logger.warning("Node 4: Failed to load products CSV from path %s: %s", products_path, exc)

        if products_df is None:
            products_df = pd.DataFrame(columns=["product_id", "name", "category", "price", "cost"])

        # ── Preprocessing Pipeline: Compute KPIs ─────────────────────────────
        kpi_calcs = {}
        if not inventory_df.empty:
            stockouts_df = InventoryKPIs.find_stockout_items(inventory_df, products_df)
            overstock_df = InventoryKPIs.find_overstock_items(inventory_df, products_df)
            kpi_calcs = {
                "stockouts": stockouts_df,
                "overstock": overstock_df,
            }

        # Call advisor passing DataFrames and calculated KPIs
        cards = self._inventory_advisor.analyse(
            inventory_df=inventory_df,
            products_df=products_df,
            kpi_calcs=kpi_calcs,
        )

        state = state.model_copy(update={"inventory_findings": cards})
        state = self._append_trace(
            state,
            node="inventory_analysis",
            agent="InventoryHealthAdvisor",
            status="pass",
            duration_ms=int((time.monotonic() - node_start) * 1000),
            input_keys=["uploaded_file_paths[0]", "uploaded_file_paths[1]"],
            output_keys=["inventory_findings"],
            extra={"cards_generated": len(cards)},
        )

        logger.info(
            "Node 4 [inventory_analysis] complete. cards=%d session=%s",
            len(cards),
            state.session_id,
        )
        return state

    # =========================================================================
    # Node 5 — Promotion Analysis
    # =========================================================================

    def _node_promotion_analysis(
        self, state: GrowthAdvisorState
    ) -> GrowthAdvisorState:
        """
        Node 5: Promotion Advisor.

        Loads promotions.csv + products.csv, computes ROI, generates recommendation cards.

        Input state keys:  uploaded_file_paths[0] (products), uploaded_file_paths[3] (promotions)
        Output state keys: promotion_findings

        Ref: Engineering Plan S6.2 Node 5
        """
        node_start = time.monotonic()
        logger.info("Node 5 [promotion_analysis] started. session=%s", state.session_id)

        promotions_path = self._get_file_path(state, schema_index=3)
        if not promotions_path:
            logger.info("Node 5 [promotion_analysis] skipped: promotions.csv not uploaded.")
            state = self._append_trace(
                state,
                node="promotion_analysis",
                agent="PromotionAdvisor",
                status="skipped",
                duration_ms=0,
                input_keys=[],
                output_keys=["promotion_findings"],
            )
            return state

        products_path = self._get_file_path(state, schema_index=0)
        if not products_path and promotions_path:
            products_path = self._resolve_fallback_products_path(promotions_path)

        cards = self._promotion_advisor.analyse(
            promotions_path=promotions_path,
            products_path=products_path,
        )

        state = state.model_copy(update={"promotion_findings": cards})
        state = self._append_trace(
            state,
            node="promotion_analysis",
            agent="PromotionAdvisor",
            status="pass",
            duration_ms=int((time.monotonic() - node_start) * 1000),
            input_keys=["uploaded_file_paths[0]", "uploaded_file_paths[3]"],
            output_keys=["promotion_findings"],
            extra={"cards_generated": len(cards)},
        )

        logger.info(
            "Node 5 [promotion_analysis] complete. cards=%d session=%s",
            len(cards),
            state.session_id,
        )
        return state

    # =========================================================================
    # Node 6 — Strategic Synthesis
    # =========================================================================

    def _node_strategic_synthesis(
        self, state: GrowthAdvisorState
    ) -> GrowthAdvisorState:
        """
        Node 6: Growth Strategist — synthesis and executive briefing.

        Takes all domain findings from state, generates the priority matrix
        and executive narrative, returns a complete ExecutiveBriefing.

        Input state keys:  search_findings, inventory_findings, promotion_findings
        Output state keys: executive_summary

        Ref: Engineering Plan S6.2 Node 6
        """
        node_start = time.monotonic()
        logger.info("Node 6 [strategic_synthesis] started. session=%s", state.session_id)

        briefing = self._strategist.synthesise(
            session_id=state.session_id,
            search_findings=state.search_findings,
            inventory_findings=state.inventory_findings,
            promotion_findings=state.promotion_findings,
            node_trace=state.node_trace,
        )

        state = state.model_copy(update={"executive_summary": briefing})
        state = self._append_trace(
            state,
            node="strategic_synthesis",
            agent="GrowthStrategist",
            status="pass",
            duration_ms=int((time.monotonic() - node_start) * 1000),
            input_keys=["search_findings", "inventory_findings", "promotion_findings"],
            output_keys=["executive_summary"],
            extra={"total_recommendations": briefing.total_recommendations},
        )

        logger.info(
            "Node 6 [strategic_synthesis] complete. total_recommendations=%d session=%s",
            briefing.total_recommendations,
            state.session_id,
        )
        return state

    # =========================================================================
    # Node 7 — Outbound Security Gate
    # =========================================================================

    def _node_outbound_security_gate(
        self, state: GrowthAdvisorState
    ) -> GrowthAdvisorState:
        """
        Node 7: Trust & Security Advisor — outbound gate.

        Scans the generated executive briefing for prompt injection artifacts
        before it is persisted or displayed to the user.

        Input state keys:  executive_summary
        Output state keys: security_report (overwritten with outbound result)

        Ref: Engineering Plan S6.2 Node 7 | ADR-005 §2
        """
        node_start = time.monotonic()
        logger.info("Node 7 [outbound_security_gate] started. session=%s", state.session_id)

        if state.executive_summary is None:
            logger.warning(
                "Node 7: executive_summary is None, skipping outbound scan. session=%s",
                state.session_id,
            )
            return state

        outbound_assessment = self._security_advisor.run_outbound_check(
            briefing_markdown=state.executive_summary.full_markdown
        )

        state = state.model_copy(update={"security_report": outbound_assessment})
        state = self._append_trace(
            state,
            node="outbound_security_gate",
            agent="TrustSecurityAdvisor",
            status="pass",
            duration_ms=int((time.monotonic() - node_start) * 1000),
            input_keys=["executive_summary"],
            output_keys=["security_report"],
        )

        logger.info(
            "Node 7 [outbound_security_gate] complete. status=%s session=%s",
            outbound_assessment.status,
            state.session_id,
        )
        return state

    # =========================================================================
    # Node 8 — Persistence
    # =========================================================================

    def _node_persistence(
        self, state: GrowthAdvisorState
    ) -> GrowthAdvisorState:
        """
        Node 8: Persistence via SQLite MCP.

        Saves the analysis run, all recommendation cards, and the executive briefing
        to the SQLite database. Returns a persistence_result UUID for the completed run.

        If the SQLite MCP is not yet implemented (NotImplementedError), persistence
        is skipped gracefully and a synthetic run_id is generated.

        Input state keys:  session_id, search_findings, inventory_findings,
                           promotion_findings, executive_summary, security_report
        Output state keys: persistence_result, workflow_status='complete'

        Ref: Engineering Plan S6.2 Node 8 | ADR-004
        """
        node_start = time.monotonic()
        logger.info("Node 8 [persistence] started. session=%s", state.session_id)

        run_id = str(uuid.uuid4())
        safety_status = (
            state.security_report.status
            if state.security_report is not None
            else "unknown"
        )
        duration_seconds = (time.monotonic() - node_start)

        try:
            run_id = self._sqlite_mcp.save_run(
                session_id=state.session_id,
                status="success",
                duration_seconds=duration_seconds,
                safety_status=safety_status,
            )

            # Persist all recommendation cards
            all_cards = (
                state.search_findings
                + state.inventory_findings
                + state.promotion_findings
            )
            for card in all_cards:
                self._sqlite_mcp.save_recommendations(
                    run_id=run_id,
                    domain=card.domain,
                    priority=card.priority,
                    opportunity_json=card.model_dump_json(),
                )

            # Persist executive briefing
            if state.executive_summary is not None:
                self._sqlite_mcp.save_briefing(
                    run_id=run_id,
                    markdown_text=state.executive_summary.full_markdown,
                )

            logger.info(
                "Node 8 [persistence] complete. run_id=%s cards=%d session=%s",
                run_id,
                len(all_cards),
                state.session_id,
            )

        except NotImplementedError:
            # SQLite MCP not yet implemented — use synthetic run_id and continue
            logger.warning(
                "Node 8: SQLite MCP not implemented yet. Using synthetic run_id=%s. session=%s",
                run_id,
                state.session_id,
            )
        except Exception as exc:
            logger.error(
                "Node 8: Persistence failed (non-fatal). run_id=%s error=%s session=%s",
                run_id,
                exc,
                state.session_id,
            )

        state = state.model_copy(
            update={"persistence_result": run_id, "workflow_status": "complete"}
        )
        state = self._append_trace(
            state,
            node="persistence",
            agent="SQLiteMCP",
            status="pass",
            duration_ms=int((time.monotonic() - node_start) * 1000),
            input_keys=["executive_summary", "search_findings", "inventory_findings", "promotion_findings"],
            output_keys=["persistence_result", "workflow_status"],
            extra={"persistence_result": run_id},
        )

        return state

    # =========================================================================
    # Private helpers
    # =========================================================================

    def _get_file_path(self, state: GrowthAdvisorState, schema_index: int) -> str:
        """
        Retrieve the uploaded file path by schema index.

        Index mapping (matches CSV_SCHEMAS key order):
          0 = products
          1 = inventory
          2 = search_logs
          3 = promotions

        Args:
            state:        Current workflow state.
            schema_index: 0-based index into uploaded_file_paths.

        Returns:
            Absolute file path string. Returns empty string if index out of range.
        """
        paths = state.uploaded_file_paths
        if schema_index >= len(paths):
            logger.warning(
                "_get_file_path: schema_index=%d out of range (len=%d). session=%s",
                schema_index,
                len(paths),
                state.session_id,
            )
            return ""
        return paths[schema_index]

    def _resolve_fallback_products_path(self, anchor_path: str) -> str:
        """
        Check if products.csv exists in the same session directory as the anchor path,
        and return its absolute path if it exists.

        Ensures that fallback check is done through Filesystem MCP list_dir
        to respect and validate sandbox boundaries.
        """
        if not anchor_path:
            return ""

        session_dir = os.path.dirname(anchor_path)
        candidate = os.path.join(session_dir, "products.csv")
        try:
            # Use filesystem MCP to check for the file to maintain sandbox validation
            files = self._filesystem_mcp.list_dir(session_dir)
            if "products.csv" in [os.path.basename(f) for f in files]:
                return candidate
        except Exception as exc:
            logger.warning(
                "Failed to check fallback products.csv in %s: %s",
                session_dir,
                exc,
            )
        return ""

    @staticmethod
    def _append_trace(
        state: GrowthAdvisorState,
        node: str,
        agent: str,
        status: str,
        duration_ms: int,
        input_keys: list[str],
        output_keys: list[str],
        extra: dict[str, Any] | None = None,
    ) -> GrowthAdvisorState:
        """
        Append a trace entry to state.node_trace and return updated state.

        Trace schema per entry:
          node         — Node name (snake_case)
          agent        — Agent class name
          status       — 'pass' | 'fail' | 'aborted'
          duration_ms  — Milliseconds elapsed in this node
          input_keys   — State keys read by this node
          output_keys  — State keys written by this node
          timestamp    — ISO 8601 UTC timestamp
          extra        — Optional dict of additional observability data

        Ref: IMPLEMENTATION_PLAN.md §8.3 (Streamlit agent trace visualization)
        """
        entry: dict[str, Any] = {
            "node": node,
            "agent": agent,
            "status": status,
            "duration_ms": duration_ms,
            "input_keys": input_keys,
            "output_keys": output_keys,
            "timestamp": datetime.now(tz=timezone.utc).isoformat(),
        }
        if extra:
            entry.update(extra)

        updated_trace = list(state.node_trace) + [entry]
        return state.model_copy(update={"node_trace": updated_trace})

    @staticmethod
    def _abort(
        state: GrowthAdvisorState,
        failed_node: str,
        exc: Exception,
    ) -> GrowthAdvisorState:
        """
        Transition state to 'aborted' and append an error trace entry.

        Called by the main run() loop whenever a node raises an unhandled
        exception or security gate error.

        Args:
            state:       Current workflow state at time of failure.
            failed_node: Name of the node that caused the abort.
            exc:         The exception that triggered the abort.

        Returns:
            Updated GrowthAdvisorState with workflow_status='aborted'.
        """
        error_entry: dict[str, Any] = {
            "node": failed_node,
            "agent": "WORKFLOW_ABORT",
            "status": "aborted",
            "duration_ms": 0,
            "input_keys": [],
            "output_keys": [],
            "timestamp": datetime.now(tz=timezone.utc).isoformat(),
            "error": str(exc),
            "error_type": type(exc).__name__,
        }
        updated_trace = list(state.node_trace) + [error_entry]
        return state.model_copy(
            update={"workflow_status": "aborted", "node_trace": updated_trace}
        )
