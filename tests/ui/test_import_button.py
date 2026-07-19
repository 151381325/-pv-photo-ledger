from pathlib import Path

from PySide6.QtCore import Signal

from app.domain.models import (
    CapturedAtSource,
    PhotoRecord,
)
from app.ui.widgets.import_button import ImportButton


def _make_fake_record(id: str) -> PhotoRecord:
    return PhotoRecord(
        id=id,
        sequence=1,
        captured_at="2026-07-15T10:30:00",
        captured_at_source=CapturedAtSource.EXIF,
        project_name="",
        area="",
        array_name="",
        process="",
        contractor="",
        description="",
        original_file_name=f"IMG_{id}.JPG",
        file_size=1000,
        width=800,
        height=600,
        source_path=Path(f"/photos/IMG_{id}.JPG"),
        thumbnail_cache_path=Path(f"/cache/{id}.jpg"),
    )


class TestImportButtonUi:
    def test_button_has_correct_text(self, qtbot):
        button = ImportButton()
        qtbot.addWidget(button)
        assert button.text() == "导入照片"

    def test_has_imported_signal(self, qtbot):
        button = ImportButton()
        qtbot.addWidget(button)
        assert isinstance(button.imported, Signal)
        # Signal signature: tuple[PhotoRecord, ...]
