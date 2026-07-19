from collections.abc import Callable, Sequence

from PySide6.QtWidgets import QMessageBox

from app.db.database import Database
from app.domain.models import PhotoPatch, PhotoRecord
from app.services.thumbnail_cache import ThumbnailCache

ConnectionFactory = Callable[[], Database]
DeleteItemResult = tuple[str, str | None]  # (photo_id, error_tag or None)
DeleteBatchResult = list[DeleteItemResult]


class LedgerController:
    def __init__(
        self,
        connection_factory: ConnectionFactory,
        thumbnail_cache: ThumbnailCache,
    ) -> None:
        self._db_factory = connection_factory
        self._cache = thumbnail_cache

    # ------------------------------------------------------------------
    # main-thread helpers
    # ------------------------------------------------------------------

    def all_photos(self) -> tuple[PhotoRecord, ...]:
        db = self._db_factory()
        try:
            return tuple(db.list_photos())
        finally:
            db.close()

    # ------------------------------------------------------------------
    # confirm — GUI main thread only (QMessageBox)
    # ------------------------------------------------------------------

    def confirm_delete(self, photo_ids: Sequence[str]) -> tuple[str, ...] | None:
        """Show confirmation dialog. Returns the same IDs if confirmed, None if cancelled."""
        ids = tuple(photo_ids)
        if not ids:
            return None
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
        return ids if reply == QMessageBox.Yes else None

    # ------------------------------------------------------------------
    # background-safe operations (no Qt widgets)
    # ------------------------------------------------------------------

    def update_photo(self, photo_id: str, patch: PhotoPatch) -> None:
        db = self._db_factory()
        try:
            db.update_photo(photo_id, patch)
        finally:
            db.close()

    def batch_update(self, photo_ids: Sequence[str], patch: PhotoPatch) -> None:
        db = self._db_factory()
        try:
            db.batch_update(photo_ids, patch)
        finally:
            db.close()

    def delete_confirmed(self, photo_ids: Sequence[str]) -> DeleteBatchResult:
        """Execute DB + cache delete.  Safe for WorkerRunner.  No Qt widgets."""
        results: DeleteBatchResult = []
        db = self._db_factory()
        try:
            for photo_id in photo_ids:
                try:
                    db.delete_photo(photo_id)
                except ValueError:
                    results.append((photo_id, None))
                    continue
                error_tag: str | None = None
                try:
                    self._cache.delete(photo_id)
                except Exception as exc:
                    error_tag = f"缩略图清理失败: {exc}"
                results.append((photo_id, error_tag))
        finally:
            db.close()
        return results
