from pathlib import Path

from PySide6.QtWidgets import QMessageBox

from app.db.database import Database
from app.domain.models import (
    CapturedAtSource,
    PhotoRecord,
)
from app.services.thumbnail_cache import ThumbnailCache
from app.ui.ledger_controller import LedgerController


def _make_photo(id: str, source: str = "/p/img.JPG", thumb: str = "/c/t.jpg") -> PhotoRecord:
    return PhotoRecord(
        id=id,
        sequence=1,
        captured_at="2026-07-15T10:30:00",
        captured_at_source=CapturedAtSource.EXIF,
        project_name="",
        area="",
        array_name="",
        process="",
        contractor="",
        description="",
        original_file_name=f"IMG_{id}.JPG",
        file_size=1000,
        width=800,
        height=600,
        source_path=Path(source),
        thumbnail_cache_path=Path(thumb),
    )


class TestDeleteConfirmationText:
    def test_delete_warning_mentions_no_photos_deleted(self, qtbot, monkeypatch):
        """The confirmation dialog must clearly state photos are not deleted."""
        # Intercept QMessageBox.question to capture the text
        captured_text: list[str] = []

        def fake_question(parent, title, text, buttons, default):
            captured_text.append(text)
            return QMessageBox.No  # user cancels

        monkeypatch.setattr(
            "app.ui.ledger_controller.QMessageBox.question",
            fake_question,
        )

        db = Database.open(Path("/tmp/test.db"))
        cache = ThumbnailCache(Path("/tmp/thumbs"))
        controller = LedgerController(db, cache)
        controller.delete_photos(("p1",))

        assert len(captured_text) == 1
        assert "台账" in captured_text[0]
        assert (
            "不删除" in captured_text[0]
            or "不会删除" in captured_text[0]
        )


class TestDeleteCancel:
    def test_cancel_does_not_delete(self, qtbot, monkeypatch, tmp_path: Path):
        """When user clicks No, the record is NOT deleted."""
        db_path = tmp_path / "ledger.db"
        db = Database.open(db_path)
        db.insert_photo(_make_photo("p1", source=str(tmp_path / "p1.JPG")))

        cache_root = tmp_path / "thumbnails"
        cache = ThumbnailCache(cache_root)
        # Create a real thumbnail
        from PIL import Image
        cache_root.mkdir(parents=True)
        thumb_file = cache_root / "p1.jpg"
        img = Image.new("RGB", (10, 10))
        img.save(thumb_file)

        controller = LedgerController(db, cache)

        monkeypatch.setattr(
            "app.ui.ledger_controller.QMessageBox.question",
            lambda *a, **kw: QMessageBox.No,
        )

        controller.delete_photos(("p1",))

        # Record must still exist
        photos = db.list_photos()
        assert len(photos) == 1
        db.close()
