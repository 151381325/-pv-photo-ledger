from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFormLayout,
    QGroupBox,
    QLabel,
    QLineEdit,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app.domain.models import PhotoPatch, PhotoRecord


class PhotoEditor(QWidget):
    saved = Signal(str, PhotoPatch)  # photo_id, patch

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)

        self._info_label = QLabel("未选择照片")
        self._project_edit = QLineEdit()
        self._area_edit = QLineEdit()
        self._array_edit = QLineEdit()
        self._process_edit = QLineEdit()
        self._contractor_edit = QLineEdit()
        self._description_edit = QTextEdit()
        self._notes_edit = QTextEdit()
        self._save_button = QPushButton("保存")
        self._save_button.setEnabled(False)

        form = QFormLayout()
        form.addRow("项目名称", self._project_edit)
        form.addRow("施工区域", self._area_edit)
        form.addRow("方阵", self._array_edit)
        form.addRow("施工工序", self._process_edit)
        form.addRow("施工单位", self._contractor_edit)
        form.addRow("照片说明", self._description_edit)
        form.addRow("备注", self._notes_edit)

        group = QGroupBox("照片编辑")
        group.setLayout(form)

        layout = QVBoxLayout()
        layout.addWidget(self._info_label)
        layout.addWidget(group)
        layout.addWidget(self._save_button)
        self.setLayout(layout)

        self._photo_id: str = ""
        self._save_button.clicked.connect(self._emit_save)

    def load_photo(self, photo: PhotoRecord) -> None:
        self._photo_id = photo.id
        self._info_label.setText(
            f"{photo.original_file_name}  |  "
            f"{photo.captured_at[:10]}  |  "
            f"{photo.width}×{photo.height}"
        )
        self._project_edit.setText(photo.project_name)
        self._area_edit.setText(photo.area)
        self._array_edit.setText(photo.array_name)
        self._process_edit.setText(photo.process)
        self._contractor_edit.setText(photo.contractor)
        self._description_edit.setPlainText(photo.description)
        self._notes_edit.setPlainText(photo.notes)
        self._save_button.setEnabled(True)

    def set_busy(self, busy: bool) -> None:
        if busy:
            self._save_button.setEnabled(False)
        else:
            self._save_button.setEnabled(bool(self._photo_id))

    def clear(self) -> None:
        self._photo_id = ""
        self._info_label.setText("未选择照片")
        self._project_edit.clear()
        self._area_edit.clear()
        self._array_edit.clear()
        self._process_edit.clear()
        self._contractor_edit.clear()
        self._description_edit.clear()
        self._notes_edit.clear()
        self._save_button.setEnabled(False)

    @property
    def photo_id(self) -> str:
        return self._photo_id

    def build_patch(self) -> PhotoPatch:
        return PhotoPatch(
            project_name=self._project_edit.text(),
            area=self._area_edit.text(),
            array_name=self._array_edit.text(),
            process=self._process_edit.text(),
            contractor=self._contractor_edit.text(),
            description=self._description_edit.toPlainText(),
            notes=self._notes_edit.toPlainText(),
        )

    def _emit_save(self) -> None:
        if self._photo_id:
            self.saved.emit(self._photo_id, self.build_patch())
