from pathlib import Path

from app.domain.models import (
    CapturedAtSource,
    PhotoRecord,
)
from app.ui.widgets.archive_dialog import ArchiveDialog


def _make_photo(id: str) -> PhotoRecord:
    return PhotoRecord(
        id=id, sequence=1,
        captured_at="2026-07-15T10:30:00",
        captured_at_source=CapturedAtSource.EXIF,
        project_name="测试项目", area="A区", array_name="1号方阵",
        process="基础施工", contractor="",
        description="", original_file_name=f"IMG_{id}.JPG",
        file_size=1000, width=800, height=600,
        source_path=Path(f"/photos/IMG_{id}.JPG"),
        thumbnail_cache_path=Path(f"/cache/{id}.jpg"),
    )


class TestArchiveDialog:
    def test_shows_count_and_warning(self, qtbot):
        photos = tuple(_make_photo(f"p{i}") for i in range(5))
        dlg = ArchiveDialog(photos)
        qtbot.addWidget(dlg)

        assert "5" in dlg._count_label.text()
        assert "不删除" in dlg._warning_label.text() or "复制" in dlg._warning_label.text()

    def test_shows_directory_example(self, qtbot):
        photos = (_make_photo("p1"),)
        dlg = ArchiveDialog(photos)
        qtbot.addWidget(dlg)
        assert dlg._example_label.text() != ""

    def test_ok_enabled_only_when_root_selected(self, qtbot, monkeypatch):
        photos = (_make_photo("p1"),)
        dlg = ArchiveDialog(photos)
        qtbot.addWidget(dlg)

        # Initially no root selected
        assert not dlg._ok_button.isEnabled()

        # Simulate selecting a directory
        monkeypatch.setattr(
            "app.ui.widgets.archive_dialog.QFileDialog.getExistingDirectory",
            lambda *a, **kw: "/fake/archive",
        )
        dlg._browse_button.click()
        assert dlg._root_label.text() == str(Path("/fake/archive"))
        assert dlg._ok_button.isEnabled()

    def test_returns_archive_root_on_accept(self, qtbot, monkeypatch):
        photos = (_make_photo("p1"),)
        dlg = ArchiveDialog(photos)
        qtbot.addWidget(dlg)

        monkeypatch.setattr(
            "app.ui.widgets.archive_dialog.QFileDialog.getExistingDirectory",
            lambda *a, **kw: "/archive/root",
        )
        dlg._browse_button.click()
        dlg._ok_button.click()

        assert dlg.archive_root() == Path("/archive/root")
