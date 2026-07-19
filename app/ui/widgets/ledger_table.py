from collections.abc import Sequence

from PySide6.QtCore import QItemSelectionModel, QSignalBlocker, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.domain.models import PhotoRecord

_COLUMNS = ("序号", "拍摄日期", "原文件名", "项目名称", "施工区域", "方阵", "施工工序", "状态")


class LedgerTable(QWidget):
    selection_changed = Signal(tuple)
    double_clicked = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._table = QTableWidget()
        self._table.setColumnCount(len(_COLUMNS))
        self._table.setHorizontalHeaderLabels(_COLUMNS)
        self._table.setSelectionBehavior(QTableWidget.SelectRows)
        self._table.setSelectionMode(QTableWidget.ExtendedSelection)
        self._table.setEditTriggers(QTableWidget.NoEditTriggers)
        self._table.horizontalHeader().setStretchLastSection(True)
        self._table.verticalHeader().setVisible(False)
        self._table.itemSelectionChanged.connect(self._emit_selection)
        self._table.cellDoubleClicked.connect(self._on_double_click)

        layout = QVBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._table)
        self.setLayout(layout)

        self._photos: tuple[PhotoRecord, ...] = ()

    def set_photos(self, photos: Sequence[PhotoRecord]) -> None:
        self._photos = tuple(photos)
        self._table.setRowCount(len(self._photos))
        for row, photo in enumerate(self._photos):
            self._table.setItem(row, 0, QTableWidgetItem(str(photo.sequence)))
            self._table.setItem(row, 1, QTableWidgetItem(photo.captured_at[:10]))
            self._table.setItem(row, 2, QTableWidgetItem(photo.original_file_name))
            self._table.setItem(row, 3, QTableWidgetItem(photo.project_name))
            self._table.setItem(row, 4, QTableWidgetItem(photo.area))
            self._table.setItem(row, 5, QTableWidgetItem(photo.array_name))
            self._table.setItem(row, 6, QTableWidgetItem(photo.process))
            status = QTableWidgetItem(photo.archive_status.value)
            if photo.archive_status.value == "missing":
                status.setForeground(QColor("red"))
            self._table.setItem(row, 7, status)
        self._table.resizeColumnsToContents()

    def selected_ids(self) -> tuple[str, ...]:
        ids: list[str] = []
        for row in range(self._table.rowCount()):
            if (
                self._table.item(row, 0) is not None
                and self._table.item(row, 0).isSelected()
                and row < len(self._photos)
            ):
                ids.append(self._photos[row].id)
        return tuple(ids)

    def set_selected_ids(self, ids: set[str]) -> None:
        with QSignalBlocker(self._table):
            self._table.clearSelection()
            sel_model = self._table.selectionModel()
            if sel_model is None:
                return
            for row in range(self._table.rowCount()):
                if row < len(self._photos) and self._photos[row].id in ids:
                    sel_model.select(
                        self._table.model().index(row, 0),
                        QItemSelectionModel.SelectionFlag.Select
                        | QItemSelectionModel.SelectionFlag.Rows,
                    )

    def _emit_selection(self) -> None:
        self.selection_changed.emit(self.selected_ids())

    def _on_double_click(self, row: int, col: int) -> None:
        if 0 <= row < len(self._photos):
            self.double_clicked.emit(self._photos[row].id)
