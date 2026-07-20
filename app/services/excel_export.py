import contextlib
import os
import tempfile
from collections.abc import Sequence
from pathlib import Path

from openpyxl import Workbook

from app.domain.models import PhotoRecord

HEADERS = (
    "序号",
    "拍摄日期",
    "项目名称",
    "施工区域",
    "方阵",
    "施工工序",
    "施工单位",
    "照片说明",
    "原文件名",
    "新文件名",
    "照片路径",
    "备注",
)

_COLUMN_WIDTHS = {
    "A": 8,
    "B": 14,
    "C": 20,
    "D": 14,
    "E": 12,
    "F": 14,
    "G": 16,
    "H": 20,
    "I": 24,
    "J": 24,
    "K": 40,
    "L": 20,
}


def photo_to_row(photo: PhotoRecord) -> tuple:
    photo_path = (
        str(photo.archived_path)
        if photo.archived_path is not None
        else str(photo.source_path)
    )
    date_str = photo.captured_at[:10] if len(photo.captured_at) >= 10 else photo.captured_at
    return (
        photo.sequence,
        date_str,
        photo.project_name,
        photo.area,
        photo.array_name,
        photo.process,
        photo.contractor,
        photo.description,
        photo.original_file_name,
        photo.new_file_name,
        photo_path,
        photo.notes,
    )


def apply_column_widths(sheet) -> None:
    for col_letter, width in _COLUMN_WIDTHS.items():
        sheet.column_dimensions[col_letter].width = width


def build_workbook(photos: Sequence[PhotoRecord]) -> Workbook:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "施工照片台账"
    sheet.append(HEADERS)
    for photo in sorted(photos, key=lambda item: (item.captured_at, item.sequence)):
        sheet.append(photo_to_row(photo))
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = "A1:L1"
    apply_column_widths(sheet)
    return workbook


def save_workbook_exclusive(workbook: Workbook, destination: Path) -> None:
    """Save workbook to *destination* using exclusive creation.

    Uses a temp file + atomic link strategy to avoid overwriting.
    Raises FileExistsError if *destination* already exists.
    """
    dest = destination.resolve()
    if dest.exists():
        raise FileExistsError(f"文件已存在: {dest}")

    dest.parent.mkdir(parents=True, exist_ok=True)

    tmp = Path(tempfile.mktemp(suffix=".xlsx", dir=str(dest.parent)))

    try:
        workbook.save(str(tmp))

        # Try hard link first (atomic on same filesystem)
        try:
            os.link(str(tmp), str(dest))
        except OSError:
            # Fallback: exclusive create + copy
            fd = os.open(str(dest), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            try:
                with open(tmp, "rb") as src_f:
                    chunk = src_f.read()
                os.write(fd, chunk)
            except Exception:
                # Clean up the incomplete destination we just created
                os.close(fd)
                with contextlib.suppress(OSError):
                    dest.unlink(missing_ok=True)
                raise
            else:
                os.close(fd)
    finally:
        # Always remove the temp file
        with contextlib.suppress(OSError):
            tmp.unlink(missing_ok=True)
