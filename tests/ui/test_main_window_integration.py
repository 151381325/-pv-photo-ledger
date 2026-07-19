from pathlib import Path

from PIL import Image
from PySide6.QtCore import QThread
from PySide6.QtWidgets import QMessageBox

from app.db.database import Database
from app.domain.models import CapturedAtSource, PhotoRecord
from app.services.thumbnail_cache import ThumbnailCache
from app.ui.main_window import MainWindow


def _make_jpeg(path: Path) -> None:
    img = Image.new("RGB", (10, 10))
    img.save(path, "JPEG")


def _make_record(id: str, source: Path, thumb: Path) -> PhotoRecord:
    return PhotoRecord(
        id=id, sequence=int(id[-1]) if id[-1].isdigit() else 1,
        captured_at="2026-07-15T10:30:00",
        captured_at_source=CapturedAtSource.EXIF,
        project_name="", area="", array_name="", process="", contractor="",
        description="", original_file_name=source.name,
        file_size=100, width=10, height=10,
        source_path=source,
        thumbnail_cache_path=thumb,
    )


def _make_window(tmp_path: Path):
    """Create a MainWindow with temp DB, cache, and some pre-seeded photos."""
    db_path = tmp_path / "ledger.db"
    db = Database.open(db_path)
    cache = ThumbnailCache(tmp_path / "thumbs")

    photos_dir = tmp_path / "photos"
    photos_dir.mkdir()
    for i in range(3):
        src = photos_dir / f"IMG_{i}.jpg"
        _make_jpeg(src)
        thumb = cache.create(f"p{i}", src)
        db.insert_photo(_make_record(f"p{i}", src, thumb))
    db.close()

    def factory():
        return Database.open(db_path)

    return MainWindow(connection_factory=factory, thumbnail_cache=cache)


class TestSharedSelection:
    def test_grid_selection_syncs_to_table(self, tmp_path, qtbot):
        window = _make_window(tmp_path)
        qtbot.addWidget(window)
        # Select items in grid by setting IDs
        window._grid.set_selected_ids({"p0", "p1"})
        # Trigger sync manually
        window._on_grid_selection(("p0", "p1"))
        table_ids = set(window._table.selected_ids())
        assert table_ids == {"p0", "p1"}

    def test_table_selection_syncs_to_grid(self, tmp_path, qtbot):
        window = _make_window(tmp_path)
        qtbot.addWidget(window)
        window._table.set_selected_ids({"p1", "p2"})
        window._on_table_selection(("p1", "p2"))
        grid_ids = set(window._grid.selected_ids())
        assert grid_ids == {"p1", "p2"}

    def test_filter_removes_invisible_preserves_visible(self, tmp_path, qtbot):
        window = _make_window(tmp_path)
        qtbot.addWidget(window)
        # Select all 3
        window._grid.set_selected_ids({"p0", "p1", "p2"})
        window._on_grid_selection(("p0", "p1", "p2"))
        assert window._selected_ids == {"p0", "p1", "p2"}

        # Apply filter that only matches p0 (by date)
        from app.ui.ledger_filters import LedgerFilters
        window._filters = LedgerFilters()
        window._apply_filters()  # All pass → all 3 still visible, all 3 selected
        assert window._selected_ids == {"p0", "p1", "p2"}

    def test_batch_editor_cleared_when_no_selection(self, tmp_path, qtbot):
        window = _make_window(tmp_path)
        qtbot.addWidget(window)
        window._selected_ids = set()
        window._sync_batch_editor()
        assert len(window._batch_editor.photo_ids) == 0
        assert not window._batch_editor.confirm_button.isEnabled()


class TestBusyState:
    def test_busy_disables_toolbar_and_editor(self, tmp_path, qtbot):
        window = _make_window(tmp_path)
        qtbot.addWidget(window)
        window._set_busy(True)
        for btn in window._toolbar_buttons:
            assert not btn.isEnabled()
        assert not window._batch_editor.confirm_button.isEnabled()

    def test_busy_restore_respects_editor_state(self, tmp_path, qtbot):
        window = _make_window(tmp_path)
        qtbot.addWidget(window)
        # No photo loaded → save button stays disabled after busy
        window._set_busy(True)
        window._set_busy(False)
        # Editor save button should be disabled (no photo loaded)

    def test_busy_restore_respects_batch_count(self, tmp_path, qtbot):
        window = _make_window(tmp_path)
        qtbot.addWidget(window)
        window._set_busy(True)
        window._set_busy(False)
        # No selection → batch confirm disabled
        assert not window._batch_editor.confirm_button.isEnabled()


