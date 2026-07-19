import contextlib
from collections.abc import Sequence

from PySide6.QtWidgets import QMessageBox

from app.db.database import Database
from app.domain.models import PhotoPatch, PhotoRecord
from app.services.thumbnail_cache import ThumbnailCache


class LedgerController:
    def __init__(self, database: Database, thumbnail_cache: ThumbnailCache) -> None:
        self._db = database
        self._cache = thumbnail_cache

    def all_photos(self) -> tuple[PhotoRecord, ...]:
        return tuple(self._db.list_photos())

    def update_photo(self, photo_id: str, patch: PhotoPatch) -> None:
        self._db.update_photo(photo_id, patch)

    def batch_update(self, photo_ids: Sequence[str], patch: PhotoPatch) -> None:
        self._db.batch_update(photo_ids, patch)

    def delete_photos(self, photo_ids: Sequence[str]) -> None:
        ids = list(photo_ids)
        if not ids:
            return

        count = len(ids)
        reply = QMessageBox.question(
            None,
            "确认删除",
            f"确定要删除选中的 {count} 条台账记录吗？\n\n"
            "此操作只删除台账记录和缩略图缓存，"
            "不会删除任何原始照片或归档照片。",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return

        for photo_id in ids:
            try:
                self._db.delete_photo(photo_id)
            except ValueError:
                continue  # already gone
            with contextlib.suppress(Exception):
                self._cache.delete(photo_id)
