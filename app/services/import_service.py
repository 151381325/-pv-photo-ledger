import sqlite3
import uuid
from collections.abc import Sequence
from pathlib import Path

from app.db.database import Database
from app.domain.models import (
    ImportFailure,
    ImportResult,
    PhotoRecord,
)
from app.services.photo_metadata import (
    UnsupportedImageError,
    read_photo_metadata,
)
from app.services.thumbnail_cache import ThumbnailCache


def _safe_delete(cache: ThumbnailCache, photo_id: str, context: str) -> str | None:
    """Best-effort cache delete.  Returns an error tag if delete fails, or None."""
    try:
        cache.delete(photo_id)
    except Exception as exc:
        return f"[清理异常({context}): {exc}]"
    return None


class ImportService:
    def __init__(self, database: Database, thumbnail_cache: ThumbnailCache) -> None:
        self._db = database
        self._cache = thumbnail_cache

    def import_paths(self, paths: Sequence[Path]) -> ImportResult:
        imported: list[PhotoRecord] = []
        skipped: list[Path] = []
        failures: list[ImportFailure] = []

        seen: set[Path] = set()
        existing = {r.source_path for r in self._db.list_photos()}
        next_seq = max((r.sequence for r in self._db.list_photos()), default=0) + 1

        for raw in paths:
            try:
                resolved = raw.resolve(strict=False)
            except OSError as exc:
                failures.append(ImportFailure(path=raw, reason=f"路径解析失败: {exc}"))
                continue

            if resolved in seen or resolved in existing:
                skipped.append(resolved)
                seen.add(resolved)
                continue

            seen.add(resolved)

            try:
                meta = read_photo_metadata(resolved)
            except UnsupportedImageError:
                failures.append(ImportFailure(path=resolved, reason="不支持的图片格式"))
                continue
            except Exception as exc:
                failures.append(ImportFailure(path=resolved, reason=f"读取失败: {exc}"))
                continue

            photo_id = uuid.uuid4().hex[:12]

            # --- thumbnail creation ---
            try:
                thumb_path = self._cache.create(photo_id, resolved)
            except Exception as exc:
                cleanup_tag = _safe_delete(self._cache, photo_id, "缩略图创建失败后清理")
                reason = f"缩略图创建失败: {exc}"
                if cleanup_tag:
                    reason += f" {cleanup_tag}"
                failures.append(ImportFailure(path=resolved, reason=reason))
                continue

            record = PhotoRecord(
                id=photo_id,
                sequence=next_seq,
                captured_at=meta.captured_at,
                captured_at_source=meta.captured_at_source,
                project_name="",
                area="",
                array_name="",
                process="",
                contractor="",
                description="",
                original_file_name=meta.original_file_name,
                file_size=meta.file_size,
                width=meta.width,
                height=meta.height,
                source_path=resolved,
                thumbnail_cache_path=thumb_path,
            )

            # --- database insert ---
            try:
                self._db.insert_photo(record)
            except sqlite3.IntegrityError as exc:
                cleanup_tag = _safe_delete(self._cache, photo_id, "唯一冲突后清理")
                if cleanup_tag is None:
                    skipped.append(resolved)
                else:
                    failures.append(
                        ImportFailure(
                            path=resolved,
                            reason=f"唯一冲突({exc})，缩略图清理失败: {cleanup_tag}",
                        )
                    )
                continue
            except Exception as exc:
                cleanup_tag = _safe_delete(self._cache, photo_id, "数据库写入失败后清理")
                reason = f"数据库写入失败: {exc}"
                if cleanup_tag:
                    reason += f" {cleanup_tag}"
                failures.append(ImportFailure(path=resolved, reason=reason))
                continue

            # Re-read from DB to get canonical timestamps
            for db_record in self._db.list_photos():
                if db_record.id == photo_id:
                    imported.append(db_record)
                    break

            next_seq += 1

        return ImportResult(
            imported=tuple(imported),
            skipped=tuple(skipped),
            failures=tuple(failures),
        )
