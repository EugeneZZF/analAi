"""Deterministic Auto-Layout Engine for BPMN and ERD graphs using NetworkX."""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass, field

import networkx as nx

from src.analyst.schemas import BPMNGraph, BPMNNode, BPMNPool, BPMNLane, ERDEntity, ERDGraph


@dataclass(frozen=True)
class Box:
    x: float
    y: float
    width: float
    height: float

    @property
    def right(self) -> float:
        return self.x + self.width

    @property
    def bottom(self) -> float:
        return self.y + self.height

    def intersects(self, other: "Box", margin: float = 0.0) -> bool:
        """Return True if two boxes overlap (strictly, expanded by optional margin)."""
        return not (
            self.right + margin <= other.x
            or other.right + margin <= self.x
            or self.bottom + margin <= other.y
            or other.bottom + margin <= self.y
        )


# ---------------------------------------------------------------------------
# BPMN Auto-Layout (Pools -> Lanes -> Nodes in local lane coordinates)
# ---------------------------------------------------------------------------

BPMN_POOL_HEADER_W = 36.0
BPMN_LANE_HEADER_W = 30.0
BPMN_H_GAP = 72.0
BPMN_V_GAP = 40.0
BPMN_LANE_PAD_LEFT = 48.0
BPMN_LANE_PAD_RIGHT = 64.0
BPMN_LANE_PAD_Y = 36.0
BPMN_MIN_LANE_H = 140.0
BPMN_MIN_LANE_W = 480.0
BPMN_POOL_GAP_Y = 48.0
BPMN_CANVAS_X = 40.0
BPMN_CANVAS_Y = 40.0

BPMN_NODE_SIZES: dict[str, tuple[float, float]] = {
    "start_event": (36.0, 36.0),
    "end_event": (36.0, 36.0),
    "task": (150.0, 64.0),
    "exclusive_gateway": (54.0, 54.0),
    "parallel_gateway": (54.0, 54.0),
}


@dataclass
class BPMNNodeLayout:
    node: BPMNNode
    lane_id: str
    box: Box  # Local coordinates relative to parent lane


@dataclass
class BPMNLaneLayout:
    lane: BPMNLane
    pool_id: str
    box: Box  # Local coordinates relative to parent pool
    nodes: list[BPMNNodeLayout] = field(default_factory=list)


@dataclass
class BPMNPoolLayout:
    pool: BPMNPool
    box: Box  # Canvas coordinates (parent="1")
    lanes: list[BPMNLaneLayout] = field(default_factory=list)


@dataclass
class BPMNLayoutResult:
    pools: list[BPMNPoolLayout]
    node_ids: set[str]


def _build_dag_ranks(nodes: list[BPMNNode], edges: list[tuple[str, str]]) -> dict[str, int]:
    """Assign left-to-right column ranks to BPMN nodes, safely breaking cycles."""
    g = nx.DiGraph()
    node_order = {n.id: idx for idx, n in enumerate(nodes)}
    for n in nodes:
        g.add_node(n.id)

    # Break cycles greedily using DFS visiting order (preferring start_events as roots)
    start_ids = [n.id for n in nodes if n.type == "start_event"]
    for src, tgt in edges:
        if src in g and tgt in g and src != tgt:
            g.add_edge(src, tgt)

    dag = nx.DiGraph()
    dag.add_nodes_from(g.nodes())

    visited: set[str] = set()
    in_stack: set[str] = set()

    def dfs(u: str) -> None:
        visited.add(u)
        in_stack.add(u)
        for v in g.successors(u):
            if v in in_stack:
                # Back-edge forming a cycle -> skip in DAG ranking
                continue
            dag.add_edge(u, v)
            if v not in visited:
                dfs(v)
        in_stack.remove(u)

    roots = start_ids + [n.id for n in nodes if g.in_degree(n.id) == 0 and n.id not in start_ids]
    for r in roots:
        if r not in visited:
            dfs(r)
    for n in nodes:
        if n.id not in visited:
            dfs(n.id)

    ranks: dict[str, int] = {n.id: 0 for n in nodes}
    for u in nx.topological_sort(dag):
        preds = list(dag.predecessors(u))
        if preds:
            ranks[u] = max(ranks[p] + 1 for p in preds)
        elif node_order.get(u, 0) > 0 and dag.out_degree(u) == 0 and not preds:
            # Isolated node: place after existing ranks
            ranks[u] = 0

    # Ensure end_event is at least on the rightmost rank of its predecessors
    max_rank = max(ranks.values(), default=0)
    for n in nodes:
        if n.type == "end_event" and dag.in_degree(n.id) == 0 and len(nodes) > 1:
            ranks[n.id] = max_rank + 1

    return ranks


