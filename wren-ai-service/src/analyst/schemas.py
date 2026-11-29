"""Pydantic v2 schemas for AI Business & Systems Analyst artifacts and routing."""

from __future__ import annotations

import re
import uuid
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

ArtifactType = Literal[
    "brd",
    "srs",
    "user_stories",
    "use_cases",
    "bpmn",
    "erd",
    "openapi",
]

AnalystAction = Literal[
    "bi_query",
    "generate_brd",
    "generate_srs",
    "generate_user_stories",
    "generate_use_cases",
    "generate_bpmn",
    "generate_erd",
    "generate_api_spec",
]


def generate_artifact_id() -> str:
    return f"art_{uuid.uuid4().hex[:8]}"


def slugify_filename(title: str, default: str = "artifact") -> str:
    """Create a filesystem-safe ASCII/Unicode filename stem from a title."""
    cleaned = re.sub(r"[^\w\s-]", "", title.strip().lower(), flags=re.UNICODE)
    cleaned = re.sub(r"[-\s]+", "_", cleaned).strip("_")
    return cleaned[:48] or default


# ---------------------------------------------------------------------------
# Unified Artifact Payload (Backend <-> Frontend Contract)
# ---------------------------------------------------------------------------


class ArtifactPayload(BaseModel):
    id: str = Field(default_factory=generate_artifact_id)
    type: ArtifactType
    title: str
    content: str
    structured_data: Optional[dict[str, Any]] = None
    export_filename: str
    metadata: dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# Intent Router Decision
# ---------------------------------------------------------------------------


class AnalystIntentDecision(BaseModel):
    actions: list[AnalystAction] = Field(
        default_factory=lambda: ["bi_query"],
        description="Ordered list of actions required to fulfill the user's request.",
    )
    is_hybrid: bool = Field(
        default=False,
        description="True when both BI SQL data retrieval and analyst artifact generation are needed.",
    )
    edit_target_artifact_id: Optional[str] = Field(
        default=None,
        description="ID of a previous artifact from thread history if the user asks to refine/edit it.",
    )
    reasoning: str = Field(
        default="",
        description="Short explanation of why these actions were chosen.",
    )
    language: str = Field(
        default="English",
        description="Target language matching the user's request.",
    )


# ---------------------------------------------------------------------------
# 1. ERD Graph Schema (Strict Graph JSON -> Auto-Layout -> Draw.io XML)
# ---------------------------------------------------------------------------


CardinalityType = Literal["1:1", "1:N", "N:1", "M:N"]


class ERDColumn(BaseModel):
    name: str
    data_type: str = "VARCHAR"
    is_pk: bool = False
    is_fk: bool = False
    nullable: bool = True
    description: Optional[str] = None


class ERDEntity(BaseModel):
    id: str
    name: str
    description: Optional[str] = None
    is_new: bool = Field(
        default=False,
        description="True if this table is newly proposed relative to the existing mdl.json.",
    )
    columns: list[ERDColumn] = Field(default_factory=list)


class ERDRelation(BaseModel):
    id: str = Field(default_factory=lambda: f"rel_{uuid.uuid4().hex[:6]}")
    source_entity_id: str
    target_entity_id: str
    source_column: Optional[str] = None
    target_column: Optional[str] = None
    cardinality: CardinalityType = "1:N"
    label: Optional[str] = None


class ERDGraph(BaseModel):
    title: str
    entities: list[ERDEntity] = Field(default_factory=list)
    relations: list[ERDRelation] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# 2. BPMN Graph Schema (Strict Graph JSON -> Auto-Layout -> Draw.io XML)
# ---------------------------------------------------------------------------


BPMNNodeType = Literal[
    "start_event",
    "task",
    "exclusive_gateway",
    "parallel_gateway",
    "end_event",
]


class BPMNLane(BaseModel):
    id: str
    name: str


class BPMNPool(BaseModel):
    id: str
    name: str
    lanes: list[BPMNLane] = Field(default_factory=list)


class BPMNNode(BaseModel):
    id: str
    type: BPMNNodeType
    label: str
    lane_id: str
    description: Optional[str] = None


