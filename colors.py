from PySide6.QtGui import QColor


# ================== UTILITY ==================
def get_text_color_for_background(bg_color: QColor) -> QColor:
    """Return readable text color (#000... or #FFF...) for given background color.
    Uses relative luminance to pick white or very-dark text for contrast.
    """
    try:
        r = bg_color.red() / 255.0
        g = bg_color.green() / 255.0
        b = bg_color.blue() / 255.0

        def adj(c):
            return c / 12.92 if c <= 0.03928 else pow((c + 0.055) / 1.055, 2.4)

        L = 0.2126 * adj(r) + 0.7152 * adj(g) + 0.0722 * adj(b)
        return QColor("#0B1220") if L > 0.5 else QColor("#FFFFFF")
    except Exception:
        return QColor("#FFFFFF")

# ================== PRIMARY COLORS (LIGHT NAVY PRO) ==================
class Colors:
    """Central color palette for the application (LIGHT NAVY PRO)."""

    # ===== Light backgrounds =====
    BG_PRIMARY   = "#EEF3FF"   # main background (very light blue-gray)
    BG_SECONDARY = "#E3ECFF"   # panels / secondary containers
    BG_TERTIARY  = "#D6E4FF"   # cards / raised panels

    # ===== Gradient layers (softer, still colorful) =====
    LAYER_GRADIENT = [
        "#00B7D6",  # cyan
        "#1D8DFF",  # blue
        "#6A5CFF",  # purple
        "#E83E8C",  # magenta
        "#FF7A1A",  # orange
        "#FFB000",  # gold
        "#E64545",  # red
    ]

    # ===== Text colors =====
    TEXT_PRIMARY   = "#0B1220"  # almost-black (navy ink)
    TEXT_SECONDARY = "#334155"  # slate
    TEXT_ACCENT    = "#006DFF"  # calm blue accent

    # ===== Semantic colors =====
    FROM_LABEL = "#0F766E"      # teal (darker for light bg)
    TO_LABEL   = "#B42318"      # red (darker for light bg)
    EDGE_COLOR = "#64748B"      # slate line

    # ===== Interaction =====
    HOVER    = "#FFB000"        # gold
    SELECTED = "#006DFF"        # blue
    ERROR    = "#DC2626"        # red
    SUCCESS  = "#16A34A"        # green

    # ===== Toolbar Theme (light) =====
    TOOLBAR_BG     = "#D7E3FF"  # light slate-blue
    TOOLBAR_ACCENT = "#0B1220"  # dark text

    # ===== Buttons (light UI) =====
    BTN_PRIMARY        = "#006DFF"
    BTN_PRIMARY_HOVER  = "#1D8DFF"
    BTN_SECONDARY      = "#6A5CFF"
    BTN_SECONDARY_HOVER= "#7E74FF"
    BTN_TEXT_ON_SOLID  = "#FFFFFF"

    BTN_NEUTRAL        = "#E6EEFF"
    BTN_NEUTRAL_HOVER  = "#D6E4FF"
    BTN_NEUTRAL_TEXT   = "#0B1220"
    BTN_BORDER         = "#9DB6FF"

    # ===== Input fields (light) =====
    INPUT_BG            = "#F6F9FF"
    INPUT_BORDER        = "#9DB6FF"
    INPUT_BORDER_ACTIVE = "#006DFF"
    INPUT_TEXT          = "#0B1220"
    INPUT_PLACEHOLDER   = "#64748B"

    # ===== Tabs (light) =====
    TAB_BG     = "#E3ECFF"
    TAB_BORDER = "#B7CCFF"

    # ===== Table (light) =====
    TABLE_BG                = "#F6F9FF"
    TABLE_ROW_ALT           = "#EEF3FF"
    TABLE_HEADER_BG         = "#D7E3FF"
    TABLE_HEADER_TEXT       = "#0B1220"
    TABLE_GRID              = "#C7D7FF"
    TABLE_ROW_SELECTED      = "#006DFF"
    TABLE_ROW_SELECTED_TEXT = "#FFFFFF"


