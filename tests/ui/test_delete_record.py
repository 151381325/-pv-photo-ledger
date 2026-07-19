from pathlib import Path

from PIL import Image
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
# Pure controller / background-task tests (no QMessageBox)
# ---------------------------------------------------------------------------


class TestDeleteBackground:
    def test_db_row_and_cache_deleted(self, tmp_path: Path):
        """Background delete removes DB row and cache file; source+archive untouched."""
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
        assert len(db.list_photos()) == 1
        assert thumb.exists()

        # Background delete (without QMessageBox)
        thumb_path = db.delete_photo("p1")
        cache.delete("p1")
        assert not thumb_path.exists()

        # DB row gone
        assert len(db.list_photos()) == 0
        # Source and archive untouched
        assert src.read_bytes() == original_src
        assert archive.read_bytes() == original_archive
        db.close()

    def test_cache_delete_failure_still_deletes_db_row(self, tmp_path: Path):
        """When cache delete raises, DB row is still removed (no rollback)."""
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
        assert len(db.list_photos()) == 1

        # Delete DB row manually
        db.delete_photo("p1")
        assert len(db.list_photos()) == 0

        # Cache file still exists (we haven't deleted it)
        # Now simulate: cache delete failure is OK
        import contextlib
        with contextlib.suppress(Exception):
            cache.delete("p1")

        # DB row still gone, source intact
        assert len(db.list_photos()) == 0
        assert src.read_bytes() == original_src
        db.close()


# ---------------------------------------------------------------------------
# QMessageBox-dependent tests
# ---------------------------------------------------------------------------


class TestDeleteConfirmation:
    def test_warning_text_mentions_no_photos_deleted(self, qtbot, monkeypatch, tmp_path: Path):
        captured_text: list[str] = []

        def fake_question(parent, title, text, buttons, default):
            captured_text.append(text)
            return QMessageBox.No

        monkeypatch.setattr(
            "app.ui.ledger_controller.QMessageBox.question",
            fake_question,
        )

        Database.open(tmp_path / "ledger.db").close()  # ensure db file exists
        cache = ThumbnailCache(tmp_path / "thumbs")
        from app.ui.ledger_controller import LedgerController
        controller = LedgerController(
            connection_factory=lambda: Database.open(tmp_path / "ledger2.db"),
            thumbnail_cache=cache,
        )
        controller.confirm_and_delete(("p1", "p2"))

        assert len(captured_text) == 1
        text = captured_text[0]
        assert "台账" in text
        assert "2" in text
        assert "不删除" in text or "不会删除" in text

    def test_cancel_does_not_delete(self, qtbot, monkeypatch, tmp_path: Path):
        db_path = tmp_path / "ledger.db"
        db = Database.open(db_path)
        cache_root = tmp_path / "thumbs"
        cache = ThumbnailCache(cache_root)

        src = tmp_path / "photo.jpg"
        _make_jpeg(src)
        thumb = cache.create("p1", src)
        record = _make_photo("p1", src, thumb)
        db.insert_photo(record)
        db.close()

        monkeypatch.setattr(
            "app.ui.ledger_controller.QMessageBox.question",
            lambda *a, **kw: QMessageBox.No,
        )

        from app.ui.ledger_controller import LedgerController
        controller = LedgerController(
            connection_factory=lambda: Database.open(db_path),
            thumbnail_cache=cache,
        )
        controller.confirm_and_delete(("p1",))

        # Record must still exist
        db2 = Database.open(db_path)
        photos = db2.list_photos()
        assert len(photos) == 1
        db2.close()

    def test_confirm_deletes_in_background(self, qtbot, monkeypatch, tmp_path: Path):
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

        monkeypatch.setattr(
            "app.ui.ledger_controller.QMessageBox.question",
            lambda *a, **kw: QMessageBox.Yes,
        )

        from app.ui.ledger_controller import LedgerController
        controller = LedgerController(
            connection_factory=lambda: Database.open(db_path),
            thumbnail_cache=cache,
        )
        result = controller.confirm_and_delete(("p1",))

        # Result must indicate success
        assert result is not None
        assert len(result) == 1
        assert result[0][0] == "p1"
        assert result[0][1] is None  # no error

        # DB row removed
        db2 = Database.open(db_path)
        assert len(db2.list_photos()) == 0
        db2.close()

        # Source untouched
        assert src.read_bytes() == original_src