class BPMNEdge(BaseModel):
    id: str = Field(default_factory=lambda: f"edge_{uuid.uuid4().hex[:6]}")
    source_id: str
    target_id: str
    label: Optional[str] = None


class BPMNGraph(BaseModel):
    title: str
    pools: list[BPMNPool] = Field(default_factory=list)
    nodes: list[BPMNNode] = Field(default_factory=list)
    edges: list[BPMNEdge] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# 3. BRD (Business Requirements Document)
# ---------------------------------------------------------------------------


class Stakeholder(BaseModel):
    role: str
    responsibility: str


class RequirementItem(BaseModel):
    id: str = Field(default_factory=lambda: f"REQ-{uuid.uuid4().hex[:4].upper()}")
    title: str
    description: str
    priority: Literal["Must", "Should", "Could", "Won't"] = "Must"


class BRDDocument(BaseModel):
    title: str
    executive_summary: str
    business_objectives: list[str] = Field(default_factory=list)
    stakeholders: list[Stakeholder] = Field(default_factory=list)
    scope_in: list[str] = Field(default_factory=list)
    scope_out: list[str] = Field(default_factory=list)
    business_requirements: list[RequirementItem] = Field(default_factory=list)
    kpis_and_metrics: list[str] = Field(default_factory=list)
    risks_and_assumptions: list[str] = Field(default_factory=list)

    def to_markdown(self) -> str:
        lines: list[str] = [f"# {self.title}", "", self.executive_summary, ""]
        if self.business_objectives:
            lines += ["## Business Objectives", *[f"- {o}" for o in self.business_objectives], ""]
        if self.stakeholders:
            lines += ["## Stakeholders", "| Role | Responsibility |", "| --- | --- |"]
            for s in self.stakeholders:
                lines.append(f"| {s.role} | {s.responsibility} |")
            lines.append("")
        if self.scope_in or self.scope_out:
            lines.append("## Scope")
            if self.scope_in:
                lines += ["### In Scope", *[f"- {item}" for item in self.scope_in], ""]
            if self.scope_out:
                lines += ["### Out of Scope", *[f"- {item}" for item in self.scope_out], ""]
        if self.business_requirements:
            lines += ["## Business Requirements", "| ID | Priority | Title | Description |", "| --- | --- | --- | --- |"]
            for r in self.business_requirements:
                lines.append(f"| {r.id} | {r.priority} | {r.title} | {r.description} |")
            lines.append("")
        if self.kpis_and_metrics:
            lines += ["## KPIs & Success Metrics", *[f"- {m}" for m in self.kpis_and_metrics], ""]
        if self.risks_and_assumptions:
            lines += ["## Risks & Assumptions", *[f"- {r}" for r in self.risks_and_assumptions], ""]
        return "\n".join(lines).strip() + "\n"


# ---------------------------------------------------------------------------
# 4. SRS (Software Requirements Specification)
# ---------------------------------------------------------------------------


class SRSDocument(BaseModel):
    title: str
    introduction: str
    system_overview: str
    functional_requirements: list[RequirementItem] = Field(default_factory=list)
    non_functional_requirements: list[RequirementItem] = Field(default_factory=list)
    data_requirements: list[str] = Field(default_factory=list)
    integrations: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)

    def to_markdown(self) -> str:
        lines: list[str] = [
            f"# {self.title}",
            "",
            "## 1. Introduction",
            self.introduction,
            "",
            "## 2. System Overview",
            self.system_overview,
            "",
        ]
        if self.functional_requirements:
            lines += ["## 3. Functional Requirements", "| ID | Priority | Title | Description |", "| --- | --- | --- | --- |"]
            for r in self.functional_requirements:
                lines.append(f"| {r.id} | {r.priority} | {r.title} | {r.description} |")
            lines.append("")
        if self.non_functional_requirements:
            lines += ["## 4. Non-Functional Requirements", "| ID | Priority | Title | Description |", "| --- | --- | --- | --- |"]
            for r in self.non_functional_requirements:
                lines.append(f"| {r.id} | {r.priority} | {r.title} | {r.description} |")
            lines.append("")
        if self.data_requirements:
            lines += ["## 5. Data & MDL Requirements", *[f"- {d}" for d in self.data_requirements], ""]
        if self.integrations:
            lines += ["## 6. External Integrations", *[f"- {i}" for i in self.integrations], ""]
        if self.constraints:
            lines += ["## 7. Constraints & Assumptions", *[f"- {c}" for c in self.constraints], ""]
        return "\n".join(lines).strip() + "\n"


