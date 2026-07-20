from datetime import date
from pathlib import Path

from app.domain.models import (
    CapturedAtSource,
    PhotoRecord,
)
from app.ui.widgets.export_button import ExportButton


def _make_photo(id: str) -> PhotoRecord:
    return PhotoRecord(
        id=id, sequence=1, captured_at="2026-07-15T10:30:00",
        captured_at_source=CapturedAtSource.EXIF,
        project_name="", area="", array_name="", process="", contractor="",
        description="", original_file_name=f"IMG_{id}.JPG",
        file_size=1000, width=800, height=600,
        source_path=Path(f"/photos/IMG_{id}.JPG"),
        thumbnail_cache_path=Path(f"/cache/{id}.jpg"),
    )


class TestExportButtonUi:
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

    def test_default_filename(self):
        expected = f"施工照片台账_{date.today().isoformat()}.xlsx"
        assert ExportButton()._default_filename() == expected

    def test_cancel_does_not_emit(self, qtbot, monkeypatch):
        btn = ExportButton()
        qtbot.addWidget(btn)
        btn.set_record_count(1)
        called: list[bool] = []
        btn.export_requested.connect(lambda p: called.append(True))
        monkeypatch.setattr(
            "PySide6.QtWidgets.QFileDialog.getSaveFileName",
            lambda *a, **kw: ("", ""),
        )
        btn.click()
        assert called == []

    def test_confirm_emits_path(self, qtbot, monkeypatch):
        btn = ExportButton()
        qtbot.addWidget(btn)
        btn.set_record_count(1)
        paths: list[Path] = []
        btn.export_requested.connect(lambda p: paths.append(p))
        monkeypatch.setattr(
            "PySide6.QtWidgets.QFileDialog.getSaveFileName",
            lambda *a, **kw: ("/out/file.xlsx", ""),
        )
        btn.click()
        assert paths == [Path("/out/file.xlsx")]


class TestExportButtonBusyRecovery:
    def test_busy_false_no_records_stays_disabled(self, tmp_path, qtbot):
        from app.db.database import Database
        from app.services.thumbnail_cache import ThumbnailCache
        from app.ui.main_window import MainWindow

        db_path = tmp_path / "ledger.db"
        Database.open(db_path).close()
        window = MainWindow(
            connection_factory=lambda: Database.open(db_path),
            thumbnail_cache=ThumbnailCache(tmp_path / "th"),
        )
        qtbot.addWidget(window)
        window._set_busy(True)
        window._set_busy(False)
        assert not window._export_btn.isEnabled()

    def test_busy_false_with_results_enabled(self, tmp_path, qtbot):
        from PIL import Image as PILImg

        from app.db.database import Database
        from app.services.thumbnail_cache import ThumbnailCache
        from app.ui.main_window import MainWindow

        db_path = tmp_path / "ledger.db"
        db = Database.open(db_path)
        cache = ThumbnailCache(tmp_path / "thumbs")
        src = tmp_path / "p.jpg"
        PILImg.new("RGB", (10, 10)).save(src)
        t = cache.create("p0", src)
        db.insert_photo(PhotoRecord(
            id="p0", sequence=1, captured_at="2026-07-15T10:30:00",
            captured_at_source=CapturedAtSource.EXIF,
            project_name="T", area="A", array_name="B", process="C",
            contractor="", description="", original_file_name="p.jpg",
            file_size=100, width=10, height=10,
            source_path=src, thumbnail_cache_path=t,
        ))
        db.close()

        window = MainWindow(
            connection_factory=lambda: Database.open(db_path),
            thumbnail_cache=cache,
        )
        qtbot.addWidget(window)
        window._refresh()
        assert window._export_btn.isEnabled()
        window._set_busy(True)
        window._set_busy(False)
        assert window._export_btn.isEnabled()