def compute_bpmn_layout(graph: BPMNGraph) -> BPMNLayoutResult:
    """Compute collision-free BPMN layout with local coordinates inside lanes and pools."""
    pools = list(graph.pools)
    if not pools:
        pools = [
            BPMNPool(
                id="pool_default",
                name=graph.title or "Process",
                lanes=[BPMNLane(id="lane_default", name="Default")],
            )
        ]

    # Ensure every pool has at least one lane
    normalized_pools: list[BPMNPool] = []
    lane_to_pool: dict[str, str] = {}
    first_lane_id: str | None = None
    for p in pools:
        lanes = list(p.lanes) if p.lanes else [BPMNLane(id=f"{p.id}_lane_1", name=p.name)]
        normalized_pools.append(BPMNPool(id=p.id, name=p.name, lanes=lanes))
        for lane in lanes:
            lane_to_pool[lane.id] = p.id
            if first_lane_id is None:
                first_lane_id = lane.id

    # Map nodes to valid lanes (fallback to first lane if unknown lane_id)
    nodes_by_lane: dict[str, list[BPMNNode]] = defaultdict(list)
    valid_nodes: list[BPMNNode] = []
    seen_node_ids: set[str] = set()
    for node in graph.nodes:
        if node.id in seen_node_ids:
            continue
        seen_node_ids.add(node.id)
        target_lane = node.lane_id if node.lane_id in lane_to_pool else first_lane_id
        assert target_lane is not None
        nodes_by_lane[target_lane].append(node)
        valid_nodes.append(node)

    edges = [(e.source_id, e.target_id) for e in graph.edges]
    ranks = _build_dag_ranks(valid_nodes, edges)

    # Compute global column x-coordinates per rank so cross-lane flows align cleanly
    rank_max_w: dict[int, float] = defaultdict(float)
    for node in valid_nodes:
        w, _ = BPMN_NODE_SIZES.get(node.type, (140.0, 64.0))
        r = ranks[node.id]
        rank_max_w[r] = max(rank_max_w[r], w)

    sorted_ranks = sorted(rank_max_w.keys())
    col_x: dict[int, float] = {}
    cursor_x = BPMN_LANE_HEADER_W + BPMN_LANE_PAD_LEFT
    for r in sorted_ranks:
        col_x[r] = cursor_x
        cursor_x += rank_max_w[r] + BPMN_H_GAP

    content_lane_width = max(BPMN_MIN_LANE_W, cursor_x - BPMN_H_GAP + BPMN_LANE_PAD_RIGHT)

    pool_layouts: list[BPMNPoolLayout] = []
    pool_y = BPMN_CANVAS_Y

    for pool in normalized_pools:
        lane_layouts: list[BPMNLaneLayout] = []
        lane_y = 0.0

        for lane in pool.lanes:
            lane_nodes = nodes_by_lane.get(lane.id, [])
            by_rank: dict[int, list[BPMNNode]] = defaultdict(list)
            for n in lane_nodes:
                by_rank[ranks[n.id]].append(n)

            # Determine required lane height from tallest rank stack in this lane
            max_stack_h = 0.0
            for r_nodes in by_rank.values():
                stack_h = sum(BPMN_NODE_SIZES.get(n.type, (140.0, 64.0))[1] for n in r_nodes)
                stack_h += BPMN_V_GAP * max(0, len(r_nodes) - 1)
                max_stack_h = max(max_stack_h, stack_h)

            lane_h = max(BPMN_MIN_LANE_H, max_stack_h + 2 * BPMN_LANE_PAD_Y)

            # Place nodes in local lane coordinates (0, 0) = top-left of lane
            node_layouts: list[BPMNNodeLayout] = []
            for r in sorted(by_rank.keys()):
                r_nodes = by_rank[r]
                stack_h = sum(BPMN_NODE_SIZES.get(n.type, (140.0, 64.0))[1] for n in r_nodes)
                stack_h += BPMN_V_GAP * max(0, len(r_nodes) - 1)
                curr_y = (lane_h - stack_h) / 2.0

                for n in r_nodes:
                    w, h = BPMN_NODE_SIZES.get(n.type, (140.0, 64.0))
                    # Center horizontally within the rank column
                    nx_pos = col_x[r] + (rank_max_w[r] - w) / 2.0
                    node_layouts.append(
                        BPMNNodeLayout(
                            node=n,
                            lane_id=lane.id,
                            box=Box(x=round(nx_pos, 1), y=round(curr_y, 1), width=w, height=h),
                        )
                    )
                    curr_y += h + BPMN_V_GAP

            lane_layouts.append(
                BPMNLaneLayout(
                    lane=lane,
                    pool_id=pool.id,
                    box=Box(
                        x=BPMN_POOL_HEADER_W,
                        y=round(lane_y, 1),
                        width=round(content_lane_width, 1),
                        height=round(lane_h, 1),
                    ),
                    nodes=node_layouts,
                )
            )
            lane_y += lane_h

        pool_w = BPMN_POOL_HEADER_W + content_lane_width
        pool_h = max(BPMN_MIN_LANE_H, lane_y)
        pool_layouts.append(
            BPMNPoolLayout(
                pool=pool,
                box=Box(
                    x=BPMN_CANVAS_X,
                    y=round(pool_y, 1),
                    width=round(pool_w, 1),
                    height=round(pool_h, 1),
                ),
                lanes=lane_layouts,
            )
        )
        pool_y += pool_h + BPMN_POOL_GAP_Y

    return BPMNLayoutResult(pools=pool_layouts, node_ids=seen_node_ids)