# ---------------------------------------------------------------------------
# 5. User Stories
# ---------------------------------------------------------------------------


class UserStory(BaseModel):
    id: str = Field(default_factory=lambda: f"US-{uuid.uuid4().hex[:4].upper()}")
    role: str
    goal: str
    benefit: str
    acceptance_criteria: list[str] = Field(default_factory=list)
    priority: Literal["High", "Medium", "Low"] = "Medium"
    story_points: Optional[int] = None


class UserStoriesDocument(BaseModel):
    title: str
    epic: str
    stories: list[UserStory] = Field(default_factory=list)

    def to_markdown(self) -> str:
        lines: list[str] = [f"# {self.title}", "", f"**Epic:** {self.epic}", ""]
        for s in self.stories:
            sp = f" | **SP:** {s.story_points}" if s.story_points is not None else ""
            lines += [
                f"## {s.id} ({s.priority}{sp})",
                f"> As a **{s.role}**, I want **{s.goal}**, so that **{s.benefit}**.",
                "",
            ]
            if s.acceptance_criteria:
                lines += ["**Acceptance Criteria:**", *[f"- [ ] {ac}" for ac in s.acceptance_criteria], ""]
        return "\n".join(lines).strip() + "\n"


# ---------------------------------------------------------------------------
# 6. Use Cases
# ---------------------------------------------------------------------------


class UseCase(BaseModel):
    id: str = Field(default_factory=lambda: f"UC-{uuid.uuid4().hex[:4].upper()}")
    name: str
    actors: list[str] = Field(default_factory=list)
    preconditions: list[str] = Field(default_factory=list)
    main_flow: list[str] = Field(default_factory=list)
    alternative_flows: list[str] = Field(default_factory=list)
    postconditions: list[str] = Field(default_factory=list)
    exceptions: list[str] = Field(default_factory=list)


class UseCasesDocument(BaseModel):
    title: str
    system_name: str
    use_cases: list[UseCase] = Field(default_factory=list)

    def to_markdown(self) -> str:
        lines: list[str] = [f"# {self.title}", "", f"**System:** {self.system_name}", ""]
        for uc in self.use_cases:
            lines += [f"## {uc.id}: {uc.name}", ""]
            if uc.actors:
                lines.append(f"**Actors:** {', '.join(uc.actors)}")
                lines.append("")
            if uc.preconditions:
                lines += ["**Preconditions:**", *[f"- {p}" for p in uc.preconditions], ""]
            if uc.main_flow:
                lines += ["**Main Flow:**", *[f"{idx}. {step}" for idx, step in enumerate(uc.main_flow, 1)], ""]
            if uc.alternative_flows:
                lines += ["**Alternative Flows:**", *[f"- {a}" for a in uc.alternative_flows], ""]
            if uc.postconditions:
                lines += ["**Postconditions:**", *[f"- {p}" for p in uc.postconditions], ""]
            if uc.exceptions:
                lines += ["**Exceptions:**", *[f"- {e}" for e in uc.exceptions], ""]
        return "\n".join(lines).strip() + "\n"


# ---------------------------------------------------------------------------
# 7. OpenAPI Specification
# ---------------------------------------------------------------------------


class EndpointSummary(BaseModel):
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"]
    path: str
    summary: str
    tags: list[str] = Field(default_factory=list)


class OpenAPISpecDocument(BaseModel):
    title: str
    version: str = "1.0.0"
    description: str = ""
    yaml_content: str
    endpoints_summary: list[EndpointSummary] = Field(default_factory=list)
