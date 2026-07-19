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


def _make_record(
    id: str, source: Path, thumb: Path,
    project_name: str = "", area: str = "",
) -> PhotoRecord:
    return PhotoRecord(
        id=id, sequence=int(id[-1]) if id[-1].isdigit() else 1,
        captured_at="2026-07-15T10:30:00",
        captured_at_source=CapturedAtSource.EXIF,
        project_name=project_name, area=area, array_name="", process="",
        contractor="", description="", original_file_name=source.name,
        file_size=100, width=10, height=10,
        source_path=source,
        thumbnail_cache_path=thumb,
    )


def _make_window(tmp_path: Path, diverse: bool = False) -> MainWindow:
    db_path = tmp_path / "ledger.db"
    db = Database.open(db_path)
    cache = ThumbnailCache(tmp_path / "thumbs")
    photos_dir = tmp_path / "photos"
    photos_dir.mkdir()
    for i in range(3):
        src = photos_dir / f"IMG_{i}.jpg"
        _make_jpeg(src)
        thumb = cache.create(f"p{i}", src)
        if diverse:
            db.insert_photo(_make_record(
                f"p{i}", src, thumb,
                project_name=f"项目{chr(65 + i)}", area=f"{chr(65 + i)}区",
            ))
        else:
            db.insert_photo(_make_record(f"p{i}", src, thumb))
    db.close()

    def factory():
        return Database.open(db_path)

    return MainWindow(connection_factory=factory, thumbnail_cache=cache)


# ---------------------------------------------------------------------------
# shared selection — real widget interaction
# ---------------------------------------------------------------------------


class TestSharedSelection:
    def test_grid_selection_syncs_to_table(self, tmp_path, qtbot):
        window = _make_window(tmp_path)
        qtbot.addWidget(window)
        # Real QListWidget selection
        grid_list = window._grid._list
        grid_list.item(0).setSelected(True)
        grid_list.item(1).setSelected(True)
        qtbot.waitUntil(lambda: len(window._table.selected_ids()) > 0, timeout=1000)
        assert set(window._table.selected_ids()) == {"p0", "p1"}

    def test_table_selection_syncs_to_grid(self, tmp_path, qtbot):
        window = _make_window(tmp_path)
        qtbot.addWidget(window)
        # Real QTableWidget selection — set items selected directly
        # (selectRow clears previous selection, so use item selection)
        window._table._table.item(0, 0).setSelected(True)
        window._table._table.item(2, 0).setSelected(True)
        qtbot.waitUntil(lambda: len(window._grid.selected_ids()) > 0, timeout=1000)
        assert set(window._grid.selected_ids()) == {"p0", "p2"}

    def test_view_switch_preserves_selection(self, tmp_path, qtbot):
        window = _make_window(tmp_path)
        qtbot.addWidget(window)
        # Select p0, p1 in grid via real widget interaction
        window._grid._list.item(0).setSelected(True)
        window._grid._list.item(1).setSelected(True)
        qtbot.waitUntil(lambda: bool(window._selected_ids), timeout=1000)
        assert window._selected_ids == {"p0", "p1"}

        # Switch to table view via real button click
        window._table_btn.click()
        qtbot.waitUntil(
            lambda: window._stack.currentIndex() == 1, timeout=1000,
        )
        assert set(window._table.selected_ids()) == {"p0", "p1"}

        # Switch back to grid via real button click
        window._grid_btn.click()
        qtbot.waitUntil(
            lambda: window._stack.currentIndex() == 0, timeout=1000,
        )
        assert set(window._grid.selected_ids()) == {"p0", "p1"}


class TestFilterPreservesVisible:
    def test_filter_removes_invisible_batch_editor_cleared(self, tmp_path, qtbot):
        window = _make_window(tmp_path, diverse=True)
        qtbot.addWidget(window)
        # Select all 3 initially
        window._grid._list.selectAll()
        qtbot.waitUntil(lambda: len(window._selected_ids) == 3, timeout=1000)
        assert window._selected_ids == {"p0", "p1", "p2"}

        # Apply filter that only matches 项目A (p0)
        window._filter_widget._project.setText("项目A")
        qtbot.waitUntil(lambda: len(window._selected_ids) < 3, timeout=1000)

        # Only p0 should remain
        assert window._selected_ids == {"p0"}
        assert set(window._grid.selected_ids()) == {"p0"}
        assert set(window._table.selected_ids()) == {"p0"}
        assert window._batch_editor.photo_ids == ("p0",)


# ---------------------------------------------------------------------------
# busy state
# ---------------------------------------------------------------------------