class TestExportMainWindowIntegration:
    def test_filtered_export_uses_only_visible_photos(self, tmp_path, qtbot, monkeypatch):
        from PIL import Image as PILImg

        from app.db.database import Database
        from app.services.thumbnail_cache import ThumbnailCache
        from app.ui.main_window import MainWindow

        db_path = tmp_path / "ledger.db"
        db = Database.open(db_path)
        cache = ThumbnailCache(tmp_path / "thumbs")
        for i, proj in enumerate(["项目A", "项目B"]):
            src = tmp_path / f"p{i}.jpg"
            PILImg.new("RGB", (10, 10)).save(src)
            t = cache.create(f"p{i}", src)
            db.insert_photo(PhotoRecord(
                id=f"p{i}", sequence=i + 1, captured_at="2026-07-15T10:30:00",
                captured_at_source=CapturedAtSource.EXIF,
                project_name=proj, area="A", array_name="B", process="C",
                contractor="", description="", original_file_name=f"p{i}.jpg",
                file_size=100, width=10, height=10,
                source_path=src, thumbnail_cache_path=t,
            ))
        db.close()

        window = MainWindow(
            connection_factory=lambda: Database.open(db_path),
            thumbnail_cache=cache,
        )
        qtbot.addWidget(window)
        window._refresh()

        from app.ui.ledger_filters import LedgerFilters
        exported_photos: list = []

        def fake_export(photos):
            exported_photos.extend(photos)

        monkeypatch.setattr(
            "app.ui.main_window.build_workbook",
            lambda photos: fake_export(photos) or __import__("openpyxl").Workbook(),
        )
        monkeypatch.setattr("app.ui.main_window.save_workbook_exclusive", lambda wb, p: None)
        monkeypatch.setattr("app.ui.main_window.QMessageBox.information", lambda *a: None)
        monkeypatch.setattr(
            "PySide6.QtWidgets.QFileDialog.getSaveFileName",
            lambda *a, **kw: (str(tmp_path / "out.xlsx"), ""),
        )

        window._filters = LedgerFilters(project_name="项目A")
        window._apply_filters()
        window._export_btn.click()

        qtbot.waitUntil(lambda: len(exported_photos) > 0, timeout=3000)
        qtbot.waitUntil(lambda: window._runner.active_task_count == 0, timeout=3000)
        assert len(exported_photos) == 1
        assert exported_photos[0].project_name == "项目A"

    def test_export_success_shows_resolved_path(self, tmp_path, qtbot, monkeypatch):
        from PIL import Image as PILImg

        from app.db.database import Database
        from app.services.thumbnail_cache import ThumbnailCache
        from app.ui.main_window import MainWindow

        db_path = tmp_path / "ledger.db"
        db = Database.open(db_path)
        cache = ThumbnailCache(tmp_path / "thumbs")
        src = tmp_path / "p.jpg"
        PILImg.new("RGB", (10, 10)).save(src)
        t = cache.create("p0", src)
        db.insert_photo(PhotoRecord(
            id="p0", sequence=1, captured_at="2026-07-15T10:30:00",
            captured_at_source=CapturedAtSource.EXIF,
            project_name="T", area="A", array_name="B", process="C",
            contractor="", description="", original_file_name="p.jpg",
            file_size=100, width=10, height=10,
            source_path=src, thumbnail_cache_path=t,
        ))
        db.close()

        window = MainWindow(
            connection_factory=lambda: Database.open(db_path),
            thumbnail_cache=cache,
        )
        qtbot.addWidget(window)
        window._refresh()
        dest = tmp_path / "sub" / "out.xlsx"
        dest.parent.mkdir()

        monkeypatch.setattr("app.ui.main_window.save_workbook_exclusive", lambda wb, p: None)
        info_msgs: list[str] = []
        monkeypatch.setattr(
            "app.ui.main_window.QMessageBox.information",
            lambda *a: info_msgs.extend(a),
        )
        monkeypatch.setattr(
            "PySide6.QtWidgets.QFileDialog.getSaveFileName",
            lambda *a, **kw: (str(dest), ""),
        )

        window._export_btn.click()
        qtbot.waitUntil(lambda: len(info_msgs) > 0, timeout=3000)
        qtbot.waitUntil(lambda: window._runner.active_task_count == 0, timeout=3000)
        msg_text = str(info_msgs)
        assert "导出完成" in msg_text
        # The resolved path appears escaped in the message; verify the dir name is present
        assert dest.name in msg_text
        assert window._status_label.text() == ""

    def test_export_failure_shows_chinese_error(self, tmp_path, qtbot, monkeypatch):
        from PIL import Image as PILImg

        from app.db.database import Database
        from app.services.thumbnail_cache import ThumbnailCache
        from app.ui.main_window import MainWindow

        db_path = tmp_path / "ledger.db"
        db = Database.open(db_path)
        cache = ThumbnailCache(tmp_path / "thumbs")
        src = tmp_path / "p.jpg"
        PILImg.new("RGB", (10, 10)).save(src)
        t = cache.create("p0", src)
        db.insert_photo(PhotoRecord(
            id="p0", sequence=1, captured_at="2026-07-15T10:30:00",
            captured_at_source=CapturedAtSource.EXIF,
            project_name="T", area="A", array_name="B", process="C",
            contractor="", description="", original_file_name="p.jpg",
            file_size=100, width=10, height=10,
            source_path=src, thumbnail_cache_path=t,
        ))
        db.close()

        window = MainWindow(
            connection_factory=lambda: Database.open(db_path),
            thumbnail_cache=cache,
        )
        qtbot.addWidget(window)
        window._refresh()

        monkeypatch.setattr(
            "app.ui.main_window.save_workbook_exclusive",
            lambda wb, p: (_ for _ in ()).throw(FileExistsError("目标已存在")),
        )
        monkeypatch.setattr(
            "PySide6.QtWidgets.QFileDialog.getSaveFileName",
            lambda *a, **kw: (str(tmp_path / "out.xlsx"), ""),
        )
        warnings: list[tuple] = []
        monkeypatch.setattr(
            "app.ui.main_window.QMessageBox.warning",
            lambda *a: warnings.append(a),
        )

        window._export_btn.click()
        qtbot.waitUntil(lambda: len(warnings) > 0, timeout=3000)
        qtbot.waitUntil(lambda: window._runner.active_task_count == 0, timeout=3000)
        assert "导出失败" in str(warnings[0])
        assert "Traceback" not in str(warnings[0])
        assert window._status_label.text() == ""
        assert window._export_btn.isEnabled()
