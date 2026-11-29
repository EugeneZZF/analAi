"""Unit tests for Stage 2: Analyst Pydantic schemas, Auto-Layout, and Draw.io XML Serializer."""

from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest

from src.analyst.drawio_serializer import serialize_bpmn_to_drawio, serialize_erd_to_drawio
from src.analyst.layout import (
    BPMN_LANE_HEADER_W,
    BPMN_POOL_HEADER_W,
    Box,
    compute_bpmn_layout,
    compute_erd_layout,
)
from src.analyst.schemas import (
    AnalystIntentDecision,
    ArtifactPayload,
    BPMNEdge,
    BPMNGraph,
    BPMNLane,
    BPMNNode,
    BPMNPool,
    BRDDocument,
    EndpointSummary,
    ERDColumn,
    ERDEntity,
    ERDGraph,
    ERDRelation,
    OpenAPISpecDocument,
    RequirementItem,
    SRSDocument,
    Stakeholder,
    UseCase,
    UseCasesDocument,
    UserStoriesDocument,
    UserStory,
    slugify_filename,
)


# ---------------------------------------------------------------------------
# Helpers for XML inspection
# ---------------------------------------------------------------------------


def _parse_mxcells(xml_str: str) -> tuple[ET.Element, dict[str, ET.Element], list[ET.Element]]:
    root_el = ET.fromstring(xml_str)
    assert root_el.tag == "mxfile"
    graph_root = root_el.find("./diagram/mxGraphModel/root")
    assert graph_root is not None
    cells_by_id: dict[str, ET.Element] = {}
    edges: list[ET.Element] = []
    for cell in graph_root.findall("mxCell"):
        cid = cell.attrib["id"]
        assert cid not in cells_by_id, f"Duplicate mxCell id: {cid}"
        cells_by_id[cid] = cell
        if cell.attrib.get("edge") == "1":
            edges.append(cell)
    return graph_root, cells_by_id, edges


def _cell_box(cell: ET.Element) -> Box:
    geom = cell.find("mxGeometry")
    assert geom is not None, f"Missing mxGeometry on cell {cell.attrib.get('id')}"
    return Box(
        x=float(geom.attrib["x"]),
        y=float(geom.attrib["y"]),
        width=float(geom.attrib["width"]),
        height=float(geom.attrib["height"]),
    )


def _assert_no_collisions(boxes: list[tuple[str, Box]]) -> None:
    for i in range(len(boxes)):
        id_a, box_a = boxes[i]
        for j in range(i + 1, len(boxes)):
            id_b, box_b = boxes[j]
            assert not box_a.intersects(box_b), (
                f"Bounding-box collision between {id_a} ({box_a}) and {id_b} ({box_b})"
            )


# ---------------------------------------------------------------------------
# 1. Pydantic Schemas & ArtifactPayload Tests
# ---------------------------------------------------------------------------


def test_artifact_payload_contract():
    payload = ArtifactPayload(
        type="bpmn",
        title="Процесс возврата товара",
        content="<mxfile></mxfile>",
        structured_data={"title": "Процесс возврата товара", "pools": [], "nodes": [], "edges": []},
        export_filename="order_return.bpmn.drawio",
    )
    assert payload.id.startswith("art_")
    assert len(payload.id) == 12
    assert payload.type == "bpmn"
    assert payload.export_filename == "order_return.bpmn.drawio"
    assert isinstance(payload.structured_data, dict)
    assert slugify_filename("Процесс возврата товара!") == "процесс_возврата_товара"