# ================== STYLESHEETS ==================
class StyleSheets:
    """Generate stylesheets for Qt widgets."""

    @staticmethod
    def toolbar_widget() -> str:
        return f"""
            QWidget {{
                background-color: {Colors.TOOLBAR_BG};
            }}
        """

    @staticmethod
    def toolbar_label() -> str:
        return f"""
            QLabel {{
                color: {Colors.TOOLBAR_ACCENT};
                font-size: 10px;
                font-weight: 600;
            }}
        """

    @staticmethod
    def toolbar_button() -> str:
        """Toolbar-specific button style (uses primary tone but smaller radius)."""
        return f"""
            QPushButton {{
                background-color: {Colors.BTN_PRIMARY};
                color: {Colors.BTN_TEXT_ON_SOLID};
                border: 1px solid {Colors.BTN_PRIMARY};
                border-radius: 6px;
                padding: 6px 10px;
                font-weight: 700;
                font-size: 10px;
            }}
            QPushButton:hover {{
                background-color: {Colors.BTN_PRIMARY_HOVER};
                border: 1px solid {Colors.BTN_PRIMARY_HOVER};
            }}
            QPushButton:pressed {{
                background-color: {Colors.BTN_PRIMARY};
            }}
        """

    @staticmethod
    def toolbar_input() -> str:
        return f"""
            QLineEdit {{
                background-color: {Colors.INPUT_BG};
                color: {Colors.INPUT_TEXT};
                border: 1.5px solid {Colors.INPUT_BORDER};
                border-radius: 8px;
                padding: 7px 10px;
                font-size: 10px;
            }}
            QLineEdit:focus {{
                border: 2px solid {Colors.INPUT_BORDER_ACTIVE};
                background-color: {Colors.INPUT_BG};
            }}
        """

    @staticmethod
    def toolbar_spinbox() -> str:
        return f"""
            QSpinBox {{
                background-color: {Colors.INPUT_BG};
                color: {Colors.INPUT_TEXT};
                border: 1.5px solid {Colors.INPUT_BORDER};
                border-radius: 8px;
                padding: 6px 8px;
                font-size: 10px;
            }}
            QSpinBox:focus {{
                border: 2px solid {Colors.INPUT_BORDER_ACTIVE};
            }}
        """

    @staticmethod
    def toolbar_checkbox() -> str:
        return f"""
            QCheckBox {{
                color: {Colors.TOOLBAR_ACCENT};
                font-size: 10px;
                spacing: 8px;
            }}
            QCheckBox::indicator {{
                width: 16px;
                height: 16px;
            }}
            QCheckBox::indicator:unchecked {{
                background-color: {Colors.INPUT_BG};
                border: 1.5px solid {Colors.INPUT_BORDER};
                border-radius: 4px;
            }}
            QCheckBox::indicator:checked {{
                background-color: {Colors.BTN_PRIMARY};
                border: 1.5px solid {Colors.BTN_PRIMARY};
                border-radius: 4px;
            }}
        """

    @staticmethod
    def button_primary() -> str:
        return f"""
            QPushButton {{
                background-color: {Colors.BTN_PRIMARY};
                color: {Colors.BTN_TEXT_ON_SOLID};
                border: 1px solid {Colors.BTN_PRIMARY};
                border-radius: 10px;
                padding: 8px 14px;
                font-weight: 700;
                font-size: 11px;
            }}
            QPushButton:hover {{
                background-color: {Colors.BTN_PRIMARY_HOVER};
                border: 1px solid {Colors.BTN_PRIMARY_HOVER};
            }}
            QPushButton:pressed {{
                background-color: {Colors.BTN_PRIMARY};
            }}
            QPushButton:disabled {{
                background-color: #A7C7FF;
                border-color: #A7C7FF;
                color: rgba(255,255,255,0.85);
            }}
        """

    @staticmethod
    def button_secondary() -> str:
        return f"""
            QPushButton {{
                background-color: {Colors.BTN_SECONDARY};
                color: {Colors.BTN_TEXT_ON_SOLID};
                border: 1px solid {Colors.BTN_SECONDARY};
                border-radius: 10px;
                padding: 8px 14px;
                font-weight: 700;
                font-size: 11px;
            }}
            QPushButton:hover {{
                background-color: {Colors.BTN_SECONDARY_HOVER};
                border: 1px solid {Colors.BTN_SECONDARY_HOVER};
            }}
            QPushButton:pressed {{
                background-color: {Colors.BTN_SECONDARY};
            }}
        """

    @staticmethod
    def button_neutral() -> str:
        return f"""
            QPushButton {{
                background-color: {Colors.BTN_NEUTRAL};
                color: {Colors.BTN_NEUTRAL_TEXT};
                border: 1px solid {Colors.BTN_BORDER};
                border-radius: 10px;
                padding: 8px 14px;
                font-weight: 700;
                font-size: 11px;
            }}
            QPushButton:hover {{
                background-color: {Colors.BTN_NEUTRAL_HOVER};
                border: 1px solid {Colors.INPUT_BORDER_ACTIVE};
            }}
            QPushButton:pressed {{
                background-color: {Colors.BTN_NEUTRAL};
            }}
        """

    @staticmethod
    def table_view() -> str:
        return f"""
            QTableView {{
                background-color: {Colors.TABLE_BG};
                alternate-background-color: {Colors.TABLE_ROW_ALT};
                color: {Colors.TEXT_PRIMARY};
                gridline-color: {Colors.TABLE_GRID};
                border: 1px solid {Colors.TAB_BORDER};
                border-radius: 10px;
            }}
            QTableView::item {{
                padding: 6px;
            }}
            QTableView::item:selected {{
                background-color: {Colors.TABLE_ROW_SELECTED};
                color: {Colors.TABLE_ROW_SELECTED_TEXT};
            }}
            QHeaderView::section {{
                background-color: {Colors.TABLE_HEADER_BG};
                color: {Colors.TABLE_HEADER_TEXT};
                padding: 7px;
                border: none;
                border-right: 1px solid {Colors.TABLE_GRID};
                font-weight: 800;
            }}
        """


