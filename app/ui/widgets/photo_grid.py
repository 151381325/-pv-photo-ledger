from collections.abc import Sequence

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import QListWidget, QListWidgetItem, QVBoxLayout, QWidget

from app.domain.models import PhotoRecord

_PLACEHOLDER_SIZE = 200


class PhotoGrid(QWidget):
    selection_changed = Signal(tuple)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._list = QListWidget()
        self._list.setViewMode(QListWidget.IconMode)
        self._list.setIconSize(self._list.iconSize())
        self._list.setResizeMode(QListWidget.Adjust)
        self._list.setSelectionMode(QListWidget.ExtendedSelection)
        self._list.itemSelectionChanged.connect(self._emit_selection)

        layout = QVBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._list)
        self.setLayout(layout)

        self._photos: tuple[PhotoRecord, ...] = ()

    def set_photos(self, photos: Sequence[PhotoRecord]) -> None:
        self._photos = tuple(photos)
        self._list.clear()
        for photo in self._photos:
            item = QListWidgetItem()
            item.setData(Qt.UserRole, photo.id)
            item.setText(photo.original_file_name)
            thumb = QPixmap(str(photo.thumbnail_cache_path))
            if thumb.isNull():
                thumb = QPixmap(_PLACEHOLDER_SIZE, _PLACEHOLDER_SIZE)
                thumb.fill(Qt.gray)
            item.setIcon(QIcon(thumb))
            self._list.addItem(item)

    def selected_ids(self) -> tuple[str, ...]:
        ids: list[str] = []
        for item in self._list.selectedItems():
            photo_id = item.data(Qt.UserRole)
            if photo_id:
                ids.append(photo_id)
        return tuple(ids)

    def set_selected_ids(self, ids: set[str]) -> None:
        with QSignalBlocker(self._list):
            self._list.clearSelection()
            for row in range(self._list.count()):
                item = self._list.item(row)
                if item and item.data(Qt.UserRole) in ids:
                    item.setSelected(True)

    def _emit_selection(self) -> None:
        self.selection_changed.emit(self.selected_ids())
