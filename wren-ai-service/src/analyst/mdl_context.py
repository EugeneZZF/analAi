"""MDL (mdl.json) caching and schema context formatting for AI Systems Analyst agents."""

from __future__ import annotations

import json
import logging
from typing import Any, Optional

logger = logging.getLogger("wren-ai-service")


class MDLCache:
    """In-memory cache of the latest deployed mdl.json per project_id and mdl_hash."""

    def __init__(self) -> None:
        self._by_hash: dict[str, dict[str, Any]] = {}
        self._by_project: dict[str, dict[str, Any]] = {}

    def put(
        self,
        mdl_raw: str | dict[str, Any],
        project_id: Optional[str] = None,
        mdl_hash: Optional[str] = None,
    ) -> Optional[dict[str, Any]]:
        parsed = _parse_json_maybe(mdl_raw)
        if not isinstance(parsed, dict):
            return None
        if mdl_hash:
            self._by_hash[mdl_hash] = parsed
        if project_id:
            self._by_project[project_id] = parsed
        return parsed

    def get(
        self,
        project_id: Optional[str] = None,
        mdl_hash: Optional[str] = None,
    ) -> Optional[dict[str, Any]]:
        if mdl_hash and mdl_hash in self._by_hash:
            return self._by_hash[mdl_hash]
        if project_id and project_id in self._by_project:
            return self._by_project[project_id]
        return None


def _parse_json_maybe(raw: str | dict[str, Any] | None) -> Optional[dict[str, Any]]:
    if raw is None:
        return None
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            loaded = json.loads(raw)
            return loaded if isinstance(loaded, dict) else None
        except Exception:
            return None
    return None


def format_mdl_summary(mdl: Optional[dict[str, Any]]) -> str:
    """Format an mdl.json dictionary into a compact, accurate schema specification for LLM prompts."""
    if not mdl:
        return ""

    lines: list[str] = []
    models = mdl.get("models") or []
    if models:
        lines.append("### Existing Tables (from mdl.json):")
        for model in models:
            name = model.get("name", "unknown_table")
            pk = model.get("primaryKey")
            desc = (model.get("properties") or {}).get("description", "")
            header = f"- **{name}**" + (f" — {desc}" if desc else "")
            lines.append(header)
            for col in model.get("columns") or []:
                col_name = col.get("name", "")
                col_type = col.get("type", "VARCHAR")
                if col.get("relationship"):
                    continue
                flags = []
                if pk and col_name == pk:
                    flags.append("PK")
                if col.get("notNull"):
                    flags.append("NOT NULL")
                flag_str = f" [{', '.join(flags)}]" if flags else ""
                lines.append(f"  - `{col_name}`: {col_type}{flag_str}")

    relationships = mdl.get("relationships") or []
    if relationships:
        lines.append("")
        lines.append("### Existing Relationships (from mdl.json):")
        for rel in relationships:
            rel_name = rel.get("name", "")
            rel_models = rel.get("models") or []
            join_type = rel.get("joinType", "")
            condition = rel.get("condition", "")
            lines.append(
                f"- `{rel_name}` ({' <-> '.join(rel_models)}, {join_type}): `{condition}`"
            )

    views = mdl.get("views") or []
    if views:
        lines.append("")
        lines.append("### Existing Views:")
        for view in views:
            lines.append(f"- `{view.get('name', 'view')}`")

    return "\n".join(lines).strip()


async def resolve_mdl_context(
    mdl_input: str | dict[str, Any] | None = None,
    project_id: Optional[str] = None,
    mdl_hash: Optional[str] = None,
    mdl_cache: Optional[MDLCache] = None,
    db_schema_retrieval_pipeline: Any = None,
    query: str = "",
) -> str:
    """Resolve semantic model context from request MDL -> MDLCache -> Qdrant retrieval fallback."""
    parsed = _parse_json_maybe(mdl_input)
    if parsed:
        if mdl_cache is not None:
            mdl_cache.put(parsed, project_id=project_id, mdl_hash=mdl_hash)
        summary = format_mdl_summary(parsed)
        if summary:
            return summary

    if mdl_cache is not None:
        cached = mdl_cache.get(project_id=project_id, mdl_hash=mdl_hash)
        if cached:
            summary = format_mdl_summary(cached)
            if summary:
                return summary

    if db_schema_retrieval_pipeline is not None and query:
        try:
            retrieval_res = await db_schema_retrieval_pipeline.run(
                query=query,
                project_id=project_id,
            )
            docs = (retrieval_res or {}).get("construct_retrieval_results", {}).get(
                "retrieval_results", []
            )
            ddls = [d.get("table_ddl", "") for d in docs if isinstance(d, dict) and d.get("table_ddl")]
            if ddls:
                return "### Existing Tables (retrieved from semantic index):\n" + "\n\n".join(ddls)
        except Exception as exc:
            logger.warning(f"Fallback db_schema_retrieval for analyst MDL context failed: {exc}")

    return ""
