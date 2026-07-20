import errno
import shutil
from collections.abc import Callable, Sequence
from pathlib import Path

from app.db.database import Database
from app.domain.models import (
    ArchiveBatchResult,
    ArchiveItemResult,
    ArchiveStatus,
    PhotoRecord,
)
from app.services.file_naming import atomic_claim_path, build_relative_path

ConnectionFactory = Callable[[], Database]


class ArchiveService:
    def __init__(self, connection_factory: ConnectionFactory) -> None:
        self._db_factory = connection_factory

    def archive(
        self, photos: Sequence[PhotoRecord], archive_root: Path,
    ) -> ArchiveBatchResult:
        root = archive_root.resolve()
        if not root.is_dir():
            return ArchiveBatchResult(
                succeeded=(),
                failed=(ArchiveItemResult(
                    photo_id="", source_path=Path(), destination=Path(),
                    success=False, reason=f"归档目录不存在或不是目录: {root}",
                ),),
                unexecuted=tuple(
                    ArchiveItemResult(
                        photo_id=p.id, source_path=p.source_path,
                        destination=Path(), success=False, reason="批次未执行",
                    )
                    for p in photos
                ),
            )

        succeeded: list[ArchiveItemResult] = []
        failed: list[ArchiveItemResult] = []
        unexecuted: list[ArchiveItemResult] = []
        stopped_early = False

        for photo in photos:
            if stopped_early:
                unexecuted.append(ArchiveItemResult(
                    photo_id=photo.id, source_path=photo.source_path,
                    destination=Path(), success=False, reason="批次已停止",
                ))
                continue

            # Source-level errors: item failure, continue
            if not photo.source_path.is_file():
                failed.append(ArchiveItemResult(
                    photo_id=photo.id, source_path=photo.source_path,
                    destination=Path(), success=False, reason="源文件不存在",
                ))
                continue

            # Build path and atomically claim destination
            rel = build_relative_path(photo)
            candidate = root / rel

            try:
                destination = atomic_claim_path(candidate)
            except PermissionError as exc:
                # Can't create destination → fatal for batch
                failed.append(ArchiveItemResult(
                    photo_id=photo.id, source_path=photo.source_path,
                    destination=candidate, success=False,
                    reason=f"目标创建权限不足: {exc}",
                ))
                stopped_early = True
                continue
            except OSError as exc:
                if exc.errno == errno.ENOSPC:
                    stopped_early = True
                    failed.append(ArchiveItemResult(
                        photo_id=photo.id, source_path=photo.source_path,
                        destination=candidate, success=False,
                        reason="磁盘空间不足",
                    ))
                    continue
                failed.append(ArchiveItemResult(
                    photo_id=photo.id, source_path=photo.source_path,
                    destination=candidate, success=False,
                    reason=f"目标创建失败: {exc}",
                ))
                continue

            # Copy — keep destination on failure for manual handling / _02 retry
            try:
                shutil.copy2(photo.source_path, destination)
            except PermissionError:
                # Destination write error → fatal
                failed.append(ArchiveItemResult(
                    photo_id=photo.id, source_path=photo.source_path,
                    destination=destination, success=False,
                    reason="目标写入权限不足",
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
                else:
                    failed.append(ArchiveItemResult(
                        photo_id=photo.id, source_path=photo.source_path,
                        destination=destination, success=False,
                        reason=f"复制失败: {exc}",
                    ))
                # Keep destination for manual handling
                continue

            # Verify copy size
            if destination.stat().st_size != photo.source_path.stat().st_size:
                failed.append(ArchiveItemResult(
                    photo_id=photo.id, source_path=photo.source_path,
                    destination=destination, success=False,
                    reason="复制后文件大小不一致",
                ))
                # Keep the destination file for manual handling
                continue

            # Update database
            db_error: str | None = None
            try:
                db = self._db_factory()
            except Exception as exc:
                db_error = f"数据库连接失败: {exc}"
            else:
                try:
                    db.update_archive_info(
                        photo.id, destination.name, destination,
                        ArchiveStatus.ARCHIVED,
                    )
                except Exception as exc:
                    db_error = f"数据库更新失败: {exc}"
                finally:
                    db.close()

            if db_error is not None:
                failed.append(ArchiveItemResult(
                    photo_id=photo.id, source_path=photo.source_path,
                    destination=destination, success=False, reason=db_error,
                ))
                # Keep destination — file exists but DB not updated; needs retry
                continue

            succeeded.append(ArchiveItemResult(
                photo_id=photo.id, source_path=photo.source_path,
                destination=destination, success=True,
            ))

        return ArchiveBatchResult(
            succeeded=tuple(succeeded),
            failed=tuple(failed),
            unexecuted=tuple(unexecuted),
            stopped_early=stopped_early,
        )
