from pathlib import Path

from app.domain.models import (
    CapturedAtSource,
    PhotoRecord,
)
from app.ui.widgets.export_button import ExportButton


def _make_photo(id: str) -> PhotoRecord:
    return PhotoRecord(
        id=id, sequence=1,
        captured_at="2026-07-15T10:30:00",
        captured_at_source=CapturedAtSource.EXIF,
        project_name="", area="", array_name="", process="", contractor="",
        description="", original_file_name=f"IMG_{id}.JPG",
        file_size=1000, width=800, height=600,
        source_path=Path(f"/photos/IMG_{id}.JPG"),
        thumbnail_cache_path=Path(f"/cache/{id}.jpg"),
    )


class TestExportButtonUi:
    def test_button_text(self, qtbot):
        btn = ExportButton()
        qtbot.addWidget(btn)
        assert btn.text() == "导出 Excel"

    def test_disabled_when_no_records(self, qtbot):
        btn = ExportButton()
        qtbot.addWidget(btn)
        btn.set_record_count(0)
        assert not btn.isEnabled()

    def test_enabled_when_records_exist(self, qtbot):
        btn = ExportButton()
        qtbot.addWidget(btn)
        btn.set_record_count(5)
        assert btn.isEnabled()

    def test_default_filename_contains_date(self):
        btn = ExportButton()
        name = btn._default_filename()
        assert "施工照片台账" in name
        assert ".xlsx" in name


class TestExportButtonDialog:
    def test_cancel_does_not_call_service(self, qtbot, monkeypatch):
        btn = ExportButton()
        qtbot.addWidget(btn)
        btn.set_record_count(1)
        called: list[bool] = []

        btn.export_requested.connect(lambda path: called.append(True))

        monkeypatch.setattr(
            "PySide6.QtWidgets.QFileDialog.getSaveFileName",
            lambda *a, **kw: ("", ""),
        )
        btn.click()
        assert called == []

    def test_confirm_calls_service_with_path(self, qtbot, monkeypatch):
        btn = ExportButton()
        qtbot.addWidget(btn)
        btn.set_record_count(1)
        paths: list[Path] = []

        btn.export_requested.connect(lambda p: paths.append(p))

        monkeypatch.setattr(
            "PySide6.QtWidgets.QFileDialog.getSaveFileName",
            lambda *a, **kw: ("/out/台账.xlsx", ""),
        )
        btn.click()
        assert len(paths) == 1
        assert paths[0] == Path("/out/台账.xlsx")
