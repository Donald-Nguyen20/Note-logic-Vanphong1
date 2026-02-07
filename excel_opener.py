# excel_opener.py
from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QMessageBox, QWidget


def open_excel_file(parent: Optional[QWidget], excel_path: Path) -> bool:
    """
    Open an Excel file with the OS default application.

    Args:
        parent: QWidget parent for message boxes (can be None).
        excel_path: Path to the Excel file.

    Returns:
        True if the open request was accepted, False otherwise.
    """
    try:
        fp = excel_path.resolve()
    except Exception:
        fp = excel_path

    if not fp.exists():
        QMessageBox.warning(parent, "Missing file", f"Không tìm thấy file:\n{fp}")
        return False

    ok = QDesktopServices.openUrl(QUrl.fromLocalFile(str(fp)))
    if not ok:
        QMessageBox.warning(parent, "Open failed", f"Không mở được file:\n{fp}")
        return False

    return True