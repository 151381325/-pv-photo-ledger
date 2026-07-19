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

            try:
                thumb_path = self._cache.create(photo_id, resolved)
            except Exception as exc:
                # Clean up any partial file
                self._cache.delete(photo_id)
                failures.append(
                    ImportFailure(path=resolved, reason=f"缩略图创建失败: {exc}")
                )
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

            try:
                self._db.insert_photo(record)
            except sqlite3.IntegrityError:
                # UNIQUE conflict on source_path → treat as skip
                self._cache.delete(photo_id)
                skipped.append(resolved)
                continue
            except Exception:
                self._cache.delete(photo_id)
                failures.append(ImportFailure(path=resolved, reason="数据库写入失败"))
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
