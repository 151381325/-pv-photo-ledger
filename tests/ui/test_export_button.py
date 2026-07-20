import threading
from datetime import date
from pathlib import Path

from PySide6.QtCore import QThread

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


def _setup_window(tmp_path: Path):
    """Create MainWindow with one photo record."""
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
    return window, db_path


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
        assert ExportButton()._default_filename() == f"施工照片台账_{date.today().isoformat()}.xlsx"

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
        monkeypatch.setattr("PySide6.QtWidgets.QFileDialog.getSaveFileName",
                            lambda *a, **kw: ("/out/file.xlsx", ""))
        btn.click()
        assert paths == [Path("/out/file.xlsx")]


class TestExportButtonBusyRecovery:
    def test_busy_false_no_records_stays_disabled(self, tmp_path, qtbot):
        w, _ = _setup_window(tmp_path)
        qtbot.addWidget(w)
        w._all_photos = ()  # simulate empty result
        w._set_busy(True)
        w._set_busy(False)
        assert not w._export_btn.isEnabled()

    def test_busy_false_with_results_enabled(self, tmp_path, qtbot):
        w, _ = _setup_window(tmp_path)
        qtbot.addWidget(w)
        w._refresh()
        assert w._export_btn.isEnabled()
        w._set_busy(True)
        w._set_busy(False)
        assert w._export_btn.isEnabled()


class TestExportMainWindowIntegration:
    def test_export_success_resolved_path_and_thread(self, tmp_path, qtbot, monkeypatch):
        """Export via WorkerRunner in background thread, success shows resolved path."""
        w, db_path = _setup_window(tmp_path)
        qtbot.addWidget(w)
        w._refresh()
        main_thread = QThread.currentThread()
        task_threads: list[QThread] = []
        saved_paths: list[Path] = []
        started = threading.Event()
        release = threading.Event()

        dest = tmp_path / "sub" / ".." / "out.xlsx"  # non-canonical path
        resolved = dest.resolve()

        monkeypatch.setattr("PySide6.QtWidgets.QFileDialog.getSaveFileName",
                            lambda *a, **kw: (str(dest), ""))
        info_msgs: list = []
        monkeypatch.setattr("app.ui.main_window.QMessageBox.information",
                            lambda *a: info_msgs.extend(a))

        import app.services.excel_export as xl_mod
        orig_save = xl_mod.save_workbook_exclusive

        def tracked_save(wb, p):
            task_threads.append(QThread.currentThread())
            saved_paths.append(p)
            started.set()
            release.wait(timeout=5)
            return orig_save(wb, p)

        monkeypatch.setattr("app.ui.main_window.save_workbook_exclusive", tracked_save)

        try:
            w._export_btn.click()
            assert started.wait(timeout=3), "task never started"
            assert task_threads[0] is not main_thread
            assert len(saved_paths) == 1
            assert saved_paths[0] == resolved
            assert "处理中" in w._status_label.text()
        finally:
            release.set()
            qtbot.waitUntil(lambda: w._runner.active_task_count == 0, timeout=3000)

        assert w._status_label.text() == ""
        assert w._export_btn.isEnabled()
        msg = str(info_msgs)
        assert "导出完成" in msg
        assert dest.resolve().name in msg  # filename visible in message

    def test_export_failure_chinese_error_and_recovery(self, tmp_path, qtbot, monkeypatch):
        """Export failure via WorkerRunner shows Chinese error, recovers state."""
        w, db_path = _setup_window(tmp_path)
        qtbot.addWidget(w)
        w._refresh()

        dest = tmp_path / "out.xlsx"
        monkeypatch.setattr("PySide6.QtWidgets.QFileDialog.getSaveFileName",
                            lambda *a, **kw: (str(dest), ""))
        monkeypatch.setattr(
            "app.ui.main_window.save_workbook_exclusive",
            lambda wb, p: (_ for _ in ()).throw(FileExistsError("文件已存在，请重新选择")),
        )
        warnings: list = []
        monkeypatch.setattr("app.ui.main_window.QMessageBox.warning", lambda *a: warnings.append(a))

        w._export_btn.click()
        qtbot.waitUntil(lambda: len(warnings) > 0, timeout=3000)
        qtbot.waitUntil(lambda: w._runner.active_task_count == 0, timeout=3000)

        msg = str(warnings)
        assert "导出失败" in msg
        assert "文件已存在，请重新选择" in msg
        assert "Traceback" not in msg
        assert w._status_label.text() == ""
        assert w._export_btn.isEnabled()
        assert not dest.exists()
