from collections.abc import Callable, Sequence
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFileDialog, QPushButton

from app.domain.models import ImportResult

_PHOTO_FILTER = "施工照片 (*.jpg *.jpeg *.png *.JPG *.JPEG *.PNG)"

# Type alias for the injectable import service
ImportServiceCallable = Callable[[Sequence[Path]], ImportResult]


class ImportButton(QPushButton):
    """Button that opens a file dialog and delegates to an import service.

    The import_service callable receives selected Path objects and
    returns an ImportResult.  The imported signal carries the
    result.imported tuple of PhotoRecord.
    """

    imported = Signal(tuple)

    def __init__(
        self,
        import_service: ImportServiceCallable | None = None,
        parent=None,
    ) -> None:
        super().__init__("导入照片", parent)
        self._import_service = import_service
        self.clicked.connect(self._on_clicked)

    def set_import_service(self, service: ImportServiceCallable) -> None:
        self._import_service = service

    def _on_clicked(self) -> None:
        if self._import_service is None:
            return

        file_names, _ = QFileDialog.getOpenFileNames(
            self,
            "选择施工照片",
            "",
            _PHOTO_FILTER,
        )
        if not file_names:
            return

        paths = tuple(Path(p) for p in file_names)
        result = self._import_service(paths)

        total = len(result.imported) + len(result.skipped) + len(result.failures)
        if total > 0:
            self.setText(
                f"成功 {len(result.imported)}  "
                f"跳过 {len(result.skipped)}  "
                f"失败 {len(result.failures)}"
            )

        if result.imported:
            self.imported.emit(result.imported)