def apply_theme(app) -> None:
    """Apply the complete LIGHT NAVY PRO theme to the application."""
    stylesheet = f"""
        QApplication, QMainWindow {{
            background-color: {Colors.BG_PRIMARY};
            color: {Colors.TEXT_PRIMARY};
        }}

        QWidget {{
            background-color: {Colors.BG_PRIMARY};
            color: {Colors.TEXT_PRIMARY};
        }}

        /* Tabs */
        QTabWidget::pane {{
            border: 1px solid {Colors.TAB_BORDER};
            background-color: {Colors.TAB_BG};
            border-radius: 10px;
        }}
        QTabWidget > QWidget {{
            background-color: {Colors.TAB_BG};
        }}
        QTabBar::tab {{
            background-color: {Colors.BG_SECONDARY};
            color: {Colors.TEXT_SECONDARY};
            padding: 8px 16px;
            border: 1px solid {Colors.TAB_BORDER};
            border-bottom: none;
            border-top-left-radius: 10px;
            border-top-right-radius: 10px;
            margin-right: 6px;
            font-weight: 700;
        }}
        QTabBar::tab:selected {{
            background-color: {Colors.BG_TERTIARY};
            color: {Colors.TEXT_PRIMARY};
            border: 1px solid {Colors.INPUT_BORDER_ACTIVE};
        }}
        QTabBar::tab:hover {{
            color: {Colors.TEXT_PRIMARY};
            border-color: {Colors.INPUT_BORDER_ACTIVE};
        }}

        /* Scrollbar (light) */
        QScrollBar:vertical {{
            background: transparent;
            width: 10px;
            margin: 2px;
        }}
        QScrollBar::handle:vertical {{
            background: #B7CCFF;
            border-radius: 5px;
            min-height: 24px;
        }}
        QScrollBar::handle:vertical:hover {{
            background: #9DB6FF;
        }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
            height: 0px;
        }}
    """
    app.setStyle("Fusion")
    app.setStyleSheet(stylesheet)
