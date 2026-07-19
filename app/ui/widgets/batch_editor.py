from collections.abc import Sequence

from PySide6.QtWidgets import (
    QCheckBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.domain.models import PhotoPatch, PhotoRecord


class BatchEditor(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)

        self.project_check = QCheckBox("项目名称")
        self.project_edit = QLineEdit()
        self.area_check = QCheckBox("施工区域")
        self.area_edit = QLineEdit()
        self.array_check = QCheckBox("方阵")
        self.array_edit = QLineEdit()
        self.process_check = QCheckBox("施工工序")
        self.process_edit = QLineEdit()
        self.contractor_check = QCheckBox("施工单位")
        self.contractor_edit = QLineEdit()

        form = QFormLayout()
        form.addRow(self.project_check, self.project_edit)
        form.addRow(self.area_check, self.area_edit)
        form.addRow(self.array_check, self.array_edit)
        form.addRow(self.process_check, self.process_edit)
        form.addRow(self.contractor_check, self.contractor_edit)

        group = QGroupBox("批量编辑")
        group.setLayout(form)

        self.count_label = QLabel("将修改 0 张照片")
        self.confirm_button = QPushButton("应用批量修改")
        self.confirm_button.setEnabled(False)

        layout = QVBoxLayout()
        layout.addWidget(group)
        layout.addWidget(self.count_label)
        layout.addWidget(self.confirm_button)
        self.setLayout(layout)

        self._photo_ids: tuple[str, ...] = ()

    def set_photos(self, photos: Sequence[PhotoRecord]) -> None:
        self._photo_ids = tuple(p.id for p in photos)
        n = len(self._photo_ids)
        self.count_label.setText(f"将修改 {n} 张照片")
        self.confirm_button.setEnabled(n > 0)

    @property
    def photo_ids(self) -> tuple[str, ...]:
        return self._photo_ids

    def build_patch(self) -> PhotoPatch:
        return PhotoPatch(
            project_name=self.project_edit.text() if self.project_check.isChecked() else None,
            area=self.area_edit.text() if self.area_check.isChecked() else None,
            array_name=self.array_edit.text() if self.array_check.isChecked() else None,
            process=self.process_edit.text() if self.process_check.isChecked() else None,
            contractor=(
                self.contractor_edit.text() if self.contractor_check.isChecked() else None
            ),
        )