def test_all_document_schemas_and_markdown():
    brd = BRDDocument(
        title="Программа лояльности BRD",
        executive_summary="Запуск бонусной программы для удержания клиентов.",
        business_objectives=["Увеличить повторные заказы на 15%"],
        stakeholders=[Stakeholder(role="Product Owner", responsibility="Приоритизация бэклога")],
        scope_in=["Начисление баллов"],
        scope_out=["Партнерские переводы"],
        business_requirements=[
            RequirementItem(id="BR-1", title="Начисление кэшбэка", description="5% от суммы заказа", priority="Must")
        ],
        kpis_and_metrics=["Repeat Purchase Rate >= 35%"],
        risks_and_assumptions=["Фрод с мультиаккаунтами"],
    )
    md = brd.to_markdown()
    assert "# Программа лояльности BRD" in md
    assert "BR-1" in md

    srs = SRSDocument(
        title="Delivery Module SRS",
        introduction="Technical spec for courier dispatch.",
        system_overview="Microservice integrated with orders table.",
        functional_requirements=[
            RequirementItem(id="FR-1", title="Assign courier", description="Match nearest active courier")
        ],
        non_functional_requirements=[
            RequirementItem(id="NFR-1", title="Latency", description="P95 < 200ms", priority="Must")
        ],
        data_requirements=["orders.courier_id FK -> couriers.id"],
        integrations=["Maps Routing API"],
        constraints=["Must support PostgreSQL 15"],
    )
    assert "## 3. Functional Requirements" in srs.to_markdown()

    stories = UserStoriesDocument(
        title="Loyalty Stories",
        epic="Bonus Wallet",
        stories=[
            UserStory(
                id="US-1",
                role="Customer",
                goal="spend bonus points at checkout",
                benefit="I save money on orders",
                acceptance_criteria=["Discount <= 50% of cart total"],
                priority="High",
                story_points=5,
            )
        ],
    )
    assert "US-1" in stories.to_markdown()

    use_cases = UseCasesDocument(
        title="Return Flow Use Cases",
        system_name="E-Commerce Platform",
        use_cases=[
            UseCase(
                id="UC-1",
                name="Request Item Return",
                actors=["Customer", "Support Agent"],
                preconditions=["Order delivered within 14 days"],
                main_flow=["Customer opens order", "Customer submits return reason"],
                postconditions=["Return ticket created"],
            )
        ],
    )
    assert "UC-1: Request Item Return" in use_cases.to_markdown()

    openapi = OpenAPISpecDocument(
        title="Loyalty API",
        version="1.0.0",
        yaml_content="openapi: 3.0.3\ninfo:\n  title: Loyalty API\n  version: 1.0.0\npaths: {}\n",
        endpoints_summary=[
            EndpointSummary(method="POST", path="/v1/bonuses/accrue", summary="Accrue points", tags=["Bonuses"])
        ],
    )
    assert openapi.endpoints_summary[0].method == "POST"

    decision = AnalystIntentDecision(
        actions=["bi_query", "generate_srs"],
        is_hybrid=True,
        reasoning="User requested active couriers count and SRS based on it.",
        language="Russian",
    )
    assert decision.is_hybrid is True


# ---------------------------------------------------------------------------
# 2. BPMN Auto-Layout & Draw.io XML Serialization Tests
# ---------------------------------------------------------------------------


def _sample_bpmn_graph() -> BPMNGraph:
    return BPMNGraph(
        title="Процесс возврата товара",
        pools=[
            BPMNPool(
                id="p1",
                name="Обработка возврата",
                lanes=[
                    BPMNLane(id="l_customer", name="Клиент"),
                    BPMNLane(id="l_support", name="Поддержка"),
                    BPMNLane(id="l_warehouse", name="Склад"),
                ],
            )
        ],
        nodes=[
            BPMNNode(id="n1", type="start_event", label="Заявка на возврат", lane_id="l_customer"),
            BPMNNode(id="n2", type="task", label="Проверка сроков", lane_id="l_support"),
            BPMNNode(id="n3", type="exclusive_gateway", label="Срок <= 14 дней?", lane_id="l_support"),
            BPMNNode(id="n4", type="task", label="Отказ в возврате", lane_id="l_support"),
            BPMNNode(id="n5", type="parallel_gateway", label="Параллельный старт", lane_id="l_support"),
            BPMNNode(id="n6", type="task", label="Приемка товара", lane_id="l_warehouse"),
            BPMNNode(id="n7", type="task", label="Проверка качества", lane_id="l_warehouse"),
            BPMNNode(id="n8", type="task", label="Возврат средств", lane_id="l_support"),
            BPMNNode(id="n9", type="end_event", label="Возврат завершен", lane_id="l_customer"),
        ],
        edges=[
            BPMNEdge(id="e1", source_id="n1", target_id="n2"),
            BPMNEdge(id="e2", source_id="n2", target_id="n3"),
            BPMNEdge(id="e3", source_id="n3", target_id="n4", label="Нет"),
            BPMNEdge(id="e4", source_id="n3", target_id="n5", label="Да"),
            BPMNEdge(id="e5", source_id="n5", target_id="n6"),
            BPMNEdge(id="e6", source_id="n5", target_id="n7"),
            BPMNEdge(id="e7", source_id="n6", target_id="n8"),
            BPMNEdge(id="e8", source_id="n7", target_id="n8"),
            BPMNEdge(id="e9", source_id="n8", target_id="n9"),
            BPMNEdge(id="e10", source_id="n4", target_id="n9"),
            # Rework cycle edge (should not hang topological layout)
            BPMNEdge(id="e_cycle", source_id="n7", target_id="n2", label="Уточнение"),
            # Dangling edge (must be safely skipped to preserve referential integrity)
            BPMNEdge(id="e_bad", source_id="n8", target_id="non_existent_node"),
        ],
    )


