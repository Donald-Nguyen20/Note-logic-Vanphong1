"""
UCS Logic Reader - PySide6 GUI
Xem file PDF Logic Chart (Toshiba TOSMAP) kem panel du lieu da trich xuat
(Input/Output rows, Logic nodes) tu module extract.py.

Chay:
    python main_app.py
    (mac dinh mo 123.pdf trong cung thu muc; hoac dung menu File > Open de chon file khac)

Yeu cau cai dat:
    pip install pymupdf PySide6
"""
import os
import sys

import fitz
from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QPixmap, QImage, QPen, QColor, QAction
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QHBoxLayout, QVBoxLayout,
    QGraphicsView, QGraphicsScene, QGraphicsRectItem, QLabel,
    QTreeWidget, QTreeWidgetItem, QTabWidget, QPushButton, QSpinBox,
    QFileDialog, QStatusBar, QSplitter, QMessageBox, QSizePolicy,
    QProgressDialog, QInputDialog, QLineEdit,
)

# import cung thu muc
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import extract  # noqa: E402  (module prototype da viet truoc do)
import build_index  # noqa: E402
import cross_ref_index  # noqa: E402
import signal_graph  # noqa: E402
from graph_view import SignalGraphWidget  # noqa: E402


RENDER_DPI = 150


class PdfView(QGraphicsView):
    """Panel hien thi trang PDF da render thanh anh, co the ve overlay (vd highlight)."""

    def __init__(self):
        super().__init__()
        self.scene = QGraphicsScene(self)
        self.setScene(self.scene)
        self.setRenderHints(self.renderHints())
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.pixmap_item = None
        self._user_zoomed = False  # neu nguoi dung da tu zoom, khong tu fit lai khi doi trang

    def show_page(self, doc: fitz.Document, page_index: int, keep_zoom=False):
        self.scene.clear()
        page = doc[page_index]
        zoom = RENDER_DPI / 72.0
        mat = fitz.Matrix(zoom, zoom)
        pix = page.get_pixmap(matrix=mat, alpha=False)
        img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888)
        pixmap = QPixmap.fromImage(img)
        self.pixmap_item = self.scene.addPixmap(pixmap)
        self.scene.setSceneRect(QRectF(pixmap.rect()))
        self._zoom_factor = zoom  # pdf-points -> pixel scale, dung khi ve overlay toa do goc PDF
        if not (keep_zoom and self._user_zoomed):
            self.fit_to_window()

    def fit_to_window(self):
        if self.scene.sceneRect().isEmpty():
            return
        self.fitInView(self.scene.sceneRect(), Qt.KeepAspectRatio)
        self._user_zoomed = False

    def zoom_in(self):
        self.scale(1.25, 1.25)
        self._user_zoomed = True

    def zoom_out(self):
        self.scale(0.8, 0.8)
        self._user_zoomed = True

    def wheelEvent(self, event):
        if event.modifiers() & Qt.ControlModifier:
            factor = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
            self.scale(factor, factor)
            self._user_zoomed = True
            event.accept()
        else:
            super().wheelEvent(event)

    def draw_highlight(self, pdf_bbox, color=QColor(255, 0, 0)):
        """pdf_bbox: [x0,y0,x1,y1] toa do goc trong he PDF (points), se tu quy doi sang pixel da render."""
        if self.pixmap_item is None:
            return
        z = self._zoom_factor
        x0, y0, x1, y1 = pdf_bbox
        rect = QRectF(x0 * z, y0 * z, (x1 - x0) * z, (y1 - y0) * z)
        item = QGraphicsRectItem(rect)
        pen = QPen(color)
        pen.setWidth(2)
        item.setPen(pen)
        self.scene.addItem(item)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.pixmap_item is not None and not self._user_zoomed:
            self.fit_to_window()


