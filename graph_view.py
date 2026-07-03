"""
Signal Graph View (Giai doan 1) - widget ve do thi tin hieu cho UCS Logic Reader.

Tai dung y tuong ve tu Note Logic (main.py) nhung:
  - Nguon du lieu la signal_graph.py (build tu PDF), khong phai Excel.
  - Bo cuc 2 CHIEU: upstream (nguon) ben trai, downstream (dich) ben phai, goc o giua.
  - Node terminal (he ngoai / trang ngoai file) ve khac (vien dut, mau xam) va la LA.
  - Click node -> highlight upstream; double-click node tin hieu -> lay lam goc moi;
    node co trang -> goi callback on_jump_to_page de dong bo khung xem PDF.
"""
from __future__ import annotations

from typing import Callable, Dict, List, Optional, Set, Tuple

from PySide6.QtCore import Qt, QPointF, QRectF, QTimer, Signal
from PySide6.QtGui import (
    QPen, QBrush, QColor, QPainter, QPainterPath, QFont
)
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QSpinBox, QComboBox, QGraphicsView, QGraphicsScene, QGraphicsPathItem,
    QGraphicsTextItem, QInputDialog, QMessageBox,
)

import signal_graph
from highlight_tools import (
    HighlightState, register_edge, highlight_upstream, reset_highlight,
)

# ------- mau (dong bo tinh than "light navy" cua Note Logic nhung nen toi cho diagram) -------
BG = "#0E0F12"
NODE_LAYERS = ["#0B3A47", "#0E4B6C", "#1E3A5F", "#2B2D55", "#3B2C50", "#2E3B2E", "#2C3E50"]
ROOT_FILL = "#B45309"          # cam dam cho node goc
TERMINAL_FILL = "#26282E"      # xam cho terminal
TEXT_MAIN = "#EAF2FF"
TEXT_FROM = "#A7F3D0"
TEXT_TO = "#FCA5A5"
TEXT_SUB = "#93C5FD"
EDGE_HIGH = "#C7CEDB"          # canh tin cay cao (net lien)
EDGE_WEAK = "#8A6D3B"          # canh yeu / ra ngoai (net dut)


class _DiagramView(QGraphicsView):
    node_clicked = Signal(str)
    node_double_clicked = Signal(str)

    def __init__(self, scene: QGraphicsScene):
        super().__init__(scene)
        self.setRenderHint(QPainter.Antialiasing, True)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)

    def wheelEvent(self, event):
        f = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
        self.scale(f, f)
        event.accept()

    def _hit_node(self, event) -> Optional[str]:
        pos = self.mapToScene(event.position().toPoint())
        item = self.scene().itemAt(pos, self.transform())
        while item is not None:
            data = item.data(0)
            if data:
                return str(data)
            item = item.parentItem()
        return None

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            nid = self._hit_node(event)
            if nid:
                self.node_clicked.emit(nid)
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        nid = self._hit_node(event)
        if nid:
            self.node_double_clicked.emit(nid)
            return
        super().mouseDoubleClickEvent(event)


