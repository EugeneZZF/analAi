"""Semantic Intent Router for Analitik AI + AI Business & Systems Analyst."""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Optional, Type, TypeVar

from pydantic import BaseModel

from src.analyst.schemas import AnalystAction, AnalystIntentDecision

logger = logging.getLogger("ai-service")

TModel = TypeVar("TModel", bound=BaseModel)


def _extract_json_object(raw_text: str) -> str:
    """Extract a JSON object from raw LLM text (handling optional markdown code fences)."""
    text = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, flags=re.DOTALL)
    if fence_match:
        return fence_match.group(1).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return text[start : end + 1]
    return text


async def call_structured_llm(
    llm_provider: Any,
    system_prompt: str,
    user_prompt: str,
    schema_cls: Type[TModel],
    temperature: float = 0.1,
) -> TModel:
    """Invoke Analitik AI's configured LLMProvider with OpenAI JSON Schema structured output."""
    schema_dict = schema_cls.model_json_schema()
    schema_instruction = (
        "\n\nYou MUST return ONLY a valid JSON object strictly conforming to this JSON Schema:\n"
        + json.dumps(schema_dict, ensure_ascii=False)
    )
    generation_kwargs = {
        "temperature": temperature,
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": schema_cls.__name__,
                "schema": schema_dict,
            },
        },
    }
    generator = llm_provider.get_generator(
        system_prompt=system_prompt + schema_instruction,
        generation_kwargs=generation_kwargs,
    )
    result = await generator(prompt=user_prompt)
    replies = result.get("replies") or []
    if not replies:
        raise ValueError(f"Empty LLM reply when generating {schema_cls.__name__}")
    raw_json = _extract_json_object(str(replies[0]))
    data = json.loads(raw_json)
    return schema_cls.model_validate(data)


ROUTER_SYSTEM_PROMPT = """You are the Semantic Intent Router for Аналитик AI, a unified GenBI + AI Business & Systems Analyst platform.
Classify the user's message into one or more required actions from this exact set:
- "bi_query": Standard data analytics / Text-to-SQL question about metrics, revenue, counts, charts, or tables in the database.
- "generate_brd": Business Requirements Document (BRD), business goals, KPIs, stakeholders, scope.
- "generate_srs": Software Requirements Specification (SRS), functional & non-functional requirements, technical spec.
- "generate_user_stories": Agile User Stories with acceptance criteria.
- "generate_use_cases": Detailed Use Cases (actors, preconditions, main/alternative flows).
- "generate_bpmn": BPMN 2.0 business process diagram (swimlanes, tasks, gateways, events).
- "generate_erd": Entity-Relationship Diagram (database schema / tables / PK / FK / relations).
- "generate_api_spec": OpenAPI 3.0 YAML REST API specification.

Routing rules:
1. Pure BI/SQL questions (e.g. "What was revenue last month?", "Сколько активных пользователей?") -> actions=["bi_query"], is_hybrid=false.
2. Pure Analyst requests (e.g. "Спроектируй процесс возврата товара и нарисуй BPMN", "Create BRD and ERD for loyalty system") -> list the corresponding analyst actions (e.g. ["generate_bpmn"] or ["generate_brd", "generate_erd"]), is_hybrid=false.
3. Hybrid requests that ask to query real database numbers AND build a specification/diagram from them (e.g. "Посмотри сколько у нас активных курьеров и составь SRS для модуля доставки") -> include "bi_query" FIRST plus the analyst actions, and set is_hybrid=true.
4. Contextual refinement: If thread history contains previous artifacts and the user asks to modify one of them (e.g. "Добавь в эту BPMN-диаграмму шаг проверки антифродом" or "Добавь таблицу бонусов в ERD"), set edit_target_artifact_id to that artifact's id and include its matching action (e.g. ["generate_bpmn"] or ["generate_erd"]).
5. Detect the user's language (e.g. "Russian", "English") and return it in "language".
6. Output ONLY valid JSON matching the AnalystIntentDecision schema.
"""


def _detect_language(query: str, default_language: str = "English") -> str:
    if re.search(r"[а-яА-ЯёЁ]", query):
        return "Russian"
    return default_language or "English"


class AnalystRouter:
    """Fast LLM-backed intent router that decides whether a query goes to Analitik AI BI or Analyst."""

    def __init__(self, llm_provider: Any) -> None:
        self._llm_provider = llm_provider

    async def route(
        self,
        query: str,
        history_artifacts: Optional[list[dict[str, Any]]] = None,
        default_language: str = "English",
    ) -> AnalystIntentDecision:
        detected_lang = _detect_language(query, default_language)
        artifacts_summary = []
        for art in history_artifacts or []:
            if isinstance(art, dict) and art.get("id") and art.get("type"):
                artifacts_summary.append(
                    {
                        "id": art.get("id"),
                        "type": art.get("type"),
                        "title": art.get("title", ""),
                    }
                )

        user_prompt = (
            f"User message: {query}\n"
            f"Detected language: {detected_lang}\n"
            f"Previous artifacts in this thread: {json.dumps(artifacts_summary, ensure_ascii=False)}\n"
            "Return the AnalystIntentDecision JSON."
        )

        try:
            decision = await call_structured_llm(
                llm_provider=self._llm_provider,
                system_prompt=ROUTER_SYSTEM_PROMPT,
                user_prompt=user_prompt,
                schema_cls=AnalystIntentDecision,
                temperature=0.0,
            )
            if not decision.actions:
                decision.actions = ["bi_query"]
            # Normalize hybrid flag consistently
            has_bi = "bi_query" in decision.actions
            has_analyst = any(a != "bi_query" for a in decision.actions)
            decision.is_hybrid = has_bi and has_analyst
            if not decision.language:
                decision.language = detected_lang
            return decision
        except Exception as exc:
            logger.warning(f"AnalystRouter LLM classification failed, falling back to bi_query: {exc}")
            return AnalystIntentDecision(
                actions=["bi_query"],
                is_hybrid=False,
                reasoning="Fallback to default Analitik AI BI pipeline.",
                language=detected_lang,
            )

    @staticmethod
    def is_analyst_route(decision: AnalystIntentDecision) -> bool:
        """Return True if the decision requires any Systems Analyst artifact generation."""
        return any(action != "bi_query" for action in decision.actions)
