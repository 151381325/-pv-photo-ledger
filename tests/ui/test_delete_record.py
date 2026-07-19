from pathlib import Path

from PIL import Image
from PySide6.QtCore import QThread
from PySide6.QtWidgets import QMessageBox

from app.db.database import Database
from app.domain.models import (
    CapturedAtSource,
    PhotoRecord,
)
from app.services.thumbnail_cache import ThumbnailCache


def _make_jpeg(path: Path, size: int = 10) -> None:
    img = Image.new("RGB", (size, size))
    img.save(path, "JPEG")


def _make_photo(id: str, source: Path, thumb: Path) -> PhotoRecord:
    return PhotoRecord(
        id=id, sequence=1,
        captured_at="2026-07-15T10:30:00",
        captured_at_source=CapturedAtSource.EXIF,
        project_name="", area="", array_name="", process="", contractor="",
        description="", original_file_name=source.name,
        file_size=source.stat().st_size if source.exists() else 100,
        width=10, height=10,
        source_path=source,
        thumbnail_cache_path=thumb,
    )


# ---------------------------------------------------------------------------
# confirm_delete  —  only shows dialog, returns IDs or None
# ---------------------------------------------------------------------------


class TestConfirmDelete:
    def test_confirm_returns_ids_on_yes(self, qtbot, monkeypatch, tmp_path: Path):
        monkeypatch.setattr(
            "app.ui.ledger_controller.QMessageBox.question",
            lambda *a, **kw: QMessageBox.Yes,
        )
        from app.ui.ledger_controller import LedgerController
        controller = LedgerController(
            connection_factory=lambda: Database.open(tmp_path / "db.db"),
            thumbnail_cache=ThumbnailCache(tmp_path / "th"),
        )
        ids = controller.confirm_delete(("a", "b"))
        assert ids == ("a", "b")

    def test_confirm_returns_none_on_no(self, qtbot, monkeypatch, tmp_path: Path):
        monkeypatch.setattr(
            "app.ui.ledger_controller.QMessageBox.question",
            lambda *a, **kw: QMessageBox.No,
        )
        from app.ui.ledger_controller import LedgerController
        controller = LedgerController(
            connection_factory=lambda: Database.open(tmp_path / "db.db"),
            thumbnail_cache=ThumbnailCache(tmp_path / "th"),
        )
        ids = controller.confirm_delete(("a",))
        assert ids is None

    def test_cancel_does_not_call_connection_factory(self, qtbot, monkeypatch, tmp_path: Path):
        factory_calls: list[int] = []

        def factory():
            factory_calls.append(1)
            return Database.open(tmp_path / "db.db")

        monkeypatch.setattr(
            "app.ui.ledger_controller.QMessageBox.question",
            lambda *a, **kw: QMessageBox.No,
        )
        from app.ui.ledger_controller import LedgerController
        controller = LedgerController(
            connection_factory=factory,
            thumbnail_cache=ThumbnailCache(tmp_path / "th"),
        )
        result = controller.confirm_delete(("x",))
        assert result is None
        assert factory_calls == []


# ---------------------------------------------------------------------------
# delete_confirmed  —  pure DB + cache, no Qt widgets
# ---------------------------------------------------------------------------


class TestDeleteConfirmed:
    def test_deletes_db_row_and_cache(self, tmp_path: Path):
        db_path = tmp_path / "ledger.db"
        db = Database.open(db_path)
        cache_root = tmp_path / "thumbs"
        cache = ThumbnailCache(cache_root)

        src = tmp_path / "photo.jpg"
        _make_jpeg(src)
        archive = tmp_path / "archive" / "photo.jpg"
        archive.parent.mkdir(parents=True)
        _make_jpeg(archive, size=20)
        original_src = src.read_bytes()
        original_archive = archive.read_bytes()

        thumb = cache.create("p1", src)
        record = _make_photo("p1", src, thumb)
        record = PhotoRecord(
            id=record.id, sequence=1,
            captured_at=record.captured_at,
            captured_at_source=record.captured_at_source,
            project_name="", area="", array_name="", process="", contractor="",
            description="", original_file_name=record.original_file_name,
            file_size=record.file_size, width=record.width, height=record.height,
            source_path=record.source_path,
            thumbnail_cache_path=record.thumbnail_cache_path,
            archived_path=archive,
        )
        db.insert_photo(record)
        db.close()

        from app.ui.ledger_controller import LedgerController
        controller = LedgerController(
            connection_factory=lambda: Database.open(db_path),
            thumbnail_cache=cache,
        )
        results = controller.delete_confirmed(("p1",))
        assert len(results) == 1
        assert results[0] == ("p1", None)

        assert len(Database.open(db_path).list_photos()) == 0
        assert src.read_bytes() == original_src
        assert archive.read_bytes() == original_archive
        assert not thumb.exists()

    def test_cache_delete_permission_error_recorded(self, tmp_path: Path, monkeypatch):
        db_path = tmp_path / "ledger.db"
        db = Database.open(db_path)
        cache_root = tmp_path / "thumbs"
        cache = ThumbnailCache(cache_root)

        src = tmp_path / "photo.jpg"
        _make_jpeg(src)
        original_src = src.read_bytes()
        thumb = cache.create("p1", src)
        record = _make_photo("p1", src, thumb)
        db.insert_photo(record)
        db.close()

        # Make delete raise PermissionError
        def failing_delete(photo_id):
            raise PermissionError("simulated cache delete failure")

        cache.delete = failing_delete  # type: ignore[method-assign]

        from app.ui.ledger_controller import LedgerController
        controller = LedgerController(
            connection_factory=lambda: Database.open(db_path),
            thumbnail_cache=cache,
        )
        results = controller.delete_confirmed(("p1",))
        assert len(results) == 1
        pid, err = results[0]
        assert pid == "p1"
        assert err is not None
        assert "缩略图" in err
        assert "simulated cache delete failure" in err

        # DB row removed
        assert len(Database.open(db_path).list_photos()) == 0
        # Source untouched
        assert src.read_bytes() == original_src

    def test_runs_in_worker_thread_not_main(self, tmp_path: Path, qtbot):
        db_path = tmp_path / "ledger.db"
        db = Database.open(db_path)
        cache = ThumbnailCache(tmp_path / "thumbs")
        src = tmp_path / "p.jpg"
        _make_jpeg(src)
        thumb = cache.create("p1", src)
        db.insert_photo(_make_photo("p1", src, thumb))
        db.close()

        main_thread = QThread.currentThread()
        task_threads: list[QThread] = []
        result_holder: list[object] = []

        from app.ui.ledger_controller import LedgerController
        from app.ui.workers import WorkerRunner

        controller = LedgerController(
            connection_factory=lambda: Database.open(db_path),
            thumbnail_cache=cache,
        )
        runner = WorkerRunner()

        def task():
            task_threads.append(QThread.currentThread())
            return controller.delete_confirmed(("p1",))

        runner.run(task, on_finished=lambda r: result_holder.append(r))
        qtbot.waitUntil(lambda: len(result_holder) > 0, timeout=3000)

        assert len(task_threads) == 1
        assert task_threads[0] is not main_thread
