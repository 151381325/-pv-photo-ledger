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
from app.services.file_naming import Claim, build_relative_path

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
        warnings: list[str] = []
        stopped_early = False

        for photo in photos:
            if stopped_early:
                unexecuted.append(ArchiveItemResult(
                    photo_id=photo.id, source_path=photo.source_path,
                    destination=Path(), success=False, reason="批次已停止",
                ))
                continue

            src_path = photo.source_path

            # --- source probe: item failure, continue ---
            try:
                if not src_path.is_file():
                    raise FileNotFoundError
                with open(src_path, "rb") as _probe:
                    pass
            except PermissionError:
                failed.append(ArchiveItemResult(
                    photo_id=photo.id, source_path=src_path,
                    destination=Path(), success=False, reason="源文件不可读取",
                ))
                continue
            except Exception:
                failed.append(ArchiveItemResult(
                    photo_id=photo.id, source_path=src_path,
                    destination=Path(), success=False, reason="源文件不存在",
                ))
                continue

            # --- claim + copy + verify + db ---
            rel = build_relative_path(photo)
            candidate = root / rel
            claim = Claim(candidate)
            db_close_error: str | None = None

            try:
                with claim:
                    destination = claim.path

                    # --- copy ---
                    copy_error: str | None = None
                    copy_fatal = False
                    try:
                        shutil.copy2(src_path, destination)
                    except PermissionError as exc:
                        exc_fn = getattr(exc, "filename", None)
                        if exc_fn and Path(exc_fn).resolve() == src_path.resolve():
                            copy_error = f"源文件读取权限不足: {exc}"
                        else:
                            copy_error = "目标写入权限不足"
                            copy_fatal = True
                    except OSError as exc:
                        if exc.errno == errno.ENOSPC:
                            copy_error = "磁盘空间不足"
                            copy_fatal = True
                        else:
                            copy_error = f"复制失败: {exc}"

                    if copy_error is not None:
                        failed.append(ArchiveItemResult(
                            photo_id=photo.id, source_path=src_path,
                            destination=destination, success=False,
                            reason=copy_error,
                        ))
                        if copy_fatal:
                            stopped_early = True
                        continue

                    # --- verify sizes ---
                    try:
                        src_size = src_path.stat().st_size
                    except OSError as exc:
                        failed.append(ArchiveItemResult(
                            photo_id=photo.id, source_path=src_path,
                            destination=destination, success=False,
                            reason=f"源文件大小校验失败: {exc}",
                        ))
                        continue

                    try:
                        dst_size = destination.stat().st_size
                    except PermissionError:
                        failed.append(ArchiveItemResult(
                            photo_id=photo.id, source_path=src_path,
                            destination=destination, success=False,
                            reason="目标文件大小校验权限不足",
                        ))
                        stopped_early = True
                        continue
                    except OSError as exc:
                        failed.append(ArchiveItemResult(
                            photo_id=photo.id, source_path=src_path,
                            destination=destination, success=False,
                            reason=f"目标文件大小校验失败: {exc}",
                        ))
                        continue

                    if src_size != dst_size:
                        failed.append(ArchiveItemResult(
                            photo_id=photo.id, source_path=src_path,
                            destination=destination, success=False,
                            reason="复制后文件大小不一致",
                        ))
                        continue

                    # --- update database ---
                    update_error: str | None = None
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
                                db_close_error = f"数据库关闭异常: {exc}"

                    if update_error is not None:
                        reason = update_error
                        if db_close_error:
                            reason += f"; {db_close_error}"
                            db_close_error = None  # consumed — don't warn again
                        failed.append(ArchiveItemResult(
                            photo_id=photo.id, source_path=src_path,
                            destination=destination, success=False,
                            reason=reason,
                        ))
                        continue

                    # --- succeeded ---
                    succeeded.append(ArchiveItemResult(
                        photo_id=photo.id, source_path=src_path,
                        destination=destination, success=True,
                    ))

            except PermissionError as exc:
                failed.append(ArchiveItemResult(
                    photo_id=photo.id, source_path=src_path,
                    destination=candidate, success=False,
                    reason=f"目标创建权限不足: {exc}",
                ))
                stopped_early = True
                continue
            except OSError as exc:
                if exc.errno == errno.ENOSPC:
                    stopped_early = True
                    failed.append(ArchiveItemResult(
                        photo_id=photo.id, source_path=src_path,
                        destination=candidate, success=False,
                        reason="磁盘空间不足",
                    ))
                    continue
                failed.append(ArchiveItemResult(
                    photo_id=photo.id, source_path=src_path,
                    destination=candidate, success=False,
                    reason=f"目标创建失败: {exc}",
                ))
                continue
            finally:
                # claim.close_error is set by __exit__ — always consume it
                if claim.close_error is not None:
                    warnings.append(f"{photo.id}: {claim.close_error}")
                if db_close_error is not None:
                    warnings.append(f"{photo.id}: {db_close_error}")

        return ArchiveBatchResult(
            succeeded=tuple(succeeded),
            failed=tuple(failed),
            unexecuted=tuple(unexecuted),
            stopped_early=stopped_early,
            warnings=tuple(warnings),
        )
