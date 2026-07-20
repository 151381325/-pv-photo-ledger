import errno
import shutil
from collections.abc import Callable, Sequence
from pathlib import Path

from app.db.database import Database
from app.domain.models import (
    ArchiveItemResult,
    ArchiveStatus,
    PhotoRecord,
)
from app.services.file_naming import build_relative_path, next_available_path

ConnectionFactory = Callable[[], Database]


class ArchiveService:
    def __init__(self, connection_factory: ConnectionFactory) -> None:
        self._db_factory = connection_factory

    def archive(
        self, photos: Sequence[PhotoRecord], archive_root: Path,
    ):
        from app.domain.models import ArchiveBatchResult

        root = archive_root.resolve()
        root.mkdir(parents=True, exist_ok=True)

        succeeded: list[ArchiveItemResult] = []
        failed: list[ArchiveItemResult] = []
        stopped_early = False

        for photo in photos:
            if stopped_early:
                failed.append(ArchiveItemResult(
                    photo_id=photo.id, source_path=photo.source_path,
                    destination=Path(), success=False, reason="批次已停止",
                ))
                continue

            if not photo.source_path.is_file():
                failed.append(ArchiveItemResult(
                    photo_id=photo.id, source_path=photo.source_path,
                    destination=Path(), success=False, reason="源文件不存在",
                ))
                continue

            rel = build_relative_path(photo)
            candidate = root / rel
            destination = next_available_path(candidate)

            try:
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(photo.source_path, destination)
            except PermissionError as exc:
                failed.append(ArchiveItemResult(
                    photo_id=photo.id, source_path=photo.source_path,
                    destination=destination, success=False,
                    reason=f"权限不足: {exc}",
                ))
                stopped_early = True
                continue
            except OSError as exc:
                if exc.errno == errno.ENOSPC:
                    failed.append(ArchiveItemResult(
                        photo_id=photo.id, source_path=photo.source_path,
                        destination=destination, success=False,
                        reason="磁盘空间不足",
                    ))
                    stopped_early = True
                    continue
                failed.append(ArchiveItemResult(
                    photo_id=photo.id, source_path=photo.source_path,
                    destination=destination, success=False,
                    reason=f"复制失败: {exc}",
                ))
                continue

            # Verify copy
            if destination.stat().st_size != photo.source_path.stat().st_size:
                failed.append(ArchiveItemResult(
                    photo_id=photo.id, source_path=photo.source_path,
                    destination=destination, success=False,
                    reason="复制后文件大小不一致",
                ))
                continue

            # Update database
            db = self._db_factory()
            try:
                db.update_archive_info(
                    photo.id, destination.name, destination,
                    ArchiveStatus.ARCHIVED.value,
                )
            finally:
                db.close()

            succeeded.append(ArchiveItemResult(
                photo_id=photo.id, source_path=photo.source_path,
                destination=destination, success=True,
            ))

        return ArchiveBatchResult(
            succeeded=tuple(succeeded),
            failed=tuple(failed),
            stopped_early=stopped_early,
        )
