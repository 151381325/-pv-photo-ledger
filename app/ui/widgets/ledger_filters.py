from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QGroupBox,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)

from app.ui.ledger_filters import LedgerFilters as LedgerFiltersData


class LedgerFilterWidget(QWidget):
    filters_changed = Signal(object)  # LedgerFiltersData

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)

        self._date = QLineEdit()
        self._date.setPlaceholderText("YYYY-MM-DD")
        self._project = QLineEdit()
        self._area = QLineEdit()
        self._array = QLineEdit()
        self._process = QLineEdit()
        self._status = QComboBox()
        self._status.addItems(["", "pending", "archived", "missing", "failed"])
        self._keyword = QLineEdit()
        self._keyword.setPlaceholderText("搜索文件名、说明、备注")

        form = QFormLayout()
        form.addRow("日期", self._date)
        form.addRow("项目", self._project)
        form.addRow("区域", self._area)
        form.addRow("方阵", self._array)
        form.addRow("工序", self._process)
        form.addRow("状态", self._status)
        form.addRow("关键词", self._keyword)

        group = QGroupBox("筛选")
        group.setLayout(form)

        layout = QVBoxLayout()
        layout.addWidget(group)
        layout.addStretch()
        self.setLayout(layout)

        for w in (self._date, self._project, self._area, self._array,
                  self._process, self._keyword):
            w.textChanged.connect(self._emit)  # type: ignore[attr-defined]
        self._status.currentTextChanged.connect(self._emit)  # type: ignore[attr-defined]

    def current_filters(self) -> LedgerFiltersData:
        return LedgerFiltersData(
            date=self._date.text().strip(),
            project_name=self._project.text().strip(),
            area=self._area.text().strip(),
            array_name=self._array.text().strip(),
            process=self._process.text().strip(),
            archive_status=self._status.currentText(),
            keyword=self._keyword.text().strip(),
        )

    def _emit(self) -> None:
        self.filters_changed.emit(self.current_filters())
