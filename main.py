from __future__ import annotations

import sys
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

import pandas as pd
from PySide6.QtCore import Qt, QPointF, QRectF, QTimer
from PySide6.QtGui import (
    QStandardItem, QStandardItemModel, QPen, QBrush,
    QPainterPath, QPainter, QFont, QColor
)
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLineEdit, QPushButton, QTableView, QSpinBox, QCheckBox, QLabel,
    QTabWidget, QMessageBox,
    QGraphicsView, QGraphicsScene,
    QGraphicsEllipseItem, QGraphicsPathItem, QGraphicsTextItem
)

from colors import Colors, StyleSheets, apply_theme, get_text_color_for_background
from excel_opener import open_excel_file
from highlight_tools import HighlightState, register_edge, register_junction, highlight_upstream, reset_highlight
EXCEL_FILENAME = "Note_logic.xlsx"


# ================== UTIL ==================
def norm(x) -> str:
    if x is None:
        return ""
    try:
        if pd.isna(x):
            return ""
    except Exception:
        pass
    s = str(x).strip()
    return "" if s.lower() == "nan" else s



def clean_cols(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    return df


def make_node_id(signal_name: str, addr: str) -> str:
    return f"{norm(signal_name)} | {norm(addr)}"


def split_node_id(node_id: str) -> Tuple[str, str]:
    if " | " in node_id:
        a, b = node_id.split(" | ", 1)
        return a, b
    return node_id, ""


def compact_list(items: List[str], max_show: int = 3) -> str:
    items = [i for i in items if i]
    if not items:
        return "-"
    items = sorted(set(items))
    if len(items) <= max_show:
        return ", ".join(items)
    head = ", ".join(items[:max_show])
    return f"{head} (+{len(items) - max_show} more)"


# ================== DATA ==================
class Edge:
    __slots__ = ("src_name", "src_addr", "dst_name", "dst_addr")

    def __init__(self, src_name, src_addr, dst_name, dst_addr):
        self.src_name = src_name
        self.src_addr = src_addr
        self.dst_name = dst_name
        self.dst_addr = dst_addr


class LogicGraph:
    """
    BFS upstream theo NAME (không kẹt vì addr).
    Đồng thời build index addr để hiển thị FROM/TO cho mỗi name.
    """
    def __init__(self, df: pd.DataFrame):
        self.df = df

        # ToName -> edges feeding it
        self.to_name_in_edges: Dict[str, List[Edge]] = {}

        # name -> set of from addresses where it appears as Name signal
        self.name_from_addrs: Dict[str, Set[str]] = {}
        # name -> set of to addresses where it appears as To Name Signal
        self.name_to_addrs: Dict[str, Set[str]] = {}
        self.dst_name_grids: Dict[str, Set[str]] = {}
        self.to_name_meta: Dict[str, Set[str]] = {}   # To Name -> {"UCS\t92\t36", ...}
        self._build()

    def _build(self):
        required = ["Name signal", "from", "To Name Signal", "to"]
        for c in required:
            if c not in self.df.columns:
                raise ValueError(f"Missing required column: '{c}'")

        for _, r in self.df.iterrows():
            src_name = norm(r["Name signal"])
            src_addr = norm(r["from"])
            dst_name = norm(r["To Name Signal"])
            dst_addr = norm(r["to"])
            grid_sym = norm(r.get("Grid", ""))
            p_area = norm(r.get("P_Area", ""))
            loop = norm(r.get("Loop", ""))
            sheet = norm(r.get("Sheet", ""))

            if src_name:
                self.name_from_addrs.setdefault(src_name, set()).add(src_addr)
            if dst_name:
                self.name_to_addrs.setdefault(dst_name, set()).add(dst_addr)
            if dst_name and grid_sym:
                self.dst_name_grids.setdefault(dst_name, set()).add(grid_sym)
            if dst_name:
                parts = []
                if p_area:
                    parts.append(p_area)
                if loop:
                    parts.append(f"Loop: {loop}")
                if sheet:
                    parts.append(f"Sheet: {sheet}")
                meta = "\t".join(parts).strip()
                if meta.strip("\t"):
                    self.to_name_meta.setdefault(dst_name, set()).add(meta)

            if dst_name:
                e = Edge(src_name, src_addr, dst_name, dst_addr)
                self.to_name_in_edges.setdefault(dst_name, []).append(e)

    def matched_rows(self, query: str) -> pd.DataFrame:
        q = norm(query).lower()
        if not q:
            return self.df.iloc[0:0]

        # search in 4 columns: Name signal, To Name Signal, from, to
        m1 = self.df["Name signal"].astype(str).str.lower().str.contains(q, na=False)
        m2 = self.df["To Name Signal"].astype(str).str.lower().str.contains(q, na=False)
        m3 = self.df["from"].astype(str).str.lower().str.contains(q, na=False)
        m4 = self.df["to"].astype(str).str.lower().str.contains(q, na=False)

        return self.df[m1 | m2 | m3 | m4].copy()


# ================== IO ==================
def resolve_data_path() -> Path:
    if getattr(sys, "frozen", False):
        base = Path(sys.executable).resolve().parent
    else:
        base = Path(__file__).resolve().parent
    return base / EXCEL_FILENAME


def load_excel_auto() -> Tuple[pd.DataFrame, LogicGraph]:
    fp = resolve_data_path()
    if not fp.exists():
        raise FileNotFoundError(
            f"Không tìm thấy '{EXCEL_FILENAME}' tại:\n{fp}\n"
            f"Hãy đặt file Excel cùng thư mục với phần mềm."
        )
    df = pd.read_excel(fp)
    df = clean_cols(df)
    g = LogicGraph(df)
    return df, g


# ================== GRAPHICS ==================
def add_round_rect_item(scene: QGraphicsScene, x: float, y: float, w: float, h: float,
                        radius: float, pen: QPen, brush: QBrush) -> QGraphicsPathItem:
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, w, h), radius, radius)
    item = QGraphicsPathItem(path)
    item.setPen(pen)
    item.setBrush(brush)
    item.setPos(x, y)
    scene.addItem(item)
    return item


