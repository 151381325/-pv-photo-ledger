from pathlib import Path

from PySide6.QtCore import QThread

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


class TestArchiveDialogUi:
    def test_shows_count_and_copy_only_warning(self, qtbot):
        photos = tuple(_make_photo(f"p{i}") for i in range(5))
        dlg = ArchiveDialog(photos)
        qtbot.addWidget(dlg)
        assert "5" in dlg._count_label.text()
        assert "不删除" in dlg._warning_label.text()

    def test_shows_directory_example(self, qtbot):
        photos = (_make_photo("p1"),)
        dlg = ArchiveDialog(photos)
        qtbot.addWidget(dlg)
        assert dlg._example_label.text() != ""

    def test_ok_disabled_until_root_selected(self, qtbot, monkeypatch):
        photos = (_make_photo("p1"),)
        dlg = ArchiveDialog(photos)
        qtbot.addWidget(dlg)
        assert not dlg._ok_button.isEnabled()

        monkeypatch.setattr(
            "PySide6.QtWidgets.QFileDialog.getExistingDirectory",
            lambda *a, **kw: "/fake/archive",
        )
        dlg._browse_button.click()
        assert dlg._ok_button.isEnabled()

    def test_returns_archive_root_on_accept(self, qtbot, monkeypatch):
        photos = (_make_photo("p1"),)
        dlg = ArchiveDialog(photos)
        qtbot.addWidget(dlg)

        monkeypatch.setattr(
            "PySide6.QtWidgets.QFileDialog.getExistingDirectory",
            lambda *a, **kw: "/archive/root",
        )
        dlg._browse_button.click()
        dlg._ok_button.click()
        assert dlg.archive_root() == Path("/archive/root")


# ---------------------------------------------------------------------------
# MainWindow integration
# ---------------------------------------------------------------------------


class TestArchiveMainWindowIntegration:
    def test_no_selection_does_not_open_dialog(self, tmp_path, qtbot, monkeypatch):
        from app.db.database import Database
        from app.services.thumbnail_cache import ThumbnailCache
        from app.ui.main_window import MainWindow

        db_path = tmp_path / "ledger.db"
        Database.open(db_path).close()
        cache = ThumbnailCache(tmp_path / "thumbs")

        def factory():
            return Database.open(db_path)

        window = MainWindow(connection_factory=factory, thumbnail_cache=cache)
        qtbot.addWidget(window)

        dialog_opened: list[bool] = []

        # No selection → archive button click should not open dialog
        window._selected_ids = set()
        monkeypatch.setattr(
            "app.ui.main_window.ArchiveDialog.exec",
            lambda self: dialog_opened.append(True) or 0,
        )
        window._archive_btn.click()
        assert dialog_opened == []

    def test_archive_runs_in_background_thread(self, tmp_path, qtbot, monkeypatch):
        from PIL import Image as PILImage

        from app.db.database import Database
        from app.services.thumbnail_cache import ThumbnailCache
        from app.ui.main_window import MainWindow

        db_path = tmp_path / "ledger.db"
        db = Database.open(db_path)
        cache = ThumbnailCache(tmp_path / "thumbs")
        src = tmp_path / "p.jpg"
        img = PILImage.new("RGB", (10, 10))
        img.save(src)
        thumb = cache.create("x1", src)
        record = PhotoRecord(
            id="x1", sequence=1,
            captured_at="2026-07-15T10:30:00",
            captured_at_source=CapturedAtSource.EXIF,
            project_name="T", area="A", array_name="B", process="C",
            contractor="", description="", original_file_name="p.jpg",
            file_size=src.stat().st_size, width=10, height=10,
            source_path=src, thumbnail_cache_path=thumb,
        )
        db.insert_photo(record)
        db.close()

        def factory():
            return Database.open(db_path)

        window = MainWindow(connection_factory=factory, thumbnail_cache=cache)
        qtbot.addWidget(window)
        window._refresh()

        archive_root = tmp_path / "archive"
        archive_root.mkdir()

        main_thread = QThread.currentThread()
        task_threads: list[QThread] = []

        # Fake dialog that returns archive_root
        class FakeDialog:
            def exec(self):
                return 1

            def archive_root(self):
                return archive_root

        import app.services.archive_service as svc_mod

        def tracking_archive(self, photos, root):
            task_threads.append(QThread.currentThread())
            return svc_mod.ArchiveService._orig_archive(self, photos, root)

        svc_mod.ArchiveService._orig_archive = svc_mod.ArchiveService.archive
        svc_mod.ArchiveService.archive = tracking_archive
        try:
            window._selected_ids = {"x1"}
            monkeypatch.setattr(
                "app.ui.main_window.ArchiveDialog",
                lambda *a, **kw: FakeDialog(),
            )
            window._archive_btn.click()
            qtbot.waitUntil(lambda: len(task_threads) > 0, timeout=3000)
            assert task_threads[0] is not main_thread
            qtbot.waitUntil(lambda: window._runner.active_task_count == 0, timeout=3000)
            assert window.import_button.isEnabled()
        finally:
            svc_mod.ArchiveService.archive = svc_mod.ArchiveService._orig_archive

    def test_archive_failure_shows_warning(self, tmp_path, qtbot, monkeypatch):
        from PIL import Image as PILImage

        from app.db.database import Database
        from app.services.thumbnail_cache import ThumbnailCache
        from app.ui.main_window import MainWindow

        db_path = tmp_path / "ledger.db"
        db = Database.open(db_path)
        cache = ThumbnailCache(tmp_path / "thumbs")
        src = tmp_path / "p.jpg"
        img = PILImage.new("RGB", (10, 10))
        img.save(src)
        thumb = cache.create("x1", src)
        record = PhotoRecord(
            id="x1", sequence=1,
            captured_at="2026-07-15T10:30:00",
            captured_at_source=CapturedAtSource.EXIF,
            project_name="T", area="A", array_name="B", process="C",
            contractor="", description="", original_file_name="p.jpg",
            file_size=src.stat().st_size, width=10, height=10,
            source_path=src, thumbnail_cache_path=thumb,
        )
        db.insert_photo(record)
        db.close()

        def factory():
            return Database.open(db_path)

        window = MainWindow(connection_factory=factory, thumbnail_cache=cache)
        qtbot.addWidget(window)
        window._refresh()

        # Use a non-existent archive root to trigger failure
        bad_root = tmp_path / "no-such-root"

        class FakeDialog:
            def exec(self):
                return 1

            def archive_root(self):
                return bad_root

        msgs: list[str] = []
        monkeypatch.setattr(
            "app.ui.main_window.QMessageBox.information",
            lambda *a: msgs.append("shown"),
        )
        monkeypatch.setattr(
            "app.ui.main_window.ArchiveDialog",
            lambda *a, **kw: FakeDialog(),
        )
        window._selected_ids = {"x1"}
        window._archive_btn.click()
        qtbot.waitUntil(lambda: len(msgs) > 0, timeout=3000)
        qtbot.waitUntil(lambda: window._runner.active_task_count == 0, timeout=3000)
        assert window.import_button.isEnabled()
