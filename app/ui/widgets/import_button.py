from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFileDialog, QPushButton

_PHOTO_FILTER = "施工照片 (*.jpg *.jpeg *.png *.JPG *.JPEG *.PNG)"


class ImportButton(QPushButton):
    """Button that opens a file dialog and emits selected photo paths.

    In Task 3 this emits paths directly; Task 4 will wire a
    WorkerRunner-based import service behind the signal.
    """

    imported = Signal(tuple)

    def __init__(self, parent=None) -> None:
        super().__init__("导入照片", parent)
        self.clicked.connect(self._on_clicked)

    def _on_clicked(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "选择施工照片",
            "",
            _PHOTO_FILTER,
        )
        if paths:
            self.imported.emit(tuple(Path(p) for p in paths))
