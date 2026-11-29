"""Wren Text-to-SQL tool wrapper for hybrid Business/Systems Analyst workflows."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Optional

logger = logging.getLogger("wren-ai-service")


@dataclass
class SQLMetricResult:
    sql: Optional[str] = None
    columns: list[str] = field(default_factory=list)
    rows: list[list[Any]] = field(default_factory=list)
    summary_text: str = ""
    error: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "sql": self.sql,
            "columns": self.columns,
            "rows": self.rows,
            "summary_text": self.summary_text,
            "error": self.error,
        }


class WrenTextToSQLTool:
    """Reuses Wren AI's existing retrieval, SQL generation, and SQL executor pipelines
    to enrich BRD/SRS documents with real database metrics on hybrid queries."""

    def __init__(
        self,
        db_schema_retrieval: Any = None,
        sql_generation: Any = None,
        sql_executor: Any = None,
    ) -> None:
        self._db_schema_retrieval = db_schema_retrieval
        self._sql_generation = sql_generation
        self._sql_executor = sql_executor

    async def run(
        self,
        query: str,
        project_id: Optional[str] = None,
        configuration: Any = None,
    ) -> SQLMetricResult:
        if self._db_schema_retrieval is None or self._sql_generation is None:
            return SQLMetricResult(
                error="Text-to-SQL pipelines are not configured in this environment."
            )

        try:
            retrieval_res = await self._db_schema_retrieval.run(
                query=query,
                project_id=project_id,
            )
            retrieval_docs = (retrieval_res or {}).get(
                "construct_retrieval_results", {}
            ).get("retrieval_results", [])
            if not retrieval_docs:
                return SQLMetricResult(error="No relevant tables found for metric query.")

            table_ddls = [
                doc["table_ddl"]
                for doc in retrieval_docs
                if isinstance(doc, dict) and doc.get("table_ddl")
            ]

            gen_kwargs: dict[str, Any] = {
                "query": query,
                "contexts": table_ddls,
                "project_id": project_id,
            }
            if configuration is not None:
                gen_kwargs["configuration"] = configuration

            sql_res = await self._sql_generation.run(**gen_kwargs)
            valid_result = (sql_res or {}).get("post_process", {}).get(
                "valid_generation_result", {}
            )
            sql = valid_result.get("sql")
            if not sql:
                return SQLMetricResult(error="Could not generate valid SQL for metric query.")

            columns: list[str] = []
            rows: list[list[Any]] = []
            if self._sql_executor is not None:
                try:
                    exec_res = await self._sql_executor.run(
                        sql=sql,
                        project_id=project_id,
                    )
                    data = (exec_res or {}).get("execute_sql", {}) or {}
                    columns = data.get("columns", []) or []
                    rows = (data.get("data", []) or [])[:20]
                except Exception as exec_exc:
                    logger.warning(f"WrenTextToSQLTool execution warning: {exec_exc}")

            summary_lines = [f"Executed SQL:\n```sql\n{sql}\n```"]
            if columns and rows:
                header = " | ".join(str(c) for c in columns)
                sep = " | ".join("---" for _ in columns)
                body = "\n".join(" | ".join(str(v) for v in row) for row in rows[:10])
                summary_lines.append(f"Query Results:\n| {header} |\n| {sep} |\n{body}")
            elif not rows:
                summary_lines.append("Query executed (or validated) with 0 preview rows returned.")

            return SQLMetricResult(
                sql=sql,
                columns=columns,
                rows=rows,
                summary_text="\n\n".join(summary_lines),
            )
        except Exception as exc:
            logger.warning(f"WrenTextToSQLTool failed safely: {exc}")
            return SQLMetricResult(error=str(exc))