class TestBusyState:
    def test_busy_disables_all(self, tmp_path, qtbot):
        window = _make_window(tmp_path)
        qtbot.addWidget(window)
        window._set_busy(True)
        for btn in window._toolbar_buttons:
            assert not btn.isEnabled()
        assert not window._batch_editor.confirm_button.isEnabled()

    def test_busy_restore_no_photo_loaded(self, tmp_path, qtbot):
        window = _make_window(tmp_path)
        qtbot.addWidget(window)
        window._set_busy(True)
        window._set_busy(False)
        # No photo loaded → save button stays disabled
        assert not window._editor._save_button.isEnabled()

    def test_busy_restore_photo_loaded(self, tmp_path, qtbot):
        window = _make_window(tmp_path)
        qtbot.addWidget(window)
        # Load a photo
        photos = window._controller.all_photos()
        window._editor.load_photo(photos[0])
        assert window._editor._save_button.isEnabled()
        window._set_busy(True)
        assert not window._editor._save_button.isEnabled()
        window._set_busy(False)
        # Photo still loaded → save enabled
        assert window._editor._save_button.isEnabled()

    def test_busy_restore_batch_n0_disabled(self, tmp_path, qtbot):
        window = _make_window(tmp_path)
        qtbot.addWidget(window)
        window._selected_ids = set()
        window._sync_batch_editor()
        assert not window._batch_editor.confirm_button.isEnabled()
        window._set_busy(True)
        window._set_busy(False)
        assert not window._batch_editor.confirm_button.isEnabled()

    def test_busy_restore_batch_n2_enabled(self, tmp_path, qtbot):
        window = _make_window(tmp_path)
        qtbot.addWidget(window)
        window._selected_ids = {"p0", "p1"}
        window._sync_batch_editor()
        assert window._batch_editor.confirm_button.isEnabled()
        window._set_busy(True)
        window._set_busy(False)
        assert window._batch_editor.confirm_button.isEnabled()

    def test_normal_task_clears_status_and_restores_toolbar(self, tmp_path, qtbot):
        window = _make_window(tmp_path)
        qtbot.addWidget(window)
        done: list[bool] = []

        window._set_busy(True)
        window._runner.run(
            lambda: None,
            on_finished=lambda v: (window._set_busy(False), done.append(True)),
        )
        qtbot.waitUntil(lambda: len(done) > 0, timeout=3000)
        assert window._status_label.text() == ""
        assert window.import_button.isEnabled()


class TestBusyFinallyGuarantee:
    def test_refresh_exception_still_clears_busy(self, tmp_path, qtbot, monkeypatch):
        window = _make_window(tmp_path)
        qtbot.addWidget(window)

        def bad_refresh():
            raise RuntimeError("refresh boom")

        monkeypatch.setattr(window, "_refresh", bad_refresh)

        warnings: list[str] = []
        monkeypatch.setattr(
            "app.ui.main_window.QMessageBox.warning",
            lambda *a: warnings.append("warn"),
        )

        window._on_photo_saved("p0", window._editor.build_patch())
        qtbot.waitUntil(
            lambda: window._status_label.text() == "" and window.import_button.isEnabled(),
            timeout=3000,
        )
        assert window.import_button.isEnabled()


# ---------------------------------------------------------------------------
# import in background
# ---------------------------------------------------------------------------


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
        # Wait for completion
        qtbot.waitUntil(lambda: window._runner.active_task_count == 0, timeout=3000)
        assert window._status_label.text() == ""
        assert window.import_button.isEnabled()

    def test_import_error_restores_busy(self, tmp_path, qtbot, monkeypatch):
        window = _make_window(tmp_path)
        qtbot.addWidget(window)

        src = tmp_path / "new_photo.jpg"
        _make_jpeg(src)

        monkeypatch.setattr(
            "PySide6.QtWidgets.QFileDialog.getOpenFileNames",
            lambda *a, **kw: ([str(src)], ""),
        )
        monkeypatch.setattr(
            "app.services.import_service.ImportService.import_paths",
            lambda self, paths: (_ for _ in ()).throw(RuntimeError("boom")),
        )

        errors: list[str] = []
        monkeypatch.setattr(
            "app.ui.main_window.QMessageBox.warning",
            lambda *a: errors.append("shown"),
        )

        window.import_button.click()
        qtbot.waitUntil(lambda: len(errors) > 0, timeout=3000)
        qtbot.waitUntil(lambda: window._runner.active_task_count == 0, timeout=3000)
        assert window._status_label.text() == ""
        assert window.import_button.isEnabled()


# ---------------------------------------------------------------------------
# cache error
# ---------------------------------------------------------------------------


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

        def bad_delete(photo_id):
            raise PermissionError("simulated cache delete failure")

        cache.delete = bad_delete  # type: ignore[method-assign]

        warnings: list[tuple] = []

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

        window._selected_ids = {"x1"}
        monkeypatch.setattr(
            "app.ui.ledger_controller.QMessageBox.question",
            lambda *a, **kw: QMessageBox.Yes,
        )
        window._on_delete()

        qtbot.waitUntil(lambda: len(warnings) > 0, timeout=3000)
        assert len(warnings) == 1
        assert "清理失败" in warnings[0][0]
