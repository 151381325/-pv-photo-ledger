import os
import re
from pathlib import Path

from app.domain.models import PhotoRecord

_INVALID_WINDOWS_CHARS = re.compile(r'[<>:"/\\|?*]')
_CONTROL_CHARS = re.compile(r"[\x00-\x1f]")
_MULTIPLE_DASHES = re.compile(r"-{2,}")

_WINDOWS_RESERVED_STEMS = frozenset({
    "CON", "PRN", "AUX", "NUL",
    "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
    "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
})


def _reserved_stem(name: str) -> bool:
    """Check if *name* (already stripped of extension) is a Windows reserved name."""
    return name.upper() in _WINDOWS_RESERVED_STEMS


def sanitize_segment(value: str, fallback: str, max_length: int = 60) -> str:
    cleaned = _INVALID_WINDOWS_CHARS.sub("-", value.strip())
    cleaned = _CONTROL_CHARS.sub("-", cleaned)
    cleaned = _MULTIPLE_DASHES.sub("-", cleaned).rstrip(" .")
    cleaned = cleaned or fallback

    # Check for reserved stem (handles "CON", "CON.txt" etc.)
    stem = cleaned
    suffix = ""
    dot_idx = cleaned.rfind(".")
    if dot_idx > 0:
        stem = cleaned[:dot_idx]
        suffix = cleaned[dot_idx:]

    if _reserved_stem(stem):
        stem = f"{stem}-文件"

    cleaned = stem + suffix
    return cleaned[:max_length].rstrip(" .") or fallback


def build_relative_path(photo: PhotoRecord) -> Path:
    project = sanitize_segment(photo.project_name, "未命名项目")
    date_str = photo.captured_at[:10] if len(photo.captured_at) >= 10 else "未知日期"
    area = sanitize_segment(photo.area, "未命名区域")
    array = sanitize_segment(photo.array_name, "未命名方阵")
    process = sanitize_segment(photo.process, "未命名工序")
    category = f"{area}-{array}-{process}"

    seq = f"{photo.sequence:04d}"
    ext = Path(photo.original_file_name).suffix

    filename = f"{date_str}_{area}_{array}_{process}_{seq}{ext}"
    return Path(project) / date_str / category / filename


def next_available_path(candidate: Path) -> Path:
    if not candidate.exists():
        return candidate
    stem = candidate.stem
    suffix = candidate.suffix
    parent = candidate.parent
    counter = 2
    while True:
        alt = parent / f"{stem}_{counter:02d}{suffix}"
        if not alt.exists():
            return alt
        counter += 1


def atomic_claim_path(candidate: Path) -> Path:
    """Atomically claim a free path by creating an empty file with O_EXCL.
    If candidate exists, retries with _02, _03, ... incrementing.
    The returned path has an empty file created exclusively."""
    parent = candidate.parent
    parent.mkdir(parents=True, exist_ok=True)

    stem = candidate.stem
    suffix = candidate.suffix
    counter = 1  # start with original stem, then _02, _03...
    while True:
        target = candidate if counter == 1 else parent / f"{stem}_{counter:02d}{suffix}"
        try:
            fd = os.open(str(target), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.close(fd)
            return target
        except FileExistsError:
            counter += 1
