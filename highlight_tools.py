# highlight_tools.py
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Set, Tuple, Optional

from PySide6.QtGui import QPen, QColor
from PySide6.QtWidgets import QGraphicsPathItem
from PySide6.QtWidgets import QGraphicsItem

EdgeKey = Tuple[str, str]  # (src_name, dst_name)


@dataclass
class HighlightState:
    """
    Lưu mapping edge/node để highlight mà không phải rebuild scene.
    """
    edge_items: Dict[EdgeKey, List[QGraphicsPathItem]] = field(default_factory=dict)
    sub_edge_pairs: List[EdgeKey] = field(default_factory=list)
    node_item: Dict[str, QGraphicsPathItem] = field(default_factory=dict)
    junction_items: Dict[str, List[QGraphicsItem]] = field(default_factory=dict)
    def clear(self) -> None:
        self.edge_items.clear()
        self.sub_edge_pairs.clear()
        self.node_item.clear()
        self.junction_items.clear()
        self.junction_items.clear()


def register_edge(state: HighlightState, src: str, dst: str,
                  line_item: QGraphicsPathItem, head_item: QGraphicsPathItem) -> None:
    """
    Gọi mỗi lần vẽ 1 edge src->dst để lưu item phục vụ highlight.
    """
    if not src or not dst:
        return
    state.edge_items.setdefault((src, dst), []).extend([line_item, head_item])
    state.sub_edge_pairs.append((src, dst))
def register_junction(state: HighlightState, dst_name: str, *items: QGraphicsItem) -> None:
    if not dst_name:
        return
    lst = state.junction_items.setdefault(dst_name, [])
    for it in items:
        if it is not None:
            lst.append(it)

def highlight_upstream(state: HighlightState, clicked_name: str,
                       yellow: str = "#FDE047",
                       dim: str = "#3A3F46",
                       hi_width: int = 4,
                       dim_width: int = 2,
                       dim_opacity: float = 0.20,
                       node_dim_opacity: float = 0.25) -> Set[str]:
    """
    Highlight upstream edges (ngược về nguồn) của clicked_name.
    Trả về set các node nằm trên upstream chain (visited).
    """
    if not clicked_name:
        return set()
    if not state.edge_items or not state.sub_edge_pairs:
        return set()

    # dst -> [src...]
    to_map: Dict[str, List[str]] = {}
    for (src, dst) in state.sub_edge_pairs:
        to_map.setdefault(dst, []).append(src)

    visited: Set[str] = {clicked_name}
    path_edges: Set[EdgeKey] = set()
    frontier = [clicked_name]

    while frontier:
        cur = frontier.pop(0)
        for src in to_map.get(cur, []):
            if src:
                path_edges.add((src, cur))
                if src not in visited:
                    visited.add(src)
                    frontier.append(src)

    dim_pen = QPen(QColor(dim), dim_width)
    hi_pen = QPen(QColor(yellow), hi_width)

    # edges
    for (src, dst), items in state.edge_items.items():
        is_hi = (src, dst) in path_edges
        for it in items:
            it.setPen(hi_pen if is_hi else dim_pen)
            it.setOpacity(1.0 if is_hi else dim_opacity)

    # nodes
    if state.node_item:
        for name, rect in state.node_item.items():
            rect.setOpacity(1.0 if name in visited else node_dim_opacity)
    # junctions (Σ/Δ box + text)
    if state.junction_items:
        for dst_name, items in state.junction_items.items():
            op = 1.0 if dst_name in visited else node_dim_opacity
            for it in items:
                it.setOpacity(op)
    return visited


def reset_highlight(state: HighlightState,
                    edge_color: str = "#C7CEDB",
                    edge_width: int = 2,
                    edge_opacity: float = 1.0,
                    node_opacity: float = 1.0) -> None:
    """
    Trả diagram về trạng thái bình thường (bỏ highlight).
    """
    pen = QPen(QColor(edge_color), edge_width)

    for items in state.edge_items.values():
        for it in items:
            it.setPen(pen)
            it.setOpacity(edge_opacity)

    for rect in state.node_item.values():
        rect.setOpacity(node_opacity)