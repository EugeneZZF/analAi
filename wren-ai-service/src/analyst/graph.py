"""LangGraph-powered AI Business & Systems Analyst Pipeline for Wren AI."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Optional, TypedDict

import yaml
from langgraph.graph import END, START, StateGraph

from src.analyst.drawio_serializer import serialize_bpmn_to_drawio, serialize_erd_to_drawio
from src.analyst.mdl_context import MDLCache, resolve_mdl_context
from src.analyst.router import AnalystRouter, call_structured_llm
from src.analyst.schemas import (
    AnalystAction,
    AnalystIntentDecision,
    ArtifactPayload,
    BPMNGraph,
    BRDDocument,
    ERDGraph,
    OpenAPISpecDocument,
    SRSDocument,
    UseCasesDocument,
    UserStoriesDocument,
    slugify_filename,
)
from src.analyst.sql_tool import WrenTextToSQLTool

logger = logging.getLogger("wren-ai-service")


class AnalystState(TypedDict, total=False):
    query: str
    language: str
    project_id: Optional[str]
    mdl_hash: Optional[str]
    mdl_raw: Optional[dict[str, Any] | str]
    history_artifacts: list[dict[str, Any]]
    decision: dict[str, Any]
    mdl_context: str
    sql_metrics: Optional[dict[str, Any]]
    artifacts: list[dict[str, Any]]
    summary: str


_ACTION_TO_ARTIFACT_TYPE: dict[AnalystAction, str] = {
    "generate_brd": "brd",
    "generate_srs": "srs",
    "generate_user_stories": "user_stories",
    "generate_use_cases": "use_cases",
    "generate_bpmn": "bpmn",
    "generate_erd": "erd",
    "generate_api_spec": "openapi",
}


class AnalystPipeline:
    """LangGraph StateGraph orchestrator for Business & Systems Analyst artifacts."""

    def __init__(
        self,
        llm_provider: Any,
        mdl_cache: Optional[MDLCache] = None,
        db_schema_retrieval: Any = None,
        sql_tool: Optional[WrenTextToSQLTool] = None,
    ) -> None:
        self._llm_provider = llm_provider
        self._router = AnalystRouter(llm_provider=llm_provider)
        self._mdl_cache = mdl_cache or MDLCache()
        self._db_schema_retrieval = db_schema_retrieval
        self._sql_tool = sql_tool or WrenTextToSQLTool()
        self._graph = self._build_graph()

    @property
    def router(self) -> AnalystRouter:
        return self._router

    @property
    def mdl_cache(self) -> MDLCache:
        return self._mdl_cache

    def _build_graph(self):
        builder = StateGraph(AnalystState)
        builder.add_node("load_context", self._node_load_context)
        builder.add_node("run_bi_metrics", self._node_run_bi_metrics)
        builder.add_node("generate_artifacts", self._node_generate_artifacts)
        builder.add_node("compose_summary", self._node_compose_summary)

        builder.add_edge(START, "load_context")
        builder.add_edge("load_context", "run_bi_metrics")
        builder.add_edge("run_bi_metrics", "generate_artifacts")
        builder.add_edge("generate_artifacts", "compose_summary")
        builder.add_edge("compose_summary", END)
        return builder.compile()

    async def route_intent(
        self,
        query: str,
        history_artifacts: Optional[list[dict[str, Any]]] = None,
        default_language: str = "English",
    ) -> AnalystIntentDecision:
        return await self._router.route(
            query=query,
            history_artifacts=history_artifacts,
            default_language=default_language,
        )

    async def run(
        self,
        query: str,
        decision: AnalystIntentDecision,
        project_id: Optional[str] = None,
        mdl_hash: Optional[str] = None,
        mdl_raw: Optional[dict[str, Any] | str] = None,
        history_artifacts: Optional[list[dict[str, Any]]] = None,
    ) -> tuple[list[ArtifactPayload], str, Optional[dict[str, Any]]]:
        """Run the LangGraph analyst pipeline and return (artifacts, summary, sql_metrics)."""
        initial_state: AnalystState = {
            "query": query,
            "language": decision.language or "English",
            "project_id": project_id,
            "mdl_hash": mdl_hash,
            "mdl_raw": mdl_raw,
            "history_artifacts": history_artifacts or [],
            "decision": decision.model_dump(),
            "mdl_context": "",
            "sql_metrics": None,
            "artifacts": [],
            "summary": "",
        }
        final_state = await self._graph.ainvoke(initial_state)
        artifacts = [
            ArtifactPayload.model_validate(a) for a in final_state.get("artifacts", [])
        ]
        return artifacts, final_state.get("summary", ""), final_state.get("sql_metrics")

    # -----------------------------------------------------------------------
    # LangGraph Nodes
    # -----------------------------------------------------------------------

    async def _node_load_context(self, state: AnalystState) -> dict[str, Any]:
        decision = AnalystIntentDecision.model_validate(state["decision"])
        needs_mdl = any(
            a in ("generate_erd", "generate_srs", "generate_brd", "generate_api_spec")
            for a in decision.actions
        )
        if not needs_mdl:
            return {"mdl_context": ""}

        mdl_context = await resolve_mdl_context(
            mdl_input=state.get("mdl_raw"),
            project_id=state.get("project_id"),
            mdl_hash=state.get("mdl_hash"),
            mdl_cache=self._mdl_cache,
            db_schema_retrieval_pipeline=self._db_schema_retrieval,
            query=state.get("query", ""),
        )
        return {"mdl_context": mdl_context}

    async def _node_run_bi_metrics(self, state: AnalystState) -> dict[str, Any]:
        decision = AnalystIntentDecision.model_validate(state["decision"])
        if not decision.is_hybrid and "bi_query" not in decision.actions:
            return {"sql_metrics": None}

        metric_result = await self._sql_tool.run(
            query=state["query"],
            project_id=state.get("project_id"),
        )
        return {"sql_metrics": metric_result.to_dict()}

    async def _node_generate_artifacts(self, state: AnalystState) -> dict[str, Any]:
        decision = AnalystIntentDecision.model_validate(state["decision"])
        analyst_actions = [a for a in decision.actions if a != "bi_query"]
        if not analyst_actions:
            return {"artifacts": []}

        tasks = [
            self._execute_action(action=action, state=state, decision=decision)
            for action in analyst_actions
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        artifacts: list[dict[str, Any]] = []
        for action, res in zip(analyst_actions, results):
            if isinstance(res, Exception):
                logger.exception(f"Analyst action {action} failed: {res}")
                continue
            if res is not None:
                artifacts.append(res.model_dump())

        return {"artifacts": artifacts}

    async def _node_compose_summary(self, state: AnalystState) -> dict[str, Any]:
        language = state.get("language", "English")
        artifacts = state.get("artifacts", [])
        sql_metrics = state.get("sql_metrics")

        is_ru = language.lower().startswith("rus")
        lines: list[str] = []

        if sql_metrics and sql_metrics.get("summary_text"):
            header = "### Данные из базы (Аналитик AI Text-to-SQL)" if is_ru else "### Database Metrics (Аналитик AI Text-to-SQL)"
            lines.extend([header, sql_metrics["summary_text"], ""])

        if artifacts:
            intro = (
                "Подготовлены следующие проектные артефакты:"
                if is_ru
                else "Generated the following project artifacts:"
            )
            lines.append(intro)
            for art in artifacts:
                lines.append(f"- **{art['title']}** (`{art['type'].upper()}` → `{art['export_filename']}`)")
        else:
            lines.append(
                "Не удалось сгенерировать артефакты. Уточните запрос."
                if is_ru
                else "Could not generate artifacts. Please refine your request."
            )

        return {"summary": "\n".join(lines).strip()}

    # -----------------------------------------------------------------------
    # Individual Artifact Generators
    # -----------------------------------------------------------------------

    def _find_previous_artifact(
        self,
        history_artifacts: list[dict[str, Any]],
        artifact_type: str,
        target_id: Optional[str],
    ) -> Optional[dict[str, Any]]:
        if target_id:
            for art in reversed(history_artifacts):
                if art.get("id") == target_id:
                    return art
        # Fallback: latest artifact of the same type in history if target_id matched or editing
        if target_id:
            for art in reversed(history_artifacts):
                if art.get("type") == artifact_type:
                    return art
        return None

    async def _execute_action(
        self,
        action: AnalystAction,
        state: AnalystState,
        decision: AnalystIntentDecision,
    ) -> Optional[ArtifactPayload]:
        query = state["query"]
        language = state.get("language", "English")
        mdl_context = state.get("mdl_context", "")
        sql_metrics = state.get("sql_metrics")
        metrics_block = (
            f"\n\nReal database metrics from Wren Text-to-SQL:\n{sql_metrics['summary_text']}"
            if sql_metrics and sql_metrics.get("summary_text")
            else ""
        )
        mdl_block = (
            f"\n\nCurrent semantic model (mdl.json):\n{mdl_context}"
            if mdl_context
            else ""
        )

        art_type = _ACTION_TO_ARTIFACT_TYPE[action]
        prev_art = self._find_previous_artifact(
            state.get("history_artifacts", []),
            artifact_type=art_type,
            target_id=decision.edit_target_artifact_id,
        )
        edit_block = ""
        if prev_art and prev_art.get("structured_data"):
            edit_block = (
                "\n\nExisting artifact JSON to modify (preserve unaffected elements and apply user edits):\n"
                + json.dumps(prev_art["structured_data"], ensure_ascii=False)
            )

        lang_rule = (
            f"STRICT LANGUAGE RULE: Write ALL titles, descriptions, labels, and content in {language}."
        )

        if action == "generate_bpmn":
            system_prompt = (
                "You are a Senior Business Analyst specializing in BPMN 2.0 process modeling.\n"
                "Output a strict BPMNGraph JSON object with pools, lanes, nodes "
                "(start_event, task, exclusive_gateway, parallel_gateway, end_event), and edges.\n"
                "NEVER output XML or coordinates — coordinates are computed deterministically.\n"
                "Ensure every node.lane_id exists in pools[].lanes[].id, and every edge source_id/target_id exists in nodes[].id.\n"
                + lang_rule
            )
            user_prompt = f"User request: {query}{edit_block}"
            graph = await call_structured_llm(
                self._llm_provider, system_prompt, user_prompt, BPMNGraph
            )
            xml_content = serialize_bpmn_to_drawio(graph)
            slug = slugify_filename(graph.title, default="process")
            return ArtifactPayload(
                type="bpmn",
                title=graph.title,
                content=xml_content,
                structured_data=graph.model_dump(),
                export_filename=f"{slug}.bpmn.drawio",
                metadata={"node_count": len(graph.nodes), "edge_count": len(graph.edges)},
            )

        if action == "generate_erd":
            system_prompt = (
                "You are a Senior Data & Systems Architect specializing in Entity-Relationship Diagrams (ERD).\n"
                "Output a strict ERDGraph JSON object with entities, columns (PK/FK/types), and relations (1:1, 1:N, N:1, M:N).\n"
                "NEVER output XML or coordinates — coordinates are computed deterministically.\n"
                "Ground the diagram in the provided mdl.json: set is_new=false for existing tables from mdl.json, "
                "and is_new=true for newly proposed tables.\n"
                + lang_rule
            )
            user_prompt = f"User request: {query}{mdl_block}{edit_block}"
            graph = await call_structured_llm(
                self._llm_provider, system_prompt, user_prompt, ERDGraph
            )
            xml_content = serialize_erd_to_drawio(graph)
            slug = slugify_filename(graph.title, default="schema")
            return ArtifactPayload(
                type="erd",
                title=graph.title,
                content=xml_content,
                structured_data=graph.model_dump(),
                export_filename=f"{slug}.erd.drawio",
                metadata={
                    "entity_count": len(graph.entities),
                    "new_entities": [e.name for e in graph.entities if e.is_new],
                },
            )

        if action == "generate_brd":
            system_prompt = (
                "You are a Senior Business Analyst. Create a comprehensive Business Requirements Document (BRD) "
                "matching the BRDDocument JSON schema. Incorporate real database metrics and mdl.json context if provided.\n"
                + lang_rule
            )
            user_prompt = f"User request: {query}{metrics_block}{mdl_block}{edit_block}"
            doc = await call_structured_llm(
                self._llm_provider, system_prompt, user_prompt, BRDDocument
            )
            slug = slugify_filename(doc.title, default="brd")
            return ArtifactPayload(
                type="brd",
                title=doc.title,
                content=doc.to_markdown(),
                structured_data=doc.model_dump(),
                export_filename=f"{slug}_brd.md",
            )

        if action == "generate_srs":
            system_prompt = (
                "You are a Senior Systems Analyst. Create a detailed Software Requirements Specification (SRS) "
                "matching the SRSDocument JSON schema. Reference existing mdl.json tables/columns and real database metrics when available.\n"
                + lang_rule
            )
            user_prompt = f"User request: {query}{metrics_block}{mdl_block}{edit_block}"
            doc = await call_structured_llm(
                self._llm_provider, system_prompt, user_prompt, SRSDocument
            )
            slug = slugify_filename(doc.title, default="srs")
            return ArtifactPayload(
                type="srs",
                title=doc.title,
                content=doc.to_markdown(),
                structured_data=doc.model_dump(),
                export_filename=f"{slug}_srs.md",
            )

        if action == "generate_user_stories":
            system_prompt = (
                "You are a Senior Product/Business Analyst. Generate Agile User Stories with clear Acceptance Criteria "
                "matching the UserStoriesDocument JSON schema.\n"
                + lang_rule
            )
            user_prompt = f"User request: {query}{mdl_block}{edit_block}"
            doc = await call_structured_llm(
                self._llm_provider, system_prompt, user_prompt, UserStoriesDocument
            )
            slug = slugify_filename(doc.title, default="user_stories")
            return ArtifactPayload(
                type="user_stories",
                title=doc.title,
                content=doc.to_markdown(),
                structured_data=doc.model_dump(),
                export_filename=f"{slug}_user_stories.md",
            )

        if action == "generate_use_cases":
            system_prompt = (
                "You are a Senior Systems Analyst. Generate detailed Use Cases (actors, preconditions, main flow, "
                "alternative flows, postconditions, exceptions) matching the UseCasesDocument JSON schema.\n"
                + lang_rule
            )
            user_prompt = f"User request: {query}{mdl_block}{edit_block}"
            doc = await call_structured_llm(
                self._llm_provider, system_prompt, user_prompt, UseCasesDocument
            )
            slug = slugify_filename(doc.title, default="use_cases")
            return ArtifactPayload(
                type="use_cases",
                title=doc.title,
                content=doc.to_markdown(),
                structured_data=doc.model_dump(),
                export_filename=f"{slug}_use_cases.md",
            )

        if action == "generate_api_spec":
            system_prompt = (
                "You are a Senior API Architect. Generate a valid OpenAPI 3.0.3 YAML specification inside "
                "OpenAPISpecDocument.yaml_content along with endpoints_summary.\n"
                + lang_rule
            )
            user_prompt = f"User request: {query}{mdl_block}{edit_block}"
            doc = await call_structured_llm(
                self._llm_provider, system_prompt, user_prompt, OpenAPISpecDocument
            )
            # Validate YAML parses cleanly (fallback wrap if needed)
            try:
                yaml.safe_load(doc.yaml_content)
            except Exception as exc:
                logger.warning(f"OpenAPI YAML parse warning: {exc}")
            return ArtifactPayload(
                type="openapi",
                title=doc.title,
                content=doc.yaml_content,
                structured_data=doc.model_dump(),
                export_filename="openapi.yaml",
                metadata={"endpoint_count": len(doc.endpoints_summary)},
            )

        return None
