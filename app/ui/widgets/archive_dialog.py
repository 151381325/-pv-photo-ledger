from collections.abc import Sequence
from pathlib import Path

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from app.domain.models import PhotoRecord
from app.services.file_naming import build_relative_path


class ArchiveDialog(QDialog):
    def __init__(
        self, photos: Sequence[PhotoRecord], parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("归档照片")
        self.resize(500, 300)
        self._archive_root: Path | None = None

        count = len(photos)
        self._count_label = QLabel(f"将归档 {count} 张照片")
        self._warning_label = QLabel("归档只复制照片，不会删除或修改原始照片。")
        self._root_label = QLabel("未选择归档目录")
        self._example_label = QLabel("")

        if photos:
            example_rel = build_relative_path(photos[0])
            self._example_label.setText(
                f"目录示例: {example_rel.parent}\n文件示例: {example_rel.name}"
            )

        self._browse_button = QPushButton("选择归档目录…")
        self._browse_button.clicked.connect(self._browse)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self._ok_button = buttons.button(QDialogButtonBox.Ok)
        if self._ok_button:
            self._ok_button.setEnabled(False)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout()
        layout.addWidget(self._count_label)
        layout.addWidget(self._warning_label)
        layout.addWidget(self._root_label)
        layout.addWidget(self._browse_button)
        layout.addWidget(self._example_label)
        layout.addWidget(buttons)
        self.setLayout(layout)

    def _browse(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "选择归档根目录")
        if path:
            self._archive_root = Path(path)
            self._root_label.setText(str(self._archive_root))
            if self._ok_button:
                self._ok_button.setEnabled(True)

    def archive_root(self) -> Path | None:
        return self._archive_root
