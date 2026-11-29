"""Unit tests for Stage 3: Intent Router, MDL Context, SQL Tool, and LangGraph Analyst Pipeline."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from typing import Any

import pytest
import yaml

from src.analyst.graph import AnalystPipeline
from src.analyst.mdl_context import MDLCache, format_mdl_summary
from src.analyst.router import AnalystRouter
from src.analyst.schemas import AnalystIntentDecision
from src.analyst.sql_tool import SQLMetricResult, WrenTextToSQLTool


class FakeLLMProvider:
    """Mock matching Wren AI's LitellmLLMProvider.get_generator() contract."""

    def __init__(self, responses_by_schema: dict[str, dict[str, Any]]) -> None:
        self._responses = responses_by_schema
        self.recorded_prompts: list[tuple[str, str]] = []

    def get_generator(self, system_prompt: str = "", generation_kwargs: dict[str, Any] | None = None):
        schema_name = (
            (generation_kwargs or {})
            .get("response_format", {})
            .get("json_schema", {})
            .get("name", "")
        )

        async def _run(prompt: str, **_kwargs):
            self.recorded_prompts.append((schema_name, prompt))
            payload = self._responses[schema_name]
            return {"replies": [json.dumps(payload, ensure_ascii=False)]}

        return _run


class FakeSQLTool(WrenTextToSQLTool):
    def __init__(self, result: SQLMetricResult) -> None:
        super().__init__()
        self._result = result
        self.called_queries: list[str] = []

    async def run(self, query: str, project_id=None, configuration=None) -> SQLMetricResult:
        self.called_queries.append(query)
        return self._result


SAMPLE_MDL = {
    "models": [
        {
            "name": "users",
            "primaryKey": "id",
            "columns": [
                {"name": "id", "type": "BIGINT", "notNull": True},
                {"name": "email", "type": "VARCHAR", "notNull": True},
            ],
        },
        {
            "name": "couriers",
            "primaryKey": "id",
            "columns": [
                {"name": "id", "type": "BIGINT", "notNull": True},
                {"name": "status", "type": "VARCHAR", "notNull": True},
            ],
        },
    ],
    "relationships": [
        {
            "name": "users_orders",
            "models": ["users", "orders"],
            "joinType": "ONE_TO_MANY",
            "condition": "users.id = orders.user_id",
        }
    ],
}


def test_mdl_cache_and_summary():
    cache = MDLCache()
    cache.put(json.dumps(SAMPLE_MDL), project_id="proj_1", mdl_hash="hash_abc")
    loaded = cache.get(project_id="proj_1")
    assert loaded is not None
    summary = format_mdl_summary(loaded)
    assert "users" in summary
    assert "couriers" in summary
    assert "ONE_TO_MANY" in summary


@pytest.mark.asyncio
async def test_router_bi_vs_analyst_vs_hybrid():
    bi_llm = FakeLLMProvider(
        {
            "AnalystIntentDecision": {
                "actions": ["bi_query"],
                "is_hybrid": False,
                "reasoning": "Revenue metric lookup",
                "language": "Russian",
            }
        }
    )
    router = AnalystRouter(bi_llm)
    d_bi = await router.route("Какая выручка за прошлый месяц?")
    assert d_bi.actions == ["bi_query"]
    assert d_bi.is_hybrid is False
    assert AnalystRouter.is_analyst_route(d_bi) is False

    hybrid_llm = FakeLLMProvider(
        {
            "AnalystIntentDecision": {
                "actions": ["bi_query", "generate_srs"],
                "is_hybrid": True,
                "reasoning": "Needs courier count from DB then SRS",
                "language": "Russian",
            }
        }
    )
    d_hyb = await AnalystRouter(hybrid_llm).route(
        "Посмотри, сколько у нас сейчас активных курьеров, и составь SRS для модуля доставки"
    )
    assert d_hyb.is_hybrid is True
    assert d_hyb.actions == ["bi_query", "generate_srs"]
    assert AnalystRouter.is_analyst_route(d_hyb) is True


