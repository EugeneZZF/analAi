"""Deterministic Draw.io (<mxfile>) XML Serializer for BPMN and ERD graphs."""

from __future__ import annotations

import xml.etree.ElementTree as ET

from src.analyst.layout import compute_bpmn_layout, compute_erd_layout
from src.analyst.schemas import BPMNGraph, BPMNNode, ERDGraph


def _create_mxfile_skeleton(diagram_id: str, diagram_name: str) -> tuple[ET.Element, ET.Element]:
    mxfile = ET.Element(
        "mxfile",
        {
            "host": "app.diagrams.net",
            "agent": "AnalitikAI-Analyst",
            "version": "24.7.17",
        },
    )
    diagram = ET.SubElement(mxfile, "diagram", {"id": diagram_id, "name": diagram_name})
    model = ET.SubElement(
        diagram,
        "mxGraphModel",
        {
            "dx": "1422",
            "dy": "794",
            "grid": "1",
            "gridSize": "10",
            "guides": "1",
            "tooltips": "1",
            "connect": "1",
            "arrows": "1",
            "fold": "1",
            "page": "1",
            "pageScale": "1",
            "pageWidth": "1600",
            "pageHeight": "1000",
            "math": "0",
            "shadow": "0",
        },
    )
    root = ET.SubElement(model, "root")
    ET.SubElement(root, "mxCell", {"id": "0"})
    ET.SubElement(root, "mxCell", {"id": "1", "parent": "0"})
    return mxfile, root


def _add_geometry(
    cell: ET.Element,
    x: float,
    y: float,
    width: float,
    height: float,
    relative: bool = False,
) -> ET.Element:
    attrs = {
        "x": str(x),
        "y": str(y),
        "width": str(width),
        "height": str(height),
        "as": "geometry",
    }
    if relative:
        attrs["relative"] = "1"
    return ET.SubElement(cell, "mxGeometry", attrs)


def _serialize_xml(mxfile: ET.Element) -> str:
    ET.indent(mxfile, space="  ")
    return ET.tostring(mxfile, encoding="unicode", xml_declaration=False)


# ---------------------------------------------------------------------------
# BPMN Draw.io XML Serializer
# ---------------------------------------------------------------------------

_BPMN_POOL_STYLE = (
    "shape=swimlane;horizontal=0;whiteSpace=wrap;html=1;startSize=36;"
    "fillColor=#f5f5f5;strokeColor=#666666;fontColor=#333333;fontStyle=1;"
)
_BPMN_LANE_STYLE = (
    "shape=swimlane;horizontal=0;whiteSpace=wrap;html=1;startSize=30;"
    "fillColor=#ffffff;strokeColor=#999999;fontColor=#333333;"
)
_BPMN_EDGE_STYLE = (
    "edgeStyle=orthogonalEdgeStyle;rounded=1;jettySize=auto;orthogonalLoop=1;"
    "html=1;endArrow=classic;endFill=1;strokeColor=#333333;"
)


def _bpmn_node_style_and_value(node: BPMNNode) -> tuple[str, str]:
    if node.type == "start_event":
        return (
            "ellipse;whiteSpace=wrap;html=1;aspect=fixed;"
            "fillColor=#d5e8d4;strokeColor=#82b366;strokeWidth=2;verticalLabelPosition=bottom;verticalAlign=top;",
            node.label,
        )
    if node.type == "end_event":
        return (
            "ellipse;whiteSpace=wrap;html=1;aspect=fixed;"
            "fillColor=#f8cecc;strokeColor=#b85450;strokeWidth=3;verticalLabelPosition=bottom;verticalAlign=top;",
            node.label,
        )
    if node.type == "exclusive_gateway":
        value = f"X\n{node.label}" if node.label else "X"
        return (
            "rhombus;whiteSpace=wrap;html=1;"
            "fillColor=#fff2cc;strokeColor=#d6b656;fontStyle=1;fontSize=12;",
            value,
        )
    if node.type == "parallel_gateway":
        value = f"+\n{node.label}" if node.label else "+"
        return (
            "rhombus;whiteSpace=wrap;html=1;"
            "fillColor=#fff2cc;strokeColor=#d6b656;fontStyle=1;fontSize=12;",
            value,
        )
    # Default: task
    return (
        "rounded=1;whiteSpace=wrap;html=1;arcSize=12;"
        "fillColor=#dae8fc;strokeColor=#6c8ebf;fontColor=#1a1a1a;",
        node.label,
    )