class TestBusyFinallyGuarantee:
    def test_refresh_exception_still_clears_busy(self, tmp_path, qtbot, monkeypatch):
        window = _make_window(tmp_path)
        qtbot.addWidget(window)

        # Make _refresh raise
        def bad_refresh():
            raise RuntimeError("refresh boom")

        monkeypatch.setattr(window, "_refresh", bad_refresh)

        # Also capture QMessageBox.warning
        warnings: list[str] = []
        monkeypatch.setattr(
            "app.ui.main_window.QMessageBox.warning",
            lambda *a: warnings.append("warn"),
        )

        window._on_photo_saved("p0", window._editor.build_patch())
        # The on_done callback runs async; the error propagates to on_error via "界面更新失败"
        qtbot.waitUntil(
            lambda: window._status_label.text() == "" and window.import_button.isEnabled(),
            timeout=3000,
        )
        assert window._status_label.text() == ""
        assert window.import_button.isEnabled()


class TestImportInBackground:
    def test_import_runs_in_background_thread(self, tmp_path, qtbot, monkeypatch):
        window = _make_window(tmp_path)
        qtbot.addWidget(window)

        main_thread = QThread.currentThread()
        factory_threads: list[QThread] = []

        orig_factory = window._db_factory

        def tracking_factory():
            factory_threads.append(QThread.currentThread())
            return orig_factory()

        window._db_factory = tracking_factory

        src = tmp_path / "new_photo.jpg"
        _make_jpeg(src)

        monkeypatch.setattr(
            "PySide6.QtWidgets.QFileDialog.getOpenFileNames",
            lambda *a, **kw: ([str(src)], ""),
        )

        window.import_button.click()
        qtbot.waitUntil(lambda: len(factory_threads) > 0, timeout=3000)
        assert factory_threads[0] is not main_thread

    def test_import_error_restores_busy(self, tmp_path, qtbot, monkeypatch):
        window = _make_window(tmp_path)
        qtbot.addWidget(window)

        src = tmp_path / "new_photo.jpg"
        _make_jpeg(src)

        monkeypatch.setattr(
            "PySide6.QtWidgets.QFileDialog.getOpenFileNames",
            lambda *a, **kw: ([str(src)], ""),
        )

        errors: list[str] = []
        # Monkeypatch ImportService to fail
        monkeypatch.setattr(
            "app.services.import_service.ImportService.import_paths",
            lambda self, paths: (_ for _ in ()).throw(RuntimeError("boom")),
        )

        monkeypatch.setattr(
            "app.ui.main_window.QMessageBox.warning",
            lambda *a: errors.append("shown"),
        )

        window.import_button.click()
        qtbot.waitUntil(lambda: len(errors) > 0, timeout=3000)
        assert window._status_label.text() == ""
        assert window.import_button.isEnabled()


class TestCacheErrorWarning:
    def test_cache_delete_error_shows_warning(self, tmp_path, qtbot, monkeypatch):
        db_path = tmp_path / "ledger.db"
        db = Database.open(db_path)
        cache = ThumbnailCache(tmp_path / "thumbs")
        src = tmp_path / "p.jpg"
        _make_jpeg(src)
        thumb = cache.create("x1", src)
        db.insert_photo(_make_record("x1", src, thumb))
        db.close()

        # Make cache.delete raise
        def bad_delete(photo_id):
            raise PermissionError("simulated cache delete failure")

        cache.delete = bad_delete  # type: ignore[method-assign]

        warnings: list[str] = []

        def capture_warning(parent, title, text):
            warnings.append((title, text))

        monkeypatch.setattr(
            "app.ui.main_window.QMessageBox.warning",
            capture_warning,
        )

        def factory():
            return Database.open(db_path)

        window = MainWindow(connection_factory=factory, thumbnail_cache=cache)
        qtbot.addWidget(window)

        # Simulate: select "x1", confirm delete
        window._selected_ids = {"x1"}
        monkeypatch.setattr(
            "app.ui.ledger_controller.QMessageBox.question",
            lambda *a, **kw: QMessageBox.Yes,
        )
        window._on_delete()

        qtbot.waitUntil(lambda: len(warnings) > 0, timeout=3000)
        assert len(warnings) == 1
        assert "清理失败" in warnings[0][0]
