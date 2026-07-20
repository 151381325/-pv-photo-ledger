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
    return name.upper() in _WINDOWS_RESERVED_STEMS


def sanitize_segment(value: str, fallback: str, max_length: int = 60) -> str:
    cleaned = _INVALID_WINDOWS_CHARS.sub("-", value.strip())
    cleaned = _CONTROL_CHARS.sub("-", cleaned)
    cleaned = _MULTIPLE_DASHES.sub("-", cleaned).rstrip(" .")
    cleaned = cleaned or fallback
    dot_idx = cleaned.find(".")
    stem = cleaned[:dot_idx] if dot_idx > 0 else cleaned
    suffix = cleaned[dot_idx:] if dot_idx > 0 else ""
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


class Claim:
    """Context manager that holds an O_EXCL claim open.

    Usage:
        with Claim(candidate) as claim:
            shutil.copy2(src, claim.path)
            # verify, update DB...

    The claim fd is held until the `with` block exits.

    - __exit__ is idempotent (safe to call multiple times).
    - If the `with` body raised an exception, a close failure is
      silently dropped so the original exception is never masked.
    - If the body completed normally but close fails, the error is
      stored in *close_error* (str) rather than raising — the caller
      is responsible for propagating or logging it.
    """

    def __init__(self, candidate: Path) -> None:
        self._candidate = candidate
        self.path: Path = Path()
        self._fd: int = -1
        self._closed: bool = False
        self.close_error: str | None = None

    def __enter__(self) -> "Claim":
        parent = self._candidate.parent
        parent.mkdir(parents=True, exist_ok=True)
        stem = self._candidate.stem
        suffix = self._candidate.suffix
        counter = 1
        while True:
            target = (
                self._candidate
                if counter == 1
                else parent / f"{stem}_{counter:02d}{suffix}"
            )
            try:
                self._fd = os.open(str(target), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                self.path = target
                return self
            except FileExistsError:
                counter += 1

    def __exit__(self, *args: object) -> None:
        """Release the claim fd.

        Always idempotent.  If *close* fails, the error is stored in
        *close_error* regardless of whether the body raised — but the
        original body exception is never masked or replaced.
        """
        if self._closed:
            return
        self._closed = True
        if self._fd >= 0:
            try:
                os.close(self._fd)
            except OSError as exc:
                self.close_error = f"文件关闭异常: {exc}"
            self._fd = -1