def serialize_bpmn_to_drawio(graph: BPMNGraph) -> str:
    """Convert a BPMNGraph into a valid Draw.io <mxfile> XML string."""
    layout = compute_bpmn_layout(graph)
    mxfile, root = _create_mxfile_skeleton("bpmn-diagram", graph.title or "BPMN Diagram")

    node_cell_id_map: dict[str, str] = {}

    for pool_layout in layout.pools:
        pool_cell_id = f"pool_{pool_layout.pool.id}"
        pool_cell = ET.SubElement(
            root,
            "mxCell",
            {
                "id": pool_cell_id,
                "value": pool_layout.pool.name,
                "style": _BPMN_POOL_STYLE,
                "vertex": "1",
                "parent": "1",
            },
        )
        _add_geometry(
            pool_cell,
            pool_layout.box.x,
            pool_layout.box.y,
            pool_layout.box.width,
            pool_layout.box.height,
        )

        for lane_layout in pool_layout.lanes:
            lane_cell_id = f"lane_{lane_layout.lane.id}"
            lane_cell = ET.SubElement(
                root,
                "mxCell",
                {
                    "id": lane_cell_id,
                    "value": lane_layout.lane.name,
                    "style": _BPMN_LANE_STYLE,
                    "vertex": "1",
                    "parent": pool_cell_id,
                },
            )
            _add_geometry(
                lane_cell,
                lane_layout.box.x,
                lane_layout.box.y,
                lane_layout.box.width,
                lane_layout.box.height,
            )

            for node_layout in lane_layout.nodes:
                cell_id = f"node_{node_layout.node.id}"
                node_cell_id_map[node_layout.node.id] = cell_id
                style, value = _bpmn_node_style_and_value(node_layout.node)
                node_cell = ET.SubElement(
                    root,
                    "mxCell",
                    {
                        "id": cell_id,
                        "value": value,
                        "style": style,
                        "vertex": "1",
                        "parent": lane_cell_id,
                    },
                )
                # Local coordinates relative to parent lane
                _add_geometry(
                    node_cell,
                    node_layout.box.x,
                    node_layout.box.y,
                    node_layout.box.width,
                    node_layout.box.height,
                )

    for idx, edge in enumerate(graph.edges):
        src_cell_id = node_cell_id_map.get(edge.source_id)
        tgt_cell_id = node_cell_id_map.get(edge.target_id)
        if not src_cell_id or not tgt_cell_id:
            continue
        edge_cell = ET.SubElement(
            root,
            "mxCell",
            {
                "id": f"edge_{edge.id or idx}",
                "value": edge.label or "",
                "style": _BPMN_EDGE_STYLE,
                "edge": "1",
                "parent": "1",
                "source": src_cell_id,
                "target": tgt_cell_id,
            },
        )
        ET.SubElement(edge_cell, "mxGeometry", {"relative": "1", "as": "geometry"})

    return _serialize_xml(mxfile)


# ---------------------------------------------------------------------------
# ERD Draw.io XML Serializer
# ---------------------------------------------------------------------------

_ERD_TABLE_EXISTING_STYLE = (
    "shape=table;startSize=30;container=1;collapsible=1;childLayout=tableLayout;"
    "fixedRows=1;rowLines=0;fontStyle=1;align=center;resizeLast=1;html=1;"
    "fillColor=#dae8fc;strokeColor=#6c8ebf;"
)
_ERD_TABLE_NEW_STYLE = (
    "shape=table;startSize=30;container=1;collapsible=1;childLayout=tableLayout;"
    "fixedRows=1;rowLines=0;fontStyle=1;align=center;resizeLast=1;html=1;"
    "fillColor=#d5e8d4;strokeColor=#82b366;"
)
_ERD_ROW_STYLE = (
    "shape=tableRow;horizontal=0;startSize=0;swimlaneHead=0;swimlaneBody=0;"
    "fillColor=none;collapsible=0;dropTarget=0;points=[[0,0.5],[1,0.5]];"
    "portConstraint=eastwest;top=0;left=0;right=0;bottom=0;"
)
_ERD_KEY_CELL_STYLE = (
    "shape=partialRectangle;connectable=0;fillColor=none;top=0;left=0;bottom=0;right=0;"
    "fontStyle=1;overflow=hidden;whiteSpace=wrap;html=1;align=center;"
)
_ERD_COL_CELL_STYLE = (
    "shape=partialRectangle;connectable=0;fillColor=none;top=0;left=0;bottom=0;right=0;"
    "align=left;spacingLeft=6;overflow=hidden;whiteSpace=wrap;html=1;"
)