def test_bpmn_xml_parse_styles_local_coords_collisions_and_integrity():
    graph = _sample_bpmn_graph()
    xml_str = serialize_bpmn_to_drawio(graph)

    _, cells, edges = _parse_mxcells(xml_str)

    # 1. Pool and lane hierarchy & styles
    pool_cell = cells["pool_p1"]
    assert pool_cell.attrib["parent"] == "1"
    assert "shape=swimlane;horizontal=0" in pool_cell.attrib["style"]
    pool_box = _cell_box(pool_cell)

    lane_cells = [cells["lane_l_customer"], cells["lane_l_support"], cells["lane_l_warehouse"]]
    lane_boxes: list[tuple[str, Box]] = []
    for lc in lane_cells:
        assert lc.attrib["parent"] == "pool_p1"
        assert "shape=swimlane;horizontal=0" in lc.attrib["style"]
        lbox = _cell_box(lc)
        assert lbox.x == BPMN_POOL_HEADER_W
        assert lbox.bottom <= pool_box.height + 0.1
        lane_boxes.append((lc.attrib["id"], lbox))
    _assert_no_collisions(lane_boxes)

    # 2. Local coordinates inside each lane & no sibling collisions
    nodes_by_lane: dict[str, list[tuple[str, Box]]] = {}
    for node in graph.nodes:
        cell = cells[f"node_{node.id}"]
        parent_lane_id = cell.attrib["parent"]
        assert parent_lane_id == f"lane_{node.lane_id}"
        lane_box = _cell_box(cells[parent_lane_id])
        nbox = _cell_box(cell)

        # Verify local coordinate bounds inside parent lane
        assert nbox.x >= BPMN_LANE_HEADER_W
        assert nbox.y >= 0
        assert nbox.right <= lane_box.width + 0.1
        assert nbox.bottom <= lane_box.height + 0.1

        nodes_by_lane.setdefault(parent_lane_id, []).append((cell.attrib["id"], nbox))

    for lane_id, sibling_boxes in nodes_by_lane.items():
        _assert_no_collisions(sibling_boxes)

    # 3. Node shape styles
    assert "ellipse" in cells["node_n1"].attrib["style"]
    assert "rounded=1" in cells["node_n2"].attrib["style"]
    assert "rhombus" in cells["node_n3"].attrib["style"]
    assert cells["node_n3"].attrib["value"].startswith("X")
    assert "rhombus" in cells["node_n5"].attrib["style"]
    assert cells["node_n5"].attrib["value"].startswith("+")
    assert "ellipse" in cells["node_n9"].attrib["style"]
    assert "strokeWidth=3" in cells["node_n9"].attrib["style"]

    # 4. Referential integrity & edge styles
    assert len(edges) == 11  # e_bad excluded
    for edge in edges:
        src = edge.attrib["source"]
        tgt = edge.attrib["target"]
        assert src in cells and cells[src].attrib.get("vertex") == "1"
        assert tgt in cells and cells[tgt].attrib.get("vertex") == "1"
        style = edge.attrib["style"]
        assert "edgeStyle=orthogonalEdgeStyle" in style
        assert "rounded=1" in style
        assert "jettySize=auto" in style
        assert "orthogonalLoop=1" in style


