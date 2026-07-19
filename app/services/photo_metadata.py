from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from PIL import Image

from app.domain.models import CapturedAtSource

_ALLOWED_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png"})

_EXIF_DATETIME_ORIGINAL = 0x9003  # 36867


class UnsupportedImageError(ValueError):
    """文件格式不在支持的扩展名白名单内。"""


@dataclass(frozen=True, slots=True)
class PhotoMetadata:
    original_file_name: str
    file_size: int
    width: int
    height: int
    captured_at: str
    captured_at_source: CapturedAtSource


def _exif_datetime_to_iso(raw: str) -> str:
    """Convert EXIF DateTimeOriginal (YYYY:MM:DD HH:MM:SS) to ISO 8601.
    Uses strict strptime so malformed dates raise ValueError."""
    dt = datetime.strptime(raw, "%Y:%m:%d %H:%M:%S")
    return dt.isoformat(timespec="seconds")


def read_photo_metadata(path: Path) -> PhotoMetadata:
    if not path.is_file():
        raise FileNotFoundError(f"文件不存在: {path}")

    suffix = path.suffix.lower()
    if suffix not in _ALLOWED_EXTENSIONS:
        raise UnsupportedImageError(f"不支持的图片格式: {suffix}")

    try:
        img = Image.open(path)
        img.verify()
    except Exception as exc:
        raise UnsupportedImageError(f"无法读取图片: {path}") from exc

    # Re-open after verify() — verify closes the file
    img = Image.open(path)
    width, height = img.size
    file_size = path.stat().st_size

    captured_at_source = CapturedAtSource.FILE_MODIFIED
    exif = img.getexif()
    raw = exif.get(_EXIF_DATETIME_ORIGINAL)
    if raw:
        try:
            captured_at = _exif_datetime_to_iso(raw)
            captured_at_source = CapturedAtSource.EXIF
        except (ValueError, TypeError):
            captured_at = datetime.fromtimestamp(
                path.stat().st_mtime
            ).isoformat(timespec="seconds")
    else:
        captured_at = datetime.fromtimestamp(
            path.stat().st_mtime
        ).isoformat(timespec="seconds")

    img.close()

    return PhotoMetadata(
        original_file_name=path.name,
        file_size=file_size,
        width=width,
        height=height,
        captured_at=captured_at,
        captured_at_source=captured_at_source,
    )