class SignalGraphWidget(QWidget):
    """Tab do thi tin hieu, tu chua thanh cong cu tim + khung ve."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.db_path: Optional[str] = None
        self.on_jump_to_page: Optional[Callable[[int, Optional[list]], None]] = None
        self.ensure_db: Optional[Callable[[], bool]] = None  # main_app gan vao

        self.current_root_id: Optional[int] = None
        self.hl = HighlightState()

        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(6)

        # --- Thanh cong cu ---
        bar = QHBoxLayout()
        bar.setSpacing(6)
        self.ed_query = QLineEdit()
        self.ed_query.setPlaceholderText(
            "Nhap TEN tin hieu (TOT FUEL FLW) hoac MA 5 so (10357) hoac Loop-Sheet (103-57) roi Enter...")
        self.btn_search = QPushButton("Ve do thi")
        self.cbo_dir = QComboBox()
        self.cbo_dir.addItem("Ca hai chieu", "both")
        self.cbo_dir.addItem("Nguon (upstream)", "up")
        self.cbo_dir.addItem("Dich (downstream)", "down")
        self.sp_depth = QSpinBox()
        self.sp_depth.setRange(1, 30)
        self.sp_depth.setValue(4)
        self.btn_reset_hl = QPushButton("Bo highlight")

        bar.addWidget(QLabel("Tin hieu:"))
        bar.addWidget(self.ed_query, 1)
        bar.addWidget(QLabel("Chieu:"))
        bar.addWidget(self.cbo_dir)
        bar.addWidget(QLabel("Depth:"))
        bar.addWidget(self.sp_depth)
        bar.addWidget(self.btn_search)
        bar.addWidget(self.btn_reset_hl)
        root.addLayout(bar)

        self.lbl_hint = QLabel(
            "Giai doan 1: canh XUYEN TRANG (net lien = khop chac, net dut = ra ngoai/khong ro). "
            "Quan he noi trang qua tung gate se bo sung o Giai doan 2. "
            "Click node = highlight nguon; double-click = lay lam goc; node co trang = nhay xem PDF."
        )
        self.lbl_hint.setWordWrap(True)
        self.lbl_hint.setStyleSheet("color:#64748B; font-size:10px;")
        root.addWidget(self.lbl_hint)

        self.scene = QGraphicsScene()
        self.scene.setBackgroundBrush(QBrush(QColor(BG)))
        self.view = _DiagramView(self.scene)
        root.addWidget(self.view, 1)

        self.btn_search.clicked.connect(self._on_search)
        self.ed_query.returnPressed.connect(self._on_search)
        self.btn_reset_hl.clicked.connect(lambda: reset_highlight(self.hl))
        self.view.node_clicked.connect(self._on_node_clicked)
        self.view.node_double_clicked.connect(self._on_node_double_clicked)

    # ---------------- API cho main_app ----------------

    def set_db_path(self, path: str) -> None:
        self.db_path = path

    def focus_signal(self, query: str) -> None:
        """Duoc goi tu ngoai (vd click dong o panel) de mo do thi cho 1 tin hieu."""
        self.ed_query.setText(query)
        self._on_search()

    # ---------------- Tim & ve ----------------

    def _ready(self) -> bool:
        if self.ensure_db and not self.ensure_db():
            return False
        if not self.db_path:
            QMessageBox.information(self, "Chua co du lieu", "Chua build duoc Signal Graph.")
            return False
        return True

    def _on_search(self):
        q = self.ed_query.text().strip()
        if not q or not self._ready():
            return
        results = signal_graph.search_start_nodes(self.db_path, q, limit=100)
        if not results:
            QMessageBox.information(
                self, "Khong tim thay",
                f"Khong co tin hieu nao khop '{q}'.\n\n"
                f"Meo: go TEN tin hieu (VD 'TOT FUEL FLW'), MA 5 so (VD '10357'), "
                f"hoac dang Loop-Sheet (VD '103-57'). Neu vua doi code thi can KHOI DONG LAI app.")
            return
        if len(results) == 1:
            self._draw_from(results[0]["id"])
            return
        options = [f"{r['label']}  (tr.{(r['page_index'] or 0)+1}, {r['sides']})"
                   for r in results]
        choice, ok = QInputDialog.getItem(
            self, "Chon tin hieu", f"Tim thay {len(results)} tin hieu:", options, 0, False)
        if ok and choice:
            self._draw_from(results[options.index(choice)]["id"])

    def _draw_from(self, root_id: int):
        if not self.db_path:
            return
        direction = self.cbo_dir.currentData()
        depth = self.sp_depth.value()
        nodes, edges = signal_graph.bfs(self.db_path, root_id, depth=depth, direction=direction)
        self.current_root_id = root_id
        self._render(nodes, edges, root_id)

    # ---------------- Render ----------------

    def _render(self, nodes: List[dict], edges: List[dict], root_id: int):
        self.scene.clear()
        self.hl.clear()

        by_id: Dict[int, dict] = {n["id"]: n for n in nodes}
        if root_id not in by_id:
            return

        # 1) Gan "level" (khoang cach co dau tu goc): am = upstream, duong = downstream
        level = self._assign_levels(root_id, edges, by_id)

        # 2) Tom tat FROM/TO cho tung node (tu nhan canh trong subgraph)
        in_labels: Dict[int, List[str]] = {}
        out_labels: Dict[int, List[str]] = {}
        for e in edges:
            out_labels.setdefault(e["src"], []).append(e["label"])
            in_labels.setdefault(e["dst"], []).append(e["label"])

        # 3) Bo cuc: nhom theo level, xep cot trai->phai
        by_level: Dict[int, List[int]] = {}
        for nid, lv in level.items():
            by_level.setdefault(lv, []).append(nid)

        box_w, box_h = 250, 78
        x_gap, y_gap = 150, 26
        margin_x, margin_y = 60, 60

        node_center: Dict[int, QPointF] = {}
        levels_sorted = sorted(by_level.keys())
        min_lv = levels_sorted[0]

        for lv in levels_sorted:
            ids = sorted(by_level[lv], key=lambda i: by_id[i]["label"])
            col_x = margin_x + (lv - min_lv) * (box_w + x_gap)
            for row_i, nid in enumerate(ids):
                y = margin_y + row_i * (box_h + y_gap)
                n = by_id[nid]
                self._add_node_box(n, col_x, y, box_w, box_h, lv,
                                   is_root=(nid == root_id),
                                   in_lbls=in_labels.get(nid, []),
                                   out_lbls=out_labels.get(nid, []))
                node_center[nid] = QPointF(col_x + box_w / 2, y + box_h / 2)

        # 4) Ve canh
        for e in edges:
            s, d = e["src"], e["dst"]
            if s not in node_center or d not in node_center:
                continue
            self._add_edge(node_center[s], node_center[d], e["confidence"],
                           src_id=s, dst_id=d, box_w=box_w)

        rect = self.scene.itemsBoundingRect().adjusted(-150, -150, 150, 150)
        self.scene.setSceneRect(rect)
        self.view.resetTransform()
        QTimer.singleShot(0, lambda: self.view.fitInView(rect, Qt.KeepAspectRatio))

    def _assign_levels(self, root_id: int, edges: List[dict],
                       by_id: Dict[int, dict]) -> Dict[int, int]:
        """Relaxation: level[root]=0; canh s->d keo level[d]=level[s]+1 va nguoc lai.
        Terminal khong lan tiep (da dam bao boi bfs) nen do thi nong -> hoi tu nhanh."""
        level: Dict[int, int] = {root_id: 0}
        adj: List[Tuple[int, int]] = [(e["src"], e["dst"]) for e in edges]
        for _ in range(len(by_id) + 1):
            changed = False
            for s, d in adj:
                if s in level and d not in level:
                    level[d] = level[s] + 1; changed = True
                elif d in level and s not in level:
                    level[s] = level[d] - 1; changed = True
            if not changed:
                break
        # node roi rac (neu co) dat cung cot goc
        for nid in by_id:
            level.setdefault(nid, 0)
        return level

    def _add_node_box(self, n: dict, x: float, y: float, w: float, h: float,
                      level: int, is_root: bool, in_lbls: List[str], out_lbls: List[str]):
        is_signal = n["kind"] == "signal"
        if is_root:
            fill = QColor(ROOT_FILL)
        elif is_signal:
            fill = QColor(NODE_LAYERS[abs(level) % len(NODE_LAYERS)])
        else:
            fill = QColor(TERMINAL_FILL)

        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, w, h), 14, 14)
        item = QGraphicsPathItem(path)
        item.setBrush(QBrush(fill))
        pen = QPen(QColor("#111827"), 2)
        if not is_signal:
            pen = QPen(QColor("#4B5563"), 2, Qt.DashLine)   # terminal: vien dut
        item.setPen(pen)
        item.setPos(x, y)
        item.setData(0, str(n["id"]))
        self.scene.addItem(item)
        self.hl.node_item[str(n["id"])] = item

        def text(s: str, dx: float, dy: float, color: str, size: int, bold=False, mono=False):
            t = QGraphicsTextItem(s)
            t.setDefaultTextColor(QColor(color))
            fam = "Consolas" if mono else "Segoe UI"
            f = QFont(fam, size, QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
            t.setFont(f)
            t.setPos(x + dx, y + dy)
            t.setData(0, str(n["id"]))
            t.setTextWidth(w - 24)
            self.scene.addItem(t)

        text(n["label"], 12, 8, TEXT_MAIN, 11, bold=True)
        if is_signal:
            sub = f"tr.{(n['page_index'] or 0) + 1}"
            if n.get("sides"):
                sub += f"  ·  {n['sides']}"
            text(sub, 12, 30, TEXT_SUB, 9, mono=True)
            if in_lbls:
                text("FROM: " + _compact(in_lbls), 12, 46, TEXT_FROM, 8, mono=True)
            if out_lbls:
                text("TO: " + _compact(out_lbls), 12, 60, TEXT_TO, 8, mono=True)
        else:
            kind_desc = {
                "external": "he ngoai / macro",
                "offpage": "trang NGOAI file",
                "page": "trang trong file (chua ro dong)",
            }.get(n["kind"], n["kind"])
            text(kind_desc, 12, 30, "#9CA3AF", 9, mono=True)
            if n.get("page_index") is not None:
                text(f"-> tr.{n['page_index'] + 1}", 12, 46, TEXT_SUB, 9, mono=True)

    def _add_edge(self, a: QPointF, b: QPointF, confidence: str,
                  src_id: int, dst_id: int, box_w: float):
        # diem ra o mep phai node nguon, diem vao o mep trai node dich (theo huong x)
        left_to_right = b.x() >= a.x()
        a2 = QPointF(a.x() + (box_w / 2 if left_to_right else -box_w / 2), a.y())
        b2 = QPointF(b.x() - (box_w / 2 if left_to_right else -box_w / 2), b.y())

        strong = confidence == "high"
        color = EDGE_HIGH if strong else EDGE_WEAK
        pen = QPen(QColor(color), 2 if strong else 1.5)
        if not strong:
            pen.setStyle(Qt.DashLine)

        path = QPainterPath(a2)
        midx = (a2.x() + b2.x()) / 2
        path.lineTo(QPointF(midx, a2.y()))
        path.lineTo(QPointF(midx, b2.y()))
        path.lineTo(b2)
        line_item = QGraphicsPathItem(path)
        line_item.setPen(pen)
        line_item.setZValue(-10)
        self.scene.addItem(line_item)

        # mui ten tai b2
        asz = 9
        d = 1 if b2.x() >= midx else -1
        tri = QPainterPath()
        tri.moveTo(b2)
        tri.lineTo(QPointF(b2.x() - d * asz, b2.y() - asz / 2))
        tri.lineTo(QPointF(b2.x() - d * asz, b2.y() + asz / 2))
        tri.closeSubpath()
        head = QGraphicsPathItem(tri)
        head.setPen(QPen(QColor(color), 1))
        head.setBrush(QBrush(QColor(color)))
        head.setZValue(-9)
        self.scene.addItem(head)

        register_edge(self.hl, str(src_id), str(dst_id), line_item, head)

    # ---------------- Tuong tac ----------------

    def _on_node_clicked(self, nid_str: str):
        highlight_upstream(self.hl, nid_str)
        if not self.db_path:
            return
        node = signal_graph.get_node(self.db_path, int(nid_str))
        if node and node.get("page_index") is not None and self.on_jump_to_page:
            self.on_jump_to_page(node["page_index"], node.get("bbox"))

    def _on_node_double_clicked(self, nid_str: str):
        if not self.db_path:
            return
        node = signal_graph.get_node(self.db_path, int(nid_str))
        if node and node["kind"] == "signal":
            self._draw_from(int(nid_str))


def _compact(items: List[str], max_show: int = 4) -> str:
    seen = []
    for it in items:
        if it not in seen:
            seen.append(it)
    if len(seen) <= max_show:
        return ", ".join(seen)
    return ", ".join(seen[:max_show]) + f" (+{len(seen) - max_show})"