_CROWS_FOOT_ARROWS: dict[str, tuple[str, str]] = {
    "1:1": ("ERone", "ERone"),
    "1:N": ("ERone", "ERmany"),
    "N:1": ("ERmany", "ERone"),
    "M:N": ("ERmany", "ERmany"),
}


def serialize_erd_to_drawio(graph: ERDGraph) -> str:
    """Convert an ERDGraph into a valid Draw.io <mxfile> XML string with Crow's Foot edges."""
    layout = compute_erd_layout(graph)
    mxfile, root = _create_mxfile_skeleton("erd-diagram", graph.title or "ERD Diagram")

    entity_cell_id_map: dict[str, str] = {}
    key_col_w = 50.0

    for ent_layout in layout.entities:
        ent = ent_layout.entity
        table_cell_id = f"table_{ent.id}"
        entity_cell_id_map[ent.id] = table_cell_id

        table_style = _ERD_TABLE_NEW_STYLE if ent.is_new else _ERD_TABLE_EXISTING_STYLE
        table_title = f"{ent.name} [NEW]" if ent.is_new else ent.name

        table_cell = ET.SubElement(
            root,
            "mxCell",
            {
                "id": table_cell_id,
                "value": table_title,
                "style": table_style,
                "vertex": "1",
                "parent": "1",
            },
        )
        _add_geometry(
            table_cell,
            ent_layout.box.x,
            ent_layout.box.y,
            ent_layout.box.width,
            ent_layout.box.height,
        )

        columns = ent.columns
        name_col_w = round(ent_layout.box.width - key_col_w, 1)
        for row_idx, col in enumerate(columns):
            row_id = f"{table_cell_id}_row_{row_idx}"
            row_y = 30.0 + row_idx * 26.0
            row_cell = ET.SubElement(
                root,
                "mxCell",
                {
                    "id": row_id,
                    "value": "",
                    "style": _ERD_ROW_STYLE,
                    "vertex": "1",
                    "parent": table_cell_id,
                },
            )
            _add_geometry(row_cell, 0, row_y, ent_layout.box.width, 26.0)

            badges = []
            if col.is_pk:
                badges.append("PK")
            if col.is_fk:
                badges.append("FK")
            key_label = ",".join(badges)

            key_cell = ET.SubElement(
                root,
                "mxCell",
                {
                    "id": f"{row_id}_key",
                    "value": key_label,
                    "style": _ERD_KEY_CELL_STYLE,
                    "vertex": "1",
                    "parent": row_id,
                },
            )
            _add_geometry(key_cell, 0, 0, key_col_w, 26.0)

            nullable_mark = "" if col.nullable else " NOT NULL"
            col_label = f"{col.name}: {col.data_type}{nullable_mark}"
            name_cell = ET.SubElement(
                root,
                "mxCell",
                {
                    "id": f"{row_id}_name",
                    "value": col_label,
                    "style": _ERD_COL_CELL_STYLE,
                    "vertex": "1",
                    "parent": row_id,
                },
            )
            _add_geometry(name_cell, key_col_w, 0, name_col_w, 26.0)

    for idx, rel in enumerate(graph.relations):
        src_id = entity_cell_id_map.get(rel.source_entity_id)
        tgt_id = entity_cell_id_map.get(rel.target_entity_id)
        if not src_id or not tgt_id:
            continue
        start_arrow, end_arrow = _CROWS_FOOT_ARROWS.get(rel.cardinality, ("ERone", "ERmany"))
        edge_style = (
            "edgeStyle=entityRelationEdgeStyle;rounded=1;orthogonalLoop=1;"
            f"jettySize=auto;html=1;startArrow={start_arrow};startFill=0;"
            f"endArrow={end_arrow};endFill=0;strokeColor=#555555;"
        )
        label = rel.label or rel.cardinality
        edge_cell = ET.SubElement(
            root,
            "mxCell",
            {
                "id": f"rel_{rel.id or idx}",
                "value": label,
                "style": edge_style,
                "edge": "1",
                "parent": "1",
                "source": src_id,
                "target": tgt_id,
            },
        )
        ET.SubElement(edge_cell, "mxGeometry", {"relative": "1", "as": "geometry"})

    return _serialize_xml(mxfile)