class DataPanel(QTabWidget):
    """Panel ben phai: 3 tab Input / Output / Logic Nodes, du lieu tu extract.process_page().

    - Tab Input/Output: click 1 dong -> goi on_jump_requested(row_dict, direction)
      de tim trang lien quan qua index (direction = 'from' hoac 'to').
    - Tab Logic Nodes: click 1 dong -> goi on_highlight_requested(bbox) de ve khung do
      tai cho tren trang hien tai (khong nhay trang).
    """

    def __init__(self, on_jump_requested=None, on_highlight_requested=None):
        super().__init__()
        self.on_jump_requested = on_jump_requested
        self.on_highlight_requested = on_highlight_requested

        self.tree_input = QTreeWidget()
        self.tree_input.setHeaderLabels(["Line Name", "From", "LID"])
        self.addTab(self.tree_input, "Input")

        self.tree_output = QTreeWidget()
        self.tree_output.setHeaderLabels(["LID", "To", "Line Name"])
        self.addTab(self.tree_output, "Output")

        self.tree_nodes = QTreeWidget()
        self.tree_nodes.setHeaderLabels(["Label", "Loai (Gate Type)", "LID do"])
        self.addTab(self.tree_nodes, "Logic Nodes")

        self.tree_input.itemClicked.connect(lambda item, _c: self._io_clicked(item, "from"))
        self.tree_output.itemClicked.connect(lambda item, _c: self._io_clicked(item, "to"))
        self.tree_nodes.itemClicked.connect(self._node_clicked)

    def _io_clicked(self, item, direction):
        row = item.data(0, Qt.UserRole)
        if row and self.on_jump_requested:
            self.on_jump_requested(row, direction)

    def _node_clicked(self, item, _col):
        bbox = item.data(0, Qt.UserRole)
        if bbox and self.on_highlight_requested:
            self.on_highlight_requested(bbox)

    def load_page_data(self, result: dict):
        self.tree_input.clear()
        self.tree_output.clear()
        self.tree_nodes.clear()

        if "error" in result:
            item = QTreeWidgetItem([f"LOI: {result['error']}"])
            self.tree_input.addTopLevelItem(item)
            return

        for row in result["input_rows"]:
            line_name = " / ".join(row.get("line_name", []))
            from_val = " / ".join(row.get("from", []))
            lid = row.get("lid", "")
            item = QTreeWidgetItem([line_name, from_val, lid])
            item.setData(0, Qt.UserRole, row)
            self.tree_input.addTopLevelItem(item)

        for row in result["output_rows"]:
            lid = row.get("lid", "")
            to_val = " / ".join(row.get("to", []))
            line_name = " / ".join(row.get("line_name", []))
            item = QTreeWidgetItem([lid, to_val, line_name])
            item.setData(0, Qt.UserRole, row)
            self.tree_output.addTopLevelItem(item)

        for node in result["logic_nodes"]:
            label = node.get("label", "")
            gate_type = node.get("gate_type") or "(chua phan loai)"
            lid_red = " ".join(node.get("lid_red", []))
            item = QTreeWidgetItem([label, gate_type, lid_red])
            item.setData(0, Qt.UserRole, node.get("bbox"))
            self.tree_nodes.addTopLevelItem(item)


