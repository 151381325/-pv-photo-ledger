import errno
import os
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

            # --- source-level check: item failure, continue ---
            # Explicitly verify source is readable (distinguishes source vs dest errors)
            try:
                if not photo.source_path.is_file():
                    raise FileNotFoundError
                # Probe readability
                with open(photo.source_path, "rb") as _probe:
                    pass
            except PermissionError:
                failed.append(ArchiveItemResult(
                    photo_id=photo.id, source_path=photo.source_path,
                    destination=Path(), success=False, reason="源文件不可读取",
                ))
                continue
            except Exception:
                failed.append(ArchiveItemResult(
                    photo_id=photo.id, source_path=photo.source_path,
                    destination=Path(), success=False, reason="源文件不存在",
                ))
                continue

            # --- build path and atomically claim destination ---
            rel = build_relative_path(photo)
            candidate = root / rel
            fd = -1

            try:
                destination, fd = atomic_claim_path(candidate)
            except PermissionError as exc:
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

            # --- copy (claim fd held until this block exits) ---
            copy_error: str | None = None
            fatal = False
            try:
                shutil.copy2(photo.source_path, destination)
            except PermissionError:
                copy_error = "目标写入权限不足"
                fatal = True
            except OSError as exc:
                if exc.errno == errno.ENOSPC:
                    copy_error = "磁盘空间不足"
                    fatal = True
                else:
                    copy_error = f"复制失败: {exc}"
            finally:
                if copy_error is not None:
                    os.close(fd)
                    fd = -1

            if copy_error is not None:
                failed.append(ArchiveItemResult(
                    photo_id=photo.id, source_path=photo.source_path,
                    destination=destination, success=False, reason=copy_error,
                ))
                if fatal:
                    stopped_early = True
                continue

            # --- verify copy size ---
            try:
                src_size = photo.source_path.stat().st_size
                dst_size = destination.stat().st_size
            except OSError as exc:
                os.close(fd)
                failed.append(ArchiveItemResult(
                    photo_id=photo.id, source_path=photo.source_path,
                    destination=destination, success=False,
                    reason=f"校验文件大小失败: {exc}",
                ))
                continue

            size_ok = src_size == dst_size
            if not size_ok:
                os.close(fd)
                fd = -1
                failed.append(ArchiveItemResult(
                    photo_id=photo.id, source_path=photo.source_path,
                    destination=destination, success=False,
                    reason="复制后文件大小不一致",
                ))
                continue

            # --- update database ---
            update_error: str | None = None
            close_error: str | None = None
            try:
                db = self._db_factory()
            except Exception as exc:
                update_error = f"数据库连接失败: {exc}"
            else:
                try:
                    db.update_archive_info(
                        photo.id, destination.name, destination,
                        ArchiveStatus.ARCHIVED,
                    )
                except Exception as exc:
                    update_error = f"数据库更新失败: {exc}"
                finally:
                    try:
                        db.close()
                    except Exception as exc:
                        close_error = f"数据库关闭异常: {exc}"

            # Release the claim fd after DB result is known
            os.close(fd)
            fd = -1

            if update_error is not None:
                reason = update_error
                if close_error:
                    reason += f"; {close_error}"
                failed.append(ArchiveItemResult(
                    photo_id=photo.id, source_path=photo.source_path,
                    destination=destination, success=False, reason=reason,
                ))
                continue
            # close_error alone does NOT fail the item — update succeeded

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