class DiagramView(QGraphicsView):
    def __init__(self, scene: QGraphicsScene, parent=None):
        super().__init__(scene, parent)
        self.setRenderHint(QPainter.Antialiasing, True)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.on_expand_node = None
        self.on_click_node = None

    def wheelEvent(self, event):
        zoom_in = 1.15
        zoom_out = 1 / zoom_in
        if event.angleDelta().y() > 0:
            self.scale(zoom_in, zoom_in)
        else:
            self.scale(zoom_out, zoom_out)
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            pos = self.mapToScene(event.position().toPoint())
            item = self.scene().itemAt(pos, self.transform())
            if item is not None:
                data = item.data(0)
                if data and self.on_click_node:
                    self.on_click_node(str(data))
        super().mousePressEvent(event)
    def mouseDoubleClickEvent(self, event):
        pos = self.mapToScene(event.position().toPoint())
        item = self.scene().itemAt(pos, self.transform())
        if item is not None:
            data = item.data(0)
            if data and self.on_expand_node:
                self.on_expand_node(str(data))  # here data = name (not node_id)
                return
        super().mouseDoubleClickEvent(event)


# ================== UI MAIN ==================
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Note Logic – Modern Diagram (Name + FROM/TO)")
        self.resize(1550, 900)

        self.df: Optional[pd.DataFrame] = None
        self.graph: Optional[LogicGraph] = None
        self.last_matched_df: Optional[pd.DataFrame] = None

        self.current_root_name: Optional[str] = None
        self.hl = HighlightState()
        root = QWidget()
        self.setCentralWidget(root)
        main = QVBoxLayout(root)
        main.setContentsMargins(0, 0, 0, 0)
        main.setSpacing(0)

        # Top toolbar with modern dark theme
        top = QHBoxLayout()
        top.setContentsMargins(12, 8, 12, 8)
        top.setSpacing(8)
        top_widget = QWidget()
        top_widget.setStyleSheet(StyleSheets.toolbar_widget())
        top_widget.setLayout(top)
        main.addWidget(top_widget)

        self.btn_reload = QPushButton("Reload Note_logic.xlsx")
        self.btn_reload.setStyleSheet(StyleSheets.toolbar_button())
        self.ed_query = QLineEdit()
        self.ed_query.setStyleSheet(StyleSheets.toolbar_input())
        self.ed_query.setPlaceholderText("Nhập NAME hoặc địa chỉ (search Name signal / To Name Signal / from / to)...")
        self.btn_search = QPushButton("Search")
        self.btn_search.setStyleSheet(StyleSheets.toolbar_button())

        self.sp_depth = QSpinBox()
        self.sp_depth.setStyleSheet(StyleSheets.toolbar_spinbox())
        self.sp_depth.setRange(1, 90)
        self.sp_depth.setValue(10)

        self.sp_expand_step = QSpinBox()
        self.sp_expand_step.setStyleSheet(StyleSheets.toolbar_spinbox())
        self.sp_expand_step.setRange(1, 10)
        self.sp_expand_step.setValue(2)

        self.ck_auto_root = QCheckBox("Auto root (prefer To side)")
        self.ck_auto_root.setStyleSheet(StyleSheets.toolbar_checkbox())
        self.ck_auto_root.setChecked(True)

        self.lbl_status = QLabel("No data")
        self.lbl_status.setStyleSheet(StyleSheets.toolbar_label())
        self.lbl_excel = QLabel()
        self.lbl_excel.setStyleSheet(StyleSheets.toolbar_label())
        self.lbl_excel.setTextInteractionFlags(Qt.TextBrowserInteraction)
        self.lbl_excel.setOpenExternalLinks(False)
        self.lbl_excel.linkActivated.connect(lambda _: self.open_excel())

        lbl_query = QLabel("Query:")
        lbl_query.setStyleSheet(StyleSheets.toolbar_label())
        lbl_depth = QLabel("Depth:")
        lbl_depth.setStyleSheet(StyleSheets.toolbar_label())
        lbl_expand = QLabel("Expand:")
        lbl_expand.setStyleSheet(StyleSheets.toolbar_label())

        top.addWidget(self.btn_reload)
        top.addWidget(lbl_query)
        top.addWidget(self.ed_query, 1)
        top.addWidget(self.btn_search)
        top.addWidget(lbl_depth)
        top.addWidget(self.sp_depth)
        top.addWidget(lbl_expand)
        top.addWidget(self.sp_expand_step)
        top.addWidget(self.ck_auto_root)
        top.addWidget(self.lbl_excel)
        top.addWidget(self.lbl_status)

        self.tabs = QTabWidget()
        main.addWidget(self.tabs, 1)

        self.view_matched = QTableView()
        self.view_matched.setStyleSheet(StyleSheets.table_view())
        self.view_matched.setAlternatingRowColors(True)
        self.model_matched = QStandardItemModel()
        self.view_matched.setModel(self.model_matched)
        self.view_matched.setSelectionBehavior(QTableView.SelectRows)
        self.view_matched.setSelectionMode(QTableView.SingleSelection)
        self.tabs.addTab(self.view_matched, "Matched rows")

        self.scene = QGraphicsScene()
        self.scene.setBackgroundBrush(QBrush(QColor(Colors.TABLE_BG)))  # giống tab Matched rows
        self.diagram = DiagramView(self.scene)
        self.diagram.on_click_node = self.on_node_clicked
        self.diagram.on_expand_node = self.expand_upstream
        self.tabs.addTab(self.diagram, "Signal Diagram")

        self.btn_reload.clicked.connect(self.reload_data)
        self.btn_search.clicked.connect(self.do_search)
        self.ed_query.returnPressed.connect(self.do_search)
        self.view_matched.clicked.connect(self.on_matched_clicked)

        self.reload_data()

    # -------- THEME: layer colors (modern dark, low-chroma) --------
    def layer_color(self, layer_index: int) -> QColor:
        palette = [
            QColor("#0B3A47"),  # sink
            QColor("#0E4B6C"),
            QColor("#1E3A5F"),
            QColor("#2B2D55"),
            QColor("#3B2C50"),
            QColor("#2E3B2E"),
            QColor("#2C3E50"),
        ]
        return palette[layer_index % len(palette)]

    def reload_data(self):
        try:
            self.df, self.graph = load_excel_auto()
            fp = resolve_data_path()

            self.lbl_status.setText(f"Loaded {len(self.df)} rows")
            self.lbl_excel.setText(f'Excel: <a href="open">{fp.name}</a>')

            QMessageBox.information(self, "Loaded", f"Đã tải: {fp.name}\nRows: {len(self.df)}")
        except Exception as e:
            self.df, self.graph = None, None
            self.lbl_status.setText("Load failed")
            self.lbl_excel.setText("")
            QMessageBox.critical(self, "Load Error", str(e))

    def do_search(self):
        if self.graph is None or self.df is None:
            QMessageBox.warning(self, "No data", f"Chưa tải được {EXCEL_FILENAME}.")
            return

        q = self.ed_query.text().strip()
        if not q:
            return

        matched = self.graph.matched_rows(q)
        self.last_matched_df = matched
        self._set_table(self.model_matched, matched)

        if self.ck_auto_root.isChecked():
            root_name = self._choose_root_name(matched, q)
            if root_name:
                self.set_root(root_name)

    def _choose_root_name(self, matched: pd.DataFrame, query: str) -> Optional[str]:
        if matched is None or matched.empty:
            return None
        q = query.lower()

        # (A) Nếu query match địa chỉ "to" => root là To Name Signal
        for _, r in matched.iterrows():
            if q in str(r.get("to", "")).lower():
                return norm(r.get("To Name Signal", ""))

        # (B) Nếu query match địa chỉ "from" => root là Name signal
        for _, r in matched.iterrows():
            if q in str(r.get("from", "")).lower():
                return norm(r.get("Name signal", ""))

        # (C) Prefer To side as sink nếu query match tên
        for _, r in matched.iterrows():
            if q in str(r.get("To Name Signal", "")).lower():
                return norm(r.get("To Name Signal", ""))

        # (D) Else From side
        for _, r in matched.iterrows():
            if q in str(r.get("Name signal", "")).lower():
                return norm(r.get("Name signal", ""))

        return norm(matched.iloc[0].get("To Name Signal", ""))

    def on_matched_clicked(self, index):
        if self.graph is None or self.last_matched_df is None or self.last_matched_df.empty:
            return
        df = self.last_matched_df.reset_index(drop=True)
        r = df.iloc[index.row()]
        col_name = df.columns[index.column()]

        if col_name in {"To Name Signal", "to"}:
            root_name = norm(r.get("To Name Signal", ""))
        elif col_name in {"Name signal", "from"}:
            root_name = norm(r.get("Name signal", ""))
        else:
            # fallback (giữ như cũ)
            root_name = norm(r.get("To Name Signal", "")) or norm(r.get("Name signal", ""))

        self.set_root(root_name)

    def set_root(self, root_name: str):
        self.current_root_name = root_name
        self.build_diagram_name_level(root_name, depth=self.sp_depth.value())
        self.tabs.setCurrentWidget(self.diagram)

    def expand_upstream(self, clicked_name: str):
        """
        Double click node => set node đó làm root và vẽ sâu hơn.
        """
        if not clicked_name:
            return

        self.current_root_name = clicked_name  # <-- quan trọng: root = node vừa click
        step = int(self.sp_expand_step.value())
        self.sp_depth.setValue(min(30, self.sp_depth.value() + step))

        self.build_diagram_name_level(self.current_root_name, depth=self.sp_depth.value())
        self.tabs.setCurrentWidget(self.diagram)
    def on_node_clicked(self, name: str):
        # click => highlight upstream vàng
        highlight_upstream(self.hl, name)
    def open_excel(self):
        fp = resolve_data_path()
        open_excel_file(self, fp)
    # -------- Diagram --------
    def build_diagram_name_level(self, sink_name: str, depth: int = 4):
        if self.graph is None:
            return

        self.scene.clear()
        self.hl.clear()
        self.scene.setBackgroundBrush(QBrush(QColor("#0E0F12")))

        # 1) BFS upstream by NAME
        layers: List[List[str]] = [[sink_name]]
        visited: Set[str] = {sink_name}
        sub_edges: List[Edge] = []

        frontier = {sink_name}
        for _ in range(1, depth + 1):
            nxt: Set[str] = set()
            for name in frontier:
                for e in self.graph.to_name_in_edges.get(name, []):
                    sub_edges.append(e)
                    if e.src_name and e.src_name not in visited:
                        visited.add(e.src_name)
                        nxt.add(e.src_name)
            if not nxt:
                break
            layers.append(sorted(nxt))
            frontier = nxt
        
        if len(layers) == 1:
            QMessageBox.information(self, "No upstream", f"Không có upstream cho: {sink_name}")
            return

        # 2) Layout
        box_w, box_h = 320, 145   # taller to show FROM/TO
        x_gap, y_gap = 210, 85
        margin_x, margin_y = 90, 70
        radius = 18

        sink_col = len(layers) - 1

        node_center: Dict[str, QPointF] = {}
        node_item: Dict[str, QGraphicsPathItem] = {}

        def get_from_to_text(name: str) -> Tuple[str, str]:
            from_list = sorted(self.graph.name_from_addrs.get(name, set()))
            to_list = sorted(self.graph.name_to_addrs.get(name, set()))
            return compact_list(from_list, 3), compact_list(to_list, 3)
        def get_to_meta_text(name: str) -> str:
            metas = sorted(self.graph.to_name_meta.get(name, set())) if self.graph else []
            if not metas:
                return ""
            # lấy tối đa 2-3 dòng để không làm thẻ quá cao
            max_show = 3
            if len(metas) <= max_show:
                return "\n".join(metas)
            head = "\n".join(metas[:max_show])
            return f"{head}\n(+{len(metas) - max_show} more)"
        def add_box(name: str, x: float, y: float, layer_index: int):
            fill = self.layer_color(layer_index)
            pen = QPen(QColor("#111827"), 2)
            brush = QBrush(fill)

            rect_item = add_round_rect_item(self.scene, x, y, box_w, box_h, radius, pen, brush)
            rect_item.setData(0, name)  # store NAME for double click
            rect_item.setZValue(0)

            # Line 1: NAME
            t1 = QGraphicsTextItem(name)
            t1.setDefaultTextColor(QColor("#EAF2FF"))
            t1.setFont(QFont("Segoe UI", 12, QFont.Weight.DemiBold))
            t1.setPos(x + 18, y + 18)
            t1.setZValue(1)
            t1.setData(0, name)
            self.scene.addItem(t1)

            # Line 2/3: FROM / TO (modern accent, not neon)
            from_txt, to_txt = get_from_to_text(name)

            t2 = QGraphicsTextItem(f"FROM: {from_txt}")
            t2.setDefaultTextColor(QColor("#A7F3D0"))  # mint soft
            t2.setFont(QFont("Consolas", 10, QFont.Weight.Normal))
            t2.setPos(x + 18, y + 56)
            t2.setZValue(1)
            t2.setData(0, name)
            self.scene.addItem(t2)

            t3 = QGraphicsTextItem(f"TO:   {to_txt}")
            t3.setDefaultTextColor(QColor("#FCA5A5"))  # soft red
            t3.setFont(QFont("Consolas", 10, QFont.Weight.Normal))
            t3.setPos(x + 18, y + 78)
            t3.setZValue(1)
            t3.setData(0, name)
            self.scene.addItem(t3)
            meta_txt = get_to_meta_text(name)
            if meta_txt:
                t4 = QGraphicsTextItem(meta_txt)  # ví dụ: "UCS\t92\t36"
                t4.setDefaultTextColor(QColor("#93C5FD"))  # xanh nhạt
                t4.setFont(QFont("Consolas", 10, QFont.Weight.Normal))
                t4.setPos(x + 18, y + 100)  # nằm dưới TO
                t4.setZValue(1)
                t4.setData(0, name)
                self.scene.addItem(t4)
            node_item[name] = rect_item
            node_center[name] = rect_item.sceneBoundingRect().center()
            self.hl.node_item[name] = rect_item

        # Draw nodes
        for L, names in enumerate(layers):
            col_idx = sink_col - L
            col_x = margin_x + col_idx * (box_w + x_gap)
            for i, nm in enumerate(names):
                y = margin_y + i * (box_h + y_gap)
                add_box(nm, col_x, y, layer_index=L)

        for nm, it in node_item.items():
            node_center[nm] = it.sceneBoundingRect().center()

        # 3) incoming per dst_name
        incoming: Dict[str, Set[str]] = {}
        for e in sub_edges:
            if e.dst_name in node_item and e.src_name in node_item and e.src_name:
                incoming.setdefault(e.dst_name, set()).add(e.src_name)
        
        # 4) edges
        edge_pen = QPen(QColor("#C7CEDB"), 2)
        edge_pen_thick = QPen(QColor("#C7CEDB"), 3)

        def draw_polyline(a: QPointF, b: QPointF, thick: bool = False):
            path = QPainterPath(a)
            midx = (a.x() + b.x()) / 2
            path.lineTo(QPointF(midx, a.y()))
            path.lineTo(QPointF(midx, b.y()))
            path.lineTo(b)

            line_item = QGraphicsPathItem(path)
            line_item.setPen(edge_pen_thick if thick else edge_pen)
            line_item.setZValue(-10)
            self.scene.addItem(line_item)

            arrow_size = 10
            direction = 1 if b.x() >= midx else -1
            p1 = b
            p2 = QPointF(b.x() - direction * arrow_size, b.y() - arrow_size / 2)
            p3 = QPointF(b.x() - direction * arrow_size, b.y() + arrow_size / 2)

            tri = QPainterPath()
            tri.moveTo(p1)
            tri.lineTo(p2)
            tri.lineTo(p3)
            tri.closeSubpath()

            head_item = QGraphicsPathItem(tri)
            head_item.setPen(QPen(QColor("#C7CEDB"), 1))
            head_item.setBrush(QBrush(QColor("#C7CEDB")))
            head_item.setZValue(-9)
            self.scene.addItem(head_item)

            return line_item, head_item   # <-- BẮT BUỘC

        for dst_name, src_names in incoming.items():
            dst_c = node_center[dst_name]
            dst_in = QPointF(dst_c.x() - box_w / 2, dst_c.y())

            src_names = sorted(src_names)
            if len(src_names) == 1:
                s = src_names[0]
                src_c = node_center[s]
                src_out = QPointF(src_c.x() + box_w / 2, src_c.y())
                line_it, head_it = draw_polyline(src_out, dst_in, thick=False)
                register_edge(self.hl, s, dst_name, line_it, head_it)
            else:
                # ---- junction symbol from 'Grid' column (e.g., Σ, Δ) ----
                grid_set = self.graph.dst_name_grids.get(dst_name, set()) if self.graph else set()
                grid_sym = sorted([g for g in grid_set if g])[0] if grid_set else ""

                if not grid_sym:
                    # Grid trống => nối thẳng, KHÔNG junction/dot
                    for s in src_names:
                        src_c = node_center[s]
                        src_out = QPointF(src_c.x() + box_w / 2, src_c.y())
                        line_it, head_it = draw_polyline(src_out, dst_in, thick=False)
                        register_edge(self.hl, s, dst_name, line_it, head_it)

                else:
                    # Grid có ký tự => junction box + chữ to + căn giữa
                    jx = dst_in.x() - 120
                    jy = dst_in.y()

                    jw, jh = 60, 34   # ô to hơn
                    jx0, jy0 = jx - jw / 2, jy - jh / 2

                    j_item = add_round_rect_item(
                        self.scene,
                        jx0, jy0, jw, jh,
                        radius=14,
                        pen=QPen(QColor("#C7CEDB"), 3),
                        brush=QBrush(QColor("#0B1220"))
                    )
                    j_item.setZValue(-8)

                    t = QGraphicsTextItem(grid_sym)
                    t.setDefaultTextColor(QColor("#C7CEDB"))
                    t.setFont(QFont("Segoe UI", 22, QFont.Weight.DemiBold))  # chữ to hơn
                    t.setZValue(-7)
                    self.scene.addItem(t)

                    # căn giữa tuyệt đối trong ô
                    br = t.boundingRect()
                    tx = jx0 + (jw - br.width()) / 2
                    ty = jy0 + (jh - br.height()) / 2
                    t.setPos(tx, ty)
                    register_junction(self.hl, dst_name, j_item, t)

                    j_point = QPointF(jx, jy)
                    for s in src_names:
                        src_c = node_center[s]
                        src_out = QPointF(src_c.x() + box_w / 2, src_c.y())
                        line_it, head_it = draw_polyline(src_out, j_point, thick=False)
                        register_edge(self.hl, s, dst_name, line_it, head_it)

                    j_line, j_head = draw_polyline(j_point, dst_in, thick=True)
                    for s in src_names:
                        register_edge(self.hl, s, dst_name, j_line, j_head)

        rect = self.scene.itemsBoundingRect().adjusted(-200, -200, 200, 200)
        self.scene.setSceneRect(rect)
        # Ensure no previous transform/zoom affects the initial fit, and run
        # fitInView after the widget has been laid out so sizing is correct.
        self.diagram.resetTransform()
        QTimer.singleShot(0, lambda: self.diagram.fitInView(rect, Qt.KeepAspectRatio))

    def _set_table(self, model: QStandardItemModel, df: pd.DataFrame):
        model.clear()
        if df is None or df.empty:
            return
        model.setColumnCount(len(df.columns))
        model.setHorizontalHeaderLabels([str(c) for c in df.columns])
        for r in range(len(df)):
            row_items = []
            for c in df.columns:
                it = QStandardItem(str(df.iloc[r][c]))
                it.setEditable(False)
                row_items.append(it)
            model.appendRow(row_items)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    apply_theme(app)
    w = MainWindow()
    w.show()
    sys.exit(app.exec())
