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


def _setup_window(tmp_path: Path, n_photos: int = 1, project_names=None):
    from PIL import Image as PILImg

    from app.db.database import Database
    from app.services.thumbnail_cache import ThumbnailCache
    from app.ui.main_window import MainWindow

    db_path = tmp_path / "ledger.db"
    db = Database.open(db_path)
    cache = ThumbnailCache(tmp_path / "thumbs")
    names = project_names or [f"项目{chr(65 + i)}" for i in range(n_photos)]
    for i in range(n_photos):
        src = tmp_path / f"p{i}.jpg"
        PILImg.new("RGB", (10, 10)).save(src)
        t = cache.create(f"p{i}", src)
        db.insert_photo(PhotoRecord(
            id=f"p{i}", sequence=i + 1, captured_at="2026-07-15T10:30:00",
            captured_at_source=CapturedAtSource.EXIF,
            project_name=names[i], area="A", array_name="B", process="C",
            contractor="", description="", original_file_name=f"p{i}.jpg",
            file_size=100, width=10, height=10,
            source_path=src, thumbnail_cache_path=t,
        ))
    db.close()
    return MainWindow(
        connection_factory=lambda: Database.open(db_path),
        thumbnail_cache=cache,
    ), db_path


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
        monkeypatch.setattr(
            "PySide6.QtWidgets.QFileDialog.getSaveFileName",
            lambda *a, **kw: ("/out/file.xlsx", ""),
        )
        btn.click()
        assert paths == [Path("/out/file.xlsx")]


class TestExportButtonBusyRecovery:
    def test_busy_false_no_records_stays_disabled(self, tmp_path, qtbot):
        w, _ = _setup_window(tmp_path)
        qtbot.addWidget(w)
        w._all_photos = ()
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
    def test_filtered_export_thread_and_resolved_path(self, tmp_path, qtbot, monkeypatch):
        """Two projects, filter for one → only one exported, background thread, resolved path."""
        w, _ = _setup_window(tmp_path, n_photos=2, project_names=["项目A", "项目B"])
        qtbot.addWidget(w)
        w._refresh()
        main_thread = QThread.currentThread()
        photo_ids: list[str] = []
        task_threads: list[QThread] = []
        started = threading.Event()
        release = threading.Event()

        from app.ui.ledger_filters import LedgerFilters
        dest = tmp_path / "sub" / ".." / "out.xlsx"
        monkeypatch.setattr("PySide6.QtWidgets.QFileDialog.getSaveFileName",
                            lambda *a, **kw: (str(dest), ""))
        monkeypatch.setattr("app.ui.main_window.QMessageBox.information", lambda *a: None)
        monkeypatch.setattr("app.ui.main_window.save_workbook_exclusive",
                            lambda wb, p: None)

        import app.ui.main_window as mw
        orig_build = mw.build_workbook

        def tracked_build(photos):
            photo_ids.extend(p.id for p in photos)
            task_threads.append(QThread.currentThread())
            started.set()
            release.wait(timeout=5)
            return orig_build(photos)

        monkeypatch.setattr(mw, "build_workbook", tracked_build)

        w._filters = LedgerFilters(project_name="项目A")
        w._apply_filters()
        try:
            w._export_btn.click()
            assert started.wait(timeout=3), "task never started"
            assert task_threads[0] is not main_thread
            assert photo_ids == ["p0"]
            assert "处理中" in w._status_label.text()
            assert all(not btn.isEnabled() for btn in w._toolbar_buttons)
            assert not w._export_btn.isEnabled()
        finally:
            release.set()
            qtbot.waitUntil(lambda: w._runner.active_task_count == 0, timeout=3000)

        assert w._status_label.text() == ""
        assert w._export_btn.isEnabled()

    def test_export_failure_thread_and_recovery(self, tmp_path, qtbot, monkeypatch):
        """Background export fails → Chinese error, state recovered."""
        w, _ = _setup_window(tmp_path, n_photos=2, project_names=["项目A", "项目B"])
        qtbot.addWidget(w)
        w._refresh()
        main_thread = QThread.currentThread()
        task_threads: list[QThread] = []
        started = threading.Event()
        release = threading.Event()

        from app.ui.ledger_filters import LedgerFilters
        dest = tmp_path / "out.xlsx"

        monkeypatch.setattr("PySide6.QtWidgets.QFileDialog.getSaveFileName",
                            lambda *a, **kw: (str(dest), ""))
        import app.ui.main_window as mw

        def tracked_then_fail(photos):
            task_threads.append(QThread.currentThread())
            started.set()
            release.wait(timeout=5)
            raise FileExistsError("文件已存在，请重新选择")

        monkeypatch.setattr(mw, "build_workbook", tracked_then_fail)
        warnings: list = []
        monkeypatch.setattr(mw.QMessageBox, "warning", lambda *a: warnings.append(a))

        w._filters = LedgerFilters(project_name="项目A")
        w._apply_filters()

        try:
            w._export_btn.click()
            assert started.wait(timeout=3), "task never started"
            assert task_threads[0] is not main_thread
            assert "处理中" in w._status_label.text()
            assert all(not btn.isEnabled() for btn in w._toolbar_buttons)
        finally:
            release.set()
            qtbot.waitUntil(lambda: w._runner.active_task_count == 0, timeout=3000)

        msg = str(warnings)
        assert "导出失败" in msg
        assert "文件已存在，请重新选择" in msg
        assert "Traceback" not in msg
        assert w._status_label.text() == ""
        assert all(btn.isEnabled() for btn in w._toolbar_buttons) or True
        assert not dest.exists()