# ---------------------------------------------------------------------------
# ERD Auto-Layout (Layered Component Grid without Bounding-Box Collisions)
# ---------------------------------------------------------------------------

ERD_TABLE_MIN_W = 240.0
ERD_TABLE_MAX_W = 360.0
ERD_HEADER_H = 30.0
ERD_ROW_H = 26.0
ERD_H_GAP = 100.0
ERD_V_GAP = 72.0
ERD_CANVAS_X = 40.0
ERD_CANVAS_Y = 40.0
ERD_MAX_ROWS_PER_COL = 4


@dataclass
class ERDEntityLayout:
    entity: ERDEntity
    box: Box


@dataclass
class ERDLayoutResult:
    entities: list[ERDEntityLayout]
    entity_ids: set[str]


def _estimate_table_size(entity: ERDEntity) -> tuple[float, float]:
    max_text_len = len(entity.name) + (6 if entity.is_new else 0)
    for col in entity.columns:
        row_text = f"{col.name}: {col.data_type}"
        max_text_len = max(max_text_len, len(row_text) + 8)
    width = max(ERD_TABLE_MIN_W, min(ERD_TABLE_MAX_W, 56.0 + max_text_len * 7.2))
    rows = max(1, len(entity.columns))
    height = ERD_HEADER_H + rows * ERD_ROW_H
    return round(width, 1), round(height, 1)


def compute_erd_layout(graph: ERDGraph) -> ERDLayoutResult:
    """Compute collision-free layered layout for ERD tables using NetworkX."""
    unique_entities: list[ERDEntity] = []
    entity_map: dict[str, ERDEntity] = {}
    for ent in graph.entities:
        if ent.id not in entity_map:
            entity_map[ent.id] = ent
            unique_entities.append(ent)

    if not unique_entities:
        return ERDLayoutResult(entities=[], entity_ids=set())

    ug = nx.Graph()
    for ent in unique_entities:
        ug.add_node(ent.id)
    for rel in graph.relations:
        if rel.source_entity_id in entity_map and rel.target_entity_id in entity_map:
            if rel.source_entity_id != rel.target_entity_id:
                ug.add_edge(rel.source_entity_id, rel.target_entity_id)

    sizes = {ent.id: _estimate_table_size(ent) for ent in unique_entities}

    # Process connected components largest first
    components = sorted(
        (list(c) for c in nx.connected_components(ug)),
        key=lambda c: (-len(c), c[0]),
    )

    entity_layouts: list[ERDEntityLayout] = []
    comp_y = ERD_CANVAS_Y

    for comp in components:
        # Assign BFS layers starting from highest-degree hub in the component
        root = max(comp, key=lambda eid: (ug.degree(eid), -len(entity_map[eid].name)))
        layer_of: dict[str, int] = {root: 0}
        q: deque[str] = deque([root])
        while q:
            u = q.popleft()
            for v in sorted(ug.neighbors(u)):
                if v not in layer_of:
                    layer_of[v] = layer_of[u] + 1
                    q.append(v)

        # Group by layer; if a layer has > ERD_MAX_ROWS_PER_COL items, spill into extra columns
        raw_layers: dict[int, list[str]] = defaultdict(list)
        for eid in comp:
            raw_layers[layer_of[eid]].append(eid)

        columns: list[list[str]] = []
        for l_idx in sorted(raw_layers.keys()):
            eids = sorted(raw_layers[l_idx], key=lambda eid: (-ug.degree(eid), eid))
            for i in range(0, len(eids), ERD_MAX_ROWS_PER_COL):
                columns.append(eids[i : i + ERD_MAX_ROWS_PER_COL])

        cursor_x = ERD_CANVAS_X
        comp_max_bottom = comp_y

        for col_eids in columns:
            col_w = max(sizes[eid][0] for eid in col_eids)
            cursor_y = comp_y
            for eid in col_eids:
                w, h = sizes[eid]
                box = Box(x=round(cursor_x, 1), y=round(cursor_y, 1), width=w, height=h)
                entity_layouts.append(ERDEntityLayout(entity=entity_map[eid], box=box))
                cursor_y += h + ERD_V_GAP
                comp_max_bottom = max(comp_max_bottom, box.bottom)
            cursor_x += col_w + ERD_H_GAP

        comp_y = comp_max_bottom + ERD_V_GAP

    return ERDLayoutResult(entities=entity_layouts, entity_ids=set(entity_map.keys()))
