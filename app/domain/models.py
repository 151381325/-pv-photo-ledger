from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path


class CapturedAtSource(StrEnum):
    EXIF = "exif"
    FILE_MODIFIED = "fileModified"


class ArchiveStatus(StrEnum):
    PENDING = "pending"
    ARCHIVED = "archived"
    MISSING = "missing"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class PhotoRecord:
    id: str
    sequence: int
    captured_at: str
    captured_at_source: CapturedAtSource
    project_name: str
    area: str
    array_name: str
    process: str
    contractor: str
    description: str
    original_file_name: str
    file_size: int
    width: int
    height: int
    source_path: Path
    thumbnail_cache_path: Path
    new_file_name: str = ""
    archived_path: Path | None = None
    notes: str = ""
    archive_status: ArchiveStatus = ArchiveStatus.PENDING
    created_at: str = ""
    updated_at: str = ""


@dataclass(frozen=True, slots=True)
class PhotoPatch:
    captured_at: str | None = None
    project_name: str | None = None
    area: str | None = None
    array_name: str | None = None
    process: str | None = None
    contractor: str | None = None
    description: str | None = None
    notes: str | None = None


@dataclass(frozen=True, slots=True)
class ImportFailure:
    path: Path
    reason: str


@dataclass(frozen=True, slots=True)
class ImportResult:
    imported: tuple[PhotoRecord, ...]
    skipped: tuple[Path, ...]
    failures: tuple[ImportFailure, ...]


@dataclass(frozen=True, slots=True)
class ArchiveItemResult:
    photo_id: str
    source_path: Path
    destination: Path
    success: bool
    reason: str = ""


@dataclass(frozen=True, slots=True)
class ArchiveBatchResult:
    succeeded: tuple[ArchiveItemResult, ...]
    failed: tuple[ArchiveItemResult, ...]
    unexecuted: tuple[ArchiveItemResult, ...] = ()
    stopped_early: bool = False
    warnings: tuple[str, ...] = ()
