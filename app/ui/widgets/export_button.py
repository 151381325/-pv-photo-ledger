from datetime import date
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFileDialog, QPushButton


class ExportButton(QPushButton):
    export_requested = Signal(Path)

    def __init__(self, parent=None) -> None:
        super().__init__("导出 Excel", parent)
        self.setEnabled(False)
        self.clicked.connect(self._on_clicked)

    def set_record_count(self, count: int) -> None:
        self.setEnabled(count > 0)

    def _default_filename(self) -> str:
        today = date.today().isoformat()
        return f"施工照片台账_{today}.xlsx"

    def _on_clicked(self) -> None:
        path_str, _ = QFileDialog.getSaveFileName(
            self, "导出施工照片台账", self._default_filename(),
            "Excel 文件 (*.xlsx)",
        )
        if path_str:
            self.export_requested.emit(Path(path_str))