@pytest.mark.asyncio
async def test_langgraph_hybrid_srs_and_erd_with_mdl_and_sql_tool():
    fake_llm = FakeLLMProvider(
        {
            "SRSDocument": {
                "title": "SRS модуля доставки",
                "introduction": "Спецификация с учетом 142 активных курьеров.",
                "system_overview": "Диспетчеризация курьеров поверх таблицы couriers.",
                "functional_requirements": [
                    {
                        "id": "FR-1",
                        "title": "Назначение курьера",
                        "description": "Распределять заказы среди активных курьеров",
                        "priority": "Must",
                    }
                ],
                "non_functional_requirements": [
                    {
                        "id": "NFR-1",
                        "title": "Производительность",
                        "description": "Поддержка 142+ активных курьеров одновременно",
                        "priority": "Must",
                    }
                ],
                "data_requirements": ["Использовать таблицу couriers"],
            },
            "ERDGraph": {
                "title": "ERD модуля доставки",
                "entities": [
                    {
                        "id": "couriers",
                        "name": "couriers",
                        "is_new": False,
                        "columns": [{"name": "id", "data_type": "BIGINT", "is_pk": True}],
                    },
                    {
                        "id": "deliveries",
                        "name": "deliveries",
                        "is_new": True,
                        "columns": [
                            {"name": "id", "data_type": "BIGINT", "is_pk": True},
                            {"name": "courier_id", "data_type": "BIGINT", "is_fk": True},
                        ],
                    },
                ],
                "relations": [
                    {
                        "id": "r1",
                        "source_entity_id": "couriers",
                        "target_entity_id": "deliveries",
                        "cardinality": "1:N",
                    }
                ],
            },
        }
    )

    sql_tool = FakeSQLTool(
        SQLMetricResult(
            sql="SELECT COUNT(*) AS active_couriers FROM couriers WHERE status = 'active'",
            columns=["active_couriers"],
            rows=[[142]],
            summary_text="Active couriers: 142",
        )
    )
    mdl_cache = MDLCache()
    mdl_cache.put(SAMPLE_MDL, project_id="p1", mdl_hash="h1")

    pipeline = AnalystPipeline(
        llm_provider=fake_llm,
        mdl_cache=mdl_cache,
        sql_tool=sql_tool,
    )

    decision = AnalystIntentDecision(
        actions=["bi_query", "generate_srs", "generate_erd"],
        is_hybrid=True,
        language="Russian",
    )
    artifacts, summary, sql_metrics = await pipeline.run(
        query="Посмотри, сколько у нас активных курьеров, и составь SRS и ERD модуля доставки",
        decision=decision,
        project_id="p1",
        mdl_hash="h1",
    )

    # Verify SQL tool was invoked and metrics passed into SRS prompt
    assert len(sql_tool.called_queries) == 1
    assert sql_metrics is not None and sql_metrics["rows"] == [[142]]
    srs_prompts = [p for name, p in fake_llm.recorded_prompts if name == "SRSDocument"]
    assert any("Active couriers: 142" in p and "couriers" in p for p in srs_prompts)

    # Verify both artifacts produced with strict contracts
    by_type = {a.type: a for a in artifacts}
    assert set(by_type.keys()) == {"srs", "erd"}
    assert by_type["srs"].export_filename.endswith("_srs.md")
    assert "# SRS модуля доставки" in by_type["srs"].content

    erd_art = by_type["erd"]
    assert erd_art.export_filename.endswith(".erd.drawio")
    assert erd_art.structured_data is not None
    parsed_xml = ET.fromstring(erd_art.content)
    assert parsed_xml.tag == "mxfile"
    assert "Active couriers: 142" in summary


@pytest.mark.asyncio
async def test_contextual_bpmn_edit_and_openapi_generation():
    prev_bpmn_structured = {
        "title": "Оформление заказа",
        "pools": [{"id": "p1", "name": "Магазин", "lanes": [{"id": "l1", "name": "Система"}]}],
        "nodes": [
            {"id": "n1", "type": "start_event", "label": "Старт", "lane_id": "l1"},
            {"id": "n2", "type": "task", "label": "Оплата", "lane_id": "l1"},
            {"id": "n3", "type": "end_event", "label": "Готово", "lane_id": "l1"},
        ],
        "edges": [
            {"id": "e1", "source_id": "n1", "target_id": "n2"},
            {"id": "e2", "source_id": "n2", "target_id": "n3"},
        ],
    }

    fake_llm = FakeLLMProvider(
        {
            "BPMNGraph": {
                "title": "Оформление заказа (с антифродом)",
                "pools": [{"id": "p1", "name": "Магазин", "lanes": [{"id": "l1", "name": "Система"}]}],
                "nodes": [
                    {"id": "n1", "type": "start_event", "label": "Старт", "lane_id": "l1"},
                    {"id": "n_af", "type": "task", "label": "Проверка антифродом", "lane_id": "l1"},
                    {"id": "n2", "type": "task", "label": "Оплата", "lane_id": "l1"},
                    {"id": "n3", "type": "end_event", "label": "Готово", "lane_id": "l1"},
                ],
                "edges": [
                    {"id": "e1", "source_id": "n1", "target_id": "n_af"},
                    {"id": "e2", "source_id": "n_af", "target_id": "n2"},
                    {"id": "e3", "source_id": "n2", "target_id": "n3"},
                ],
            },
            "OpenAPISpecDocument": {
                "title": "Orders API",
                "version": "1.0.0",
                "yaml_content": "openapi: 3.0.3\ninfo:\n  title: Orders API\n  version: 1.0.0\npaths:\n  /v1/orders:\n    post:\n      summary: Create order\n",
                "endpoints_summary": [
                    {"method": "POST", "path": "/v1/orders", "summary": "Create order", "tags": ["Orders"]}
                ],
            },
        }
    )

    pipeline = AnalystPipeline(llm_provider=fake_llm)
    decision = AnalystIntentDecision(
        actions=["generate_bpmn", "generate_api_spec"],
        edit_target_artifact_id="art_prev0001",
        language="Russian",
    )

    artifacts, _, _ = await pipeline.run(
        query="Добавь в эту BPMN-диаграмму шаг проверки антифродом и сгенерируй OpenAPI",
        decision=decision,
        history_artifacts=[
            {
                "id": "art_prev0001",
                "type": "bpmn",
                "title": "Оформление заказа",
                "structured_data": prev_bpmn_structured,
            }
        ],
    )

    # Confirm previous BPMN JSON was injected into prompt for contextual refinement
    bpmn_prompts = [p for name, p in fake_llm.recorded_prompts if name == "BPMNGraph"]
    assert any("Existing artifact JSON to modify" in p and "Оплата" in p for p in bpmn_prompts)

    by_type = {a.type: a for a in artifacts}
    assert "Проверка антифродом" in by_type["bpmn"].content
    assert ET.fromstring(by_type["bpmn"].content).tag == "mxfile"

    openapi_art = by_type["openapi"]
    assert openapi_art.export_filename == "openapi.yaml"
    parsed_yaml = yaml.safe_load(openapi_art.content)
    assert parsed_yaml["openapi"] == "3.0.3"