class MainWindow(QMainWindow):
    def __init__(self, pdf_path=None):
        super().__init__()
        self.setWindowTitle("UCS Logic Reader (VP1) - PySide6")
        self.resize(1400, 900)

        self.doc = None
        self.pdf_path = None
        self.index_db_path = None
        self.crossref_db_path = None
        self.graph_db_path = None
        self.current_page = 0
        self.current_page_loop_no = None

        # --- Toolbar gon: chieu cao co dinh, nut nho, khong chiem khong gian thua ---
        toolbar_widget = QWidget()
        toolbar_widget.setMaximumHeight(32)
        toolbar_layout = QHBoxLayout(toolbar_widget)
        toolbar_layout.setContentsMargins(4, 2, 4, 2)
        toolbar_layout.setSpacing(4)

        self.btn_open = QPushButton("Mo PDF...")
        self.btn_prev = QPushButton("<")
        self.btn_next = QPushButton(">")
        self.page_spin = QSpinBox()
        self.page_spin.setMinimum(1)
        self.lbl_total = QLabel("/ 0")
        self.btn_index = QPushButton("Index: chua co")
        self.btn_zoom_out = QPushButton("-")
        self.btn_zoom_in = QPushButton("+")
        self.btn_zoom_fit = QPushButton("Fit")

        for btn in (self.btn_open, self.btn_prev, self.btn_next, self.btn_index,
                    self.btn_zoom_out, self.btn_zoom_in, self.btn_zoom_fit):
            btn.setMaximumHeight(24)
        self.btn_prev.setMaximumWidth(28)
        self.btn_next.setMaximumWidth(28)
        self.btn_open.setMaximumWidth(90)
        self.btn_index.setMaximumWidth(130)
        self.btn_zoom_out.setMaximumWidth(26)
        self.btn_zoom_in.setMaximumWidth(26)
        self.btn_zoom_fit.setMaximumWidth(40)
        self.page_spin.setMaximumWidth(50)
        self.page_spin.setMaximumHeight(24)
        self.lbl_total.setMaximumHeight(24)

        toolbar_layout.addWidget(self.btn_open)
        toolbar_layout.addSpacing(8)
        toolbar_layout.addWidget(self.btn_prev)
        toolbar_layout.addWidget(self.page_spin)
        toolbar_layout.addWidget(self.lbl_total)
        toolbar_layout.addWidget(self.btn_next)
        toolbar_layout.addSpacing(8)
        toolbar_layout.addWidget(self.btn_zoom_out)
        toolbar_layout.addWidget(self.btn_zoom_in)
        toolbar_layout.addWidget(self.btn_zoom_fit)
        toolbar_layout.addSpacing(8)
        toolbar_layout.addWidget(self.btn_index)
        toolbar_layout.addStretch()

        self.btn_index.clicked.connect(lambda: self.ensure_index(force_prompt=True))
        self.btn_zoom_in.clicked.connect(lambda: self.pdf_view.zoom_in())
        self.btn_zoom_out.clicked.connect(lambda: self.pdf_view.zoom_out())
        self.btn_zoom_fit.clicked.connect(lambda: self.pdf_view.fit_to_window())

        self.btn_prev.clicked.connect(self.prev_page)
        self.btn_next.clicked.connect(self.next_page)
        self.btn_open.clicked.connect(self.open_file_dialog)
        self.page_spin.valueChanged.connect(self.go_to_page_from_spin)

        # --- PDF view + Data panel ---
        self.pdf_view = PdfView()
        self.data_panel = DataPanel(on_jump_requested=self.handle_jump_request,
                                     on_highlight_requested=self.highlight_bbox)
        # double-click 1 dong Input/Output -> mo do thi tin hieu cho dong do
        self.data_panel.tree_input.itemDoubleClicked.connect(self._row_to_graph)
        self.data_panel.tree_output.itemDoubleClicked.connect(self._row_to_graph)

        self.graph_widget = SignalGraphWidget()
        self.graph_widget.ensure_db = self.ensure_graph_db
        self.graph_widget.on_jump_to_page = self._graph_jump_to_page

        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(self.pdf_view)
        splitter.addWidget(self.data_panel)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)

        central = QWidget()
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(4, 4, 4, 4)
        main_layout.setSpacing(4)
        # --- Dong toolbar 2: tim kiem Global Tag (Cross Reference chinh thuc) ---
        search_widget = QWidget()
        search_widget.setMaximumHeight(28)
        search_layout = QHBoxLayout(search_widget)
        search_layout.setContentsMargins(4, 0, 4, 2)
        search_layout.setSpacing(4)

        self.lbl_search = QLabel("Tim Global Tag (DY/FR/ER...):")
        self.lbl_search.setMaximumHeight(22)
        self.txt_search = QLineEdit()
        self.txt_search.setPlaceholderText("VD: DY1026")
        self.txt_search.setMaximumHeight(22)
        self.txt_search.setMaximumWidth(200)
        self.btn_search = QPushButton("Tim & Nhay")
        self.btn_search.setMaximumHeight(22)
        self.btn_search.setMaximumWidth(90)

        search_layout.addWidget(self.lbl_search)
        search_layout.addWidget(self.txt_search)
        search_layout.addWidget(self.btn_search)
        search_layout.addStretch()

        self.btn_search.clicked.connect(self.search_global_tag)
        self.txt_search.returnPressed.connect(self.search_global_tag)

        main_layout.addWidget(toolbar_widget)
        main_layout.addWidget(search_widget)

        pdf_page = QWidget()
        pdf_page_layout = QVBoxLayout(pdf_page)
        pdf_page_layout.setContentsMargins(0, 0, 0, 0)
        pdf_page_layout.addWidget(splitter)

        self.outer_tabs = QTabWidget()
        self.outer_tabs.addTab(pdf_page, "Trang PDF & Du lieu")
        self.outer_tabs.addTab(self.graph_widget, "Signal Graph")

        main_layout.addWidget(self.outer_tabs, stretch=1)
        self.setCentralWidget(central)

        self.status = QStatusBar()
        self.setStatusBar(self.status)

        self._build_menu()

        if pdf_path and os.path.exists(pdf_path):
            self.load_pdf(pdf_path)

    def _build_menu(self):
        menu = self.menuBar().addMenu("File")
        act_open = QAction("Mo PDF...", self)
        act_open.triggered.connect(self.open_file_dialog)
        menu.addAction(act_open)

    def open_file_dialog(self):
        path, _ = QFileDialog.getOpenFileName(self, "Chon file PDF Logic Chart", "", "PDF Files (*.pdf)")
        if path:
            self.load_pdf(path)

    def load_pdf(self, path):
        try:
            self.doc = fitz.open(path)
        except Exception as e:
            QMessageBox.critical(self, "Loi", f"Khong mo duoc file:\n{e}")
            return
        self.pdf_path = path
        self.index_db_path = os.path.splitext(path)[0] + ".index.db"
        self.crossref_db_path = os.path.splitext(path)[0] + ".crossref.db"
        self.graph_db_path = os.path.splitext(path)[0] + ".graph.db"
        self.graph_widget.set_db_path(self.graph_db_path)
        self.current_page = 0
        self.page_spin.blockSignals(True)
        self.page_spin.setMaximum(len(self.doc))
        self.page_spin.setValue(1)
        self.page_spin.blockSignals(False)
        self.lbl_total.setText(f"/ {len(self.doc)}")
        self.setWindowTitle(f"UCS Logic Reader - {os.path.basename(path)}")
        self._update_index_button_label()
        self.show_page(0)

    def show_page(self, index):
        if self.doc is None:
            return
        index = max(0, min(index, len(self.doc) - 1))
        self.current_page = index
        self.status.showMessage(f"Dang xu ly trang {index+1}/{len(self.doc)} ...")
        QApplication.processEvents()

        self.pdf_view.show_page(self.doc, index, keep_zoom=True)

        page = self.doc[index]
        result = extract.process_page(page, index)
        self.data_panel.load_page_data(result)
        self.current_page_loop_no, _ = build_index.get_page_loop_sheet(page)

        self.page_spin.blockSignals(True)
        self.page_spin.setValue(index + 1)
        self.page_spin.blockSignals(False)

        if "error" in result:
            self.status.showMessage(f"Trang {index+1}: LOI trich xuat - {result['error']}")
        else:
            self.status.showMessage(
                f"Trang {index+1}/{len(self.doc)} | "
                f"Input: {result['num_input_rows']} | Output: {result['num_output_rows']} | "
                f"Nodes: {result['num_nodes']} ({result['num_classified_nodes']} phan loai duoc) | "
                f"Junction dots: {result['num_junction_dots']}"
            )

    def prev_page(self):
        self.show_page(self.current_page - 1)

    def next_page(self):
        self.show_page(self.current_page + 1)

    def go_to_page_from_spin(self, value):
        target = value - 1
        if target != self.current_page:
            self.show_page(target)

    def highlight_bbox(self, bbox):
        self.pdf_view.draw_highlight(bbox)

    # ---------------- Index (cho tinh nang click-jump xuyen trang) ----------------

    def _update_index_button_label(self):
        if self.index_db_path and os.path.exists(self.index_db_path):
            self.btn_index.setText("Index: san sang")
        else:
            self.btn_index.setText("Index: chua co")

    def ensure_index(self, force_prompt=False):
        """Kiem tra index da ton tai chua; neu chua (hoac nguoi dung bam nut) hoi co muon build khong."""
        if self.doc is None:
            return False
        has_index = self.index_db_path and os.path.exists(self.index_db_path)
        if has_index and not force_prompt:
            return True

        msg = ("Chua co index de nhay trang.\nBuild index (~1 phut cho file lon)?"
               if not has_index else
               "Build lai index cho file nay? (~1 phut cho file lon)")
        reply = QMessageBox.question(self, "Build Index", msg,
                                      QMessageBox.Yes | QMessageBox.No)
        if reply != QMessageBox.Yes:
            return has_index

        total = len(self.doc)
        progress = QProgressDialog("Dang build index...", "Huy", 0, total, self)
        progress.setWindowTitle("Build Index")
        progress.setMinimumDuration(0)
        progress.setValue(0)

        cancelled = {"flag": False}

        def on_progress(cur, tot, n_entries):
            progress.setLabelText(f"Trang {cur}/{tot} - da index {n_entries} muc")
            progress.setValue(cur)
            QApplication.processEvents()
            if progress.wasCanceled():
                cancelled["flag"] = True

        stats = build_index.build_index_for_pdf(self.pdf_path, self.index_db_path,
                                                  progress_callback=on_progress)
        progress.close()

        if "error" in stats:
            QMessageBox.critical(self, "Loi build Index", stats["error"])
            return has_index

        self._update_index_button_label()

        QMessageBox.information(
            self, "Build Index xong",
            f"Tong trang: {stats['total_pages']}\n"
            f"Trang xu ly duoc: {stats['ok_pages']}\n"
            f"Trang bo qua (khac loai sheet): {len(stats['skipped_pages'])}\n"
            f"Tong so muc index: {stats['num_entries']}\n"
            f"Thoi gian: {stats['elapsed_sec']:.1f}s"
        )
        return True

    # ---------------- Click-jump xu ly (Phuong an A: minh bach do tin cay) ----------------

    def handle_jump_request(self, row: dict, direction: str):
        """
        row: dict cua dong duoc click (tu extract.py), direction = 'from' hoac 'to'.

        THUAT TOAN MOI (chinh xac, khong con mo ho): theo Logic Tool manual (6F6S0341,
        muc 5.2.7 'Sheet jump'), ma 5 chu so trong cot From/To la DIA CHI TRANG
        (Loop No 3 chu so + Sheet No 2 chu so), KHONG PHAI dia chi diem tin hieu duy nhat.
        Vi vay chi can giai ma truc tiep -> luon ra DUNG 1 trang cho moi ma, khong can
        tim kiem/xep hang/canh bao mo ho nhu truoc nua.

        - direction='from' (click dong o tab Input): moi ma giai ma ra dung 1 trang NGUON.
        - direction='to'   (click dong o tab Output): moi ma giai ma ra dung 1 trang DICH.
          (1 dong Output co the co nhieu ma = nhieu trang dich hop le, day la fan-out
          THAT SU, khong phai nhieu lua chon mo ho.)
        """
        if not self.ensure_index():
            return

        codes = extract.numeric_codes(row.get(direction, []))
        if not codes:
            QMessageBox.information(self, "Khong the nhay",
                                     "Dong nay khong co ma dia chi so hop le de tra cuu.")
            return

        line_name_hint = " / ".join(row.get("line_name", []))

        targets = []
        failed_codes = []
        for code in codes:
            page_index = build_index.find_page_by_code(self.index_db_path, code)
            if page_index is None:
                failed_codes.append(code)
                continue
            match = build_index.find_matching_row_on_page(
                self.index_db_path, page_index, line_name_hint)
            targets.append({
                "code": code, "page_index": page_index,
                "match": match,
            })

        if not targets:
            QMessageBox.information(
                self, "Khong tim thay",
                f"Khong giai ma duoc trang cho ma {codes}.\n"
                f"(Co the trang dich thuoc loai sheet khac - VD Parameter List/Cross "
                f"Reference - bi bo qua khi build index.)"
            )
            return

        if len(targets) == 1:
            t = targets[0]
            bbox = t["match"]["bbox"] if t["match"] else None
            self.jump_to_page(t["page_index"], bbox=bbox)
            note = "khop dung dong" if t["match"] else "chua xac dinh dong chinh xac, tu doi chieu Line Name"
            self.status.showMessage(
                f"Da nhay toi trang {t['page_index']+1} (ma {t['code']} = Loop/Sheet, {note})")
            if failed_codes:
                self.status.showMessage(
                    self.status.currentMessage() + f" | Khong giai ma duoc: {failed_codes}")
            return

        # Nhieu trang dich hop le (fan-out that su, khong phai mo ho) -> cho chon xem truoc
        options = [
            f"Trang {t['page_index']+1} (mã {t['code']})"
            + (f" — khớp: {t['match']['line_name']}" if t["match"] else " — (tự đối chiếu Line Name)")
            for t in targets
        ]
        choice, ok = QInputDialog.getItem(
            self, "Tín hiệu tỏa ra nhiều trang (fan-out)",
            f"Tín hiệu này đi tới {len(targets)} trang khác nhau — chọn trang muốn xem:",
            options, 0, False
        )
        if ok and choice:
            idx = options.index(choice)
            t = targets[idx]
            bbox = t["match"]["bbox"] if t["match"] else None
            self.jump_to_page(t["page_index"], bbox=bbox)
            self.status.showMessage(f"Da nhay toi trang {t['page_index']+1} (ma {t['code']})")

    def jump_to_page(self, page_index, bbox=None):
        self.show_page(page_index)
        if bbox:
            self.pdf_view.draw_highlight(bbox, color=QColor(0, 128, 255))

    # ---------------- Signal Graph (Giai doan 1) ----------------

    def ensure_graph_db(self, force_prompt=False):
        """Kiem tra graph DB; neu chua co (hoac bam nut) thi hoi build."""
        if self.doc is None:
            return False
        has_db = self.graph_db_path and os.path.exists(self.graph_db_path)
        if has_db and not force_prompt:
            return True

        msg = ("Chua co Signal Graph.\nBuild do thi tin hieu tu file nay?"
               if not has_db else "Build lai Signal Graph cho file nay?")
        if QMessageBox.question(self, "Build Signal Graph", msg,
                                QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
            return has_db

        total = len(self.doc)
        progress = QProgressDialog("Dang build Signal Graph...", "Huy", 0, total, self)
        progress.setWindowTitle("Build Signal Graph")
        progress.setMinimumDuration(0)
        progress.setValue(0)

        def on_progress(cur, tot):
            progress.setMaximum(tot)
            progress.setValue(cur)
            QApplication.processEvents()

        stats = signal_graph.build_graph_db(
            self.pdf_path, self.graph_db_path, progress_callback=on_progress)
        progress.close()

        if "error" in stats:
            QMessageBox.critical(self, "Loi build Signal Graph", stats["error"])
            return has_db

        QMessageBox.information(
            self, "Build Signal Graph xong",
            f"Node tin hieu: {stats['num_signal_nodes']}\n"
            f"Node terminal (he ngoai/trang ngoai): {stats['num_terminal_nodes']}\n"
            f"So canh: {stats['num_edges']}\n"
            f"Thoi gian: {stats['elapsed_sec']:.1f}s"
        )
        return True

    def _graph_jump_to_page(self, page_index, bbox=None):
        """Callback tu graph_view: nhay khung PDF toi trang cua node (va chuyen ve tab PDF)."""
        self.outer_tabs.setCurrentIndex(0)
        self.jump_to_page(page_index, bbox=bbox)

    def _row_to_graph(self, item, _col=0):
        """Double-click 1 dong Input/Output -> mo do thi cho tin hieu do."""
        row = item.data(0, Qt.UserRole)
        if not isinstance(row, dict):
            return
        label = signal_graph.row_label(row)
        if not label:
            return
        self.outer_tabs.setCurrentWidget(self.graph_widget)
        self.graph_widget.focus_signal(label)

    # ---------------- Cross Reference List (Global Tag DY/FR/ER...) ----------------

    def ensure_crossref_index(self):
        if self.doc is None:
            return False
        if self.crossref_db_path and os.path.exists(self.crossref_db_path):
            return True

        reply = QMessageBox.question(
            self, "Build Cross Reference Index",
            "Chua co index cho Global Tag (DY/FR/ER...).\n"
            "Build tu bang 'Cross Reference List' chinh thuc trong file "
            "(co the mat vai phut voi file lon)?",
            QMessageBox.Yes | QMessageBox.No)
        if reply != QMessageBox.Yes:
            return False

        progress = QProgressDialog("Dang build Cross Reference Index...", "Huy", 0, 100, self)
        progress.setWindowTitle("Build Cross Reference Index")
        progress.setMinimumDuration(0)
        progress.setValue(0)

        def on_progress(stage, cur, total):
            progress.setLabelText(stage)
            progress.setMaximum(max(total, 1))
            progress.setValue(cur)
            QApplication.processEvents()

        stats = cross_ref_index.build_cross_ref_index(
            self.pdf_path, self.crossref_db_path, progress_callback=on_progress)
        progress.close()

        if "error" in stats:
            QMessageBox.warning(self, "Khong tim thay", stats["error"])
            return False

        QMessageBox.information(
            self, "Build xong",
            f"Trang Cross Ref List: {stats['cross_ref_pages'][0]+1} -> {stats['cross_ref_pages'][1]+1}\n"
            f"Tong so Global Tag: {stats['total_entries']}\n"
            f"Map duoc sang trang: {stats['matched_page']}\n"
            f"Khong map duoc: {stats['unmatched_page']}"
        )
        return True

    def search_global_tag(self):
        tag = self.txt_search.text().strip()
        if not tag:
            return
        if not self.ensure_crossref_index():
            return

        results = cross_ref_index.lookup_line_no(self.crossref_db_path, tag)
        if not results:
            QMessageBox.information(self, "Khong tim thay",
                                     f"Khong tim thay Global Tag nao khop voi '{tag}'.")
            return

        if len(results) == 1:
            r = results[0]
            if r["page_index"] is None:
                QMessageBox.information(
                    self, "Khong xac dinh duoc trang",
                    f"Tim thay {r['line_no']} tai dia chi {r['loop']}-{r['sheet']}-{r['block']} "
                    f"nhung khong map duoc sang trang PDF (co the trang do khong con trong file nay)."
                )
                return
            self.status.showMessage(
                f"Tim thay {r['line_no']} tai {r['loop']}-{r['sheet']}-{r['block']}, "
                f"nhay toi trang {r['page_index']+1}")
            self.jump_to_page(r["page_index"])
            return

        options = [
            f"{r['line_no']}  ({r['loop']}-{r['sheet']}-{r['block']}, trang "
            f"{(r['page_index']+1) if r['page_index'] is not None else '?'})"
            for r in results
        ]
        choice, ok = QInputDialog.getItem(
            self, "Chon Global Tag", f"Tim thay {len(results)} ket qua:", options, 0, False
        )
        if ok and choice:
            idx = options.index(choice)
            r = results[idx]
            if r["page_index"] is not None:
                self.jump_to_page(r["page_index"])


def main():
    app = QApplication(sys.argv)

    script_dir = os.path.dirname(os.path.abspath(__file__))
    default_pdf = os.path.join(script_dir, "123.pdf")
    pdf_path = sys.argv[1] if len(sys.argv) > 1 else default_pdf

    win = MainWindow(pdf_path if os.path.exists(pdf_path) else None)
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()