def test_bpmn_fallback_when_pools_empty_or_unknown_lane():
    graph = BPMNGraph(
        title="Minimal Process",
        pools=[],
        nodes=[
            BPMNNode(id="s", type="start_event", label="Start", lane_id="missing_lane"),
            BPMNNode(id="t", type="task", label="Do Work", lane_id="missing_lane"),
            BPMNNode(id="e", type="end_event", label="End", lane_id="missing_lane"),
        ],
        edges=[
            BPMNEdge(id="e1", source_id="s", target_id="t"),
            BPMNEdge(id="e2", source_id="t", target_id="e"),
        ],
    )
    layout = compute_bpmn_layout(graph)
    assert len(layout.pools) == 1
    assert len(layout.pools[0].lanes) == 1
    xml_str = serialize_bpmn_to_drawio(graph)
    _, cells, edges = _parse_mxcells(xml_str)
    assert len(edges) == 2
    for edge in edges:
        assert edge.attrib["source"] in cells
        assert edge.attrib["target"] in cells


# ---------------------------------------------------------------------------
# 3. ERD Auto-Layout & Draw.io XML Serialization Tests
# ---------------------------------------------------------------------------


def _sample_erd_graph() -> ERDGraph:
    return ERDGraph(
        title="Система лояльности ERD",
        entities=[
            ERDEntity(
                id="users",
                name="users",
                is_new=False,
                columns=[
                    ERDColumn(name="id", data_type="BIGINT", is_pk=True, nullable=False),
                    ERDColumn(name="email", data_type="VARCHAR(255)", nullable=False),
                ],
            ),
            ERDEntity(
                id="orders",
                name="orders",
                is_new=False,
                columns=[
                    ERDColumn(name="id", data_type="BIGINT", is_pk=True, nullable=False),
                    ERDColumn(name="user_id", data_type="BIGINT", is_fk=True, nullable=False),
                    ERDColumn(name="total_amount", data_type="DECIMAL(12,2)", nullable=False),
                ],
            ),
            ERDEntity(
                id="loyalty_accounts",
                name="loyalty_accounts",
                is_new=True,
                columns=[
                    ERDColumn(name="id", data_type="BIGINT", is_pk=True, nullable=False),
                    ERDColumn(name="user_id", data_type="BIGINT", is_fk=True, nullable=False),
                    ERDColumn(name="balance", data_type="INT", nullable=False),
                    ERDColumn(name="tier_id", data_type="INT", is_fk=True),
                ],
            ),
            ERDEntity(
                id="loyalty_tiers",
                name="loyalty_tiers",
                is_new=True,
                columns=[
                    ERDColumn(name="id", data_type="INT", is_pk=True, nullable=False),
                    ERDColumn(name="name", data_type="VARCHAR(64)", nullable=False),
                    ERDColumn(name="cashback_pct", data_type="DECIMAL(5,2)", nullable=False),
                ],
            ),
            ERDEntity(
                id="bonus_transactions",
                name="bonus_transactions",
                is_new=True,
                columns=[
                    ERDColumn(name="id", data_type="BIGINT", is_pk=True, nullable=False),
                    ERDColumn(name="account_id", data_type="BIGINT", is_fk=True, nullable=False),
                    ERDColumn(name="order_id", data_type="BIGINT", is_fk=True),
                    ERDColumn(name="delta", data_type="INT", nullable=False),
                ],
            ),
            ERDEntity(
                id="promo_campaigns",
                name="promo_campaigns",
                is_new=True,
                columns=[
                    ERDColumn(name="id", data_type="INT", is_pk=True, nullable=False),
                    ERDColumn(name="code", data_type="VARCHAR(32)", nullable=False),
                ],
            ),
            # Disconnected audit table to test multi-component layout
            ERDEntity(
                id="audit_logs",
                name="audit_logs",
                is_new=False,
                columns=[
                    ERDColumn(name="id", data_type="BIGINT", is_pk=True, nullable=False),
                    ERDColumn(name="payload", data_type="JSONB"),
                ],
            ),
        ],
        relations=[
            ERDRelation(id="r1", source_entity_id="users", target_entity_id="orders", cardinality="1:N"),
            ERDRelation(id="r2", source_entity_id="users", target_entity_id="loyalty_accounts", cardinality="1:1"),
            ERDRelation(id="r3", source_entity_id="loyalty_tiers", target_entity_id="loyalty_accounts", cardinality="1:N"),
            ERDRelation(id="r4", source_entity_id="loyalty_accounts", target_entity_id="bonus_transactions", cardinality="1:N"),
            ERDRelation(id="r5", source_entity_id="orders", target_entity_id="bonus_transactions", cardinality="1:N"),
            ERDRelation(id="r6", source_entity_id="promo_campaigns", target_entity_id="loyalty_accounts", cardinality="M:N"),
            # Dangling relation (must be skipped safely)
            ERDRelation(id="r_bad", source_entity_id="users", target_entity_id="ghost_table", cardinality="1:N"),
        ],
    )


def test_erd_xml_parse_styles_collisions_crows_foot_and_integrity():
    graph = _sample_erd_graph()
    xml_str = serialize_erd_to_drawio(graph)

    _, cells, edges = _parse_mxcells(xml_str)

    # 1. Verify tables, styling (is_new vs existing), rows, and zero collisions
    table_boxes: list[tuple[str, Box]] = []
    for ent in graph.entities:
        tid = f"table_{ent.id}"
        tcell = cells[tid]
        assert tcell.attrib["parent"] == "1"
        style = tcell.attrib["style"]
        assert "shape=table;startSize=30;container=1;collapsible=1;childLayout=tableLayout" in style
        if ent.is_new:
            assert "fillColor=#d5e8d4" in style
            assert "strokeColor=#82b366" in style
        else:
            assert "fillColor=#dae8fc" in style
            assert "strokeColor=#6c8ebf" in style

        table_boxes.append((tid, _cell_box(tcell)))

        # Verify tableRow children and PK/FK badges
        for row_idx, col in enumerate(ent.columns):
            row_id = f"{tid}_row_{row_idx}"
            rcell = cells[row_id]
            assert rcell.attrib["parent"] == tid
            assert "shape=tableRow" in rcell.attrib["style"]
            key_cell = cells[f"{row_id}_key"]
            if col.is_pk:
                assert "PK" in key_cell.attrib["value"]
            if col.is_fk:
                assert "FK" in key_cell.attrib["value"]

    _assert_no_collisions(table_boxes)

    # 2. Verify referential integrity & Crow's Foot notation
    assert len(edges) == 6  # r_bad omitted
    edge_by_id = {e.attrib["id"]: e for e in edges}
    for edge in edges:
        src = edge.attrib["source"]
        tgt = edge.attrib["target"]
        assert src in cells and cells[src].attrib.get("vertex") == "1"
        assert tgt in cells and cells[tgt].attrib.get("vertex") == "1"

    assert "startArrow=ERone" in edge_by_id["rel_r1"].attrib["style"]
    assert "endArrow=ERmany" in edge_by_id["rel_r1"].attrib["style"]
    assert "startArrow=ERone" in edge_by_id["rel_r2"].attrib["style"]
    assert "endArrow=ERone" in edge_by_id["rel_r2"].attrib["style"]
    assert "startArrow=ERmany" in edge_by_id["rel_r6"].attrib["style"]
    assert "endArrow=ERmany" in edge_by_id["rel_r6"].attrib["style"]


def test_erd_large_star_schema_no_collisions():
    """Hub table connected to 10 satellite tables must spill columns without overlap."""
    entities = [
        ERDEntity(
            id="fact_orders",
            name="fact_orders",
            columns=[ERDColumn(name="id", data_type="BIGINT", is_pk=True)],
        )
    ]
    relations = []
    for i in range(10):
        dim_id = f"dim_{i}"
        entities.append(
            ERDEntity(
                id=dim_id,
                name=f"dim_table_{i}",
                is_new=(i % 2 == 0),
                columns=[
                    ERDColumn(name="id", data_type="INT", is_pk=True),
                    ERDColumn(name="name", data_type="VARCHAR"),
                ],
            )
        )
        relations.append(
            ERDRelation(id=f"rel_{i}", source_entity_id="fact_orders", target_entity_id=dim_id, cardinality="N:1")
        )

    layout = compute_erd_layout(ERDGraph(title="Star Schema", entities=entities, relations=relations))
    _assert_no_collisions([(e.entity.id, e.box) for e in layout.entities])
