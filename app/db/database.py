from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from app.domain.models import (
    ArchiveStatus,
    CapturedAtSource,
    PhotoPatch,
    PhotoRecord,
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS photos (
    id                  TEXT PRIMARY KEY,
    sequence            INTEGER NOT NULL,
    captured_at         TEXT NOT NULL,
    captured_at_source  TEXT NOT NULL,
    project_name        TEXT NOT NULL DEFAULT '',
    area                TEXT NOT NULL DEFAULT '',
    array_name          TEXT NOT NULL DEFAULT '',
    process             TEXT NOT NULL DEFAULT '',
    contractor          TEXT NOT NULL DEFAULT '',
    description         TEXT NOT NULL DEFAULT '',
    original_file_name  TEXT NOT NULL,
    file_size           INTEGER NOT NULL,
    width               INTEGER NOT NULL,
    height              INTEGER NOT NULL,
    source_path         TEXT NOT NULL COLLATE NOCASE UNIQUE,
    thumbnail_cache_path TEXT NOT NULL,
    new_file_name       TEXT NOT NULL DEFAULT '',
    archived_path       TEXT,
    notes               TEXT NOT NULL DEFAULT '',
    archive_status      TEXT NOT NULL DEFAULT '待归档',
    created_at          TEXT NOT NULL DEFAULT '',
    updated_at          TEXT NOT NULL DEFAULT ''
);
"""

_FIELDS = (
    "id, sequence, captured_at, captured_at_source, "
    "project_name, area, array_name, process, contractor, "
    "description, original_file_name, file_size, width, height, "
    "source_path, thumbnail_cache_path, new_file_name, archived_path, "
    "notes, archive_status, created_at, updated_at"
)


_STATUS_MIGRATION = {"pending": "待归档", "archived": "已归档", "missing": "缺失", "failed": "失败"}


def _row_to_photo(row: sqlite3.Row) -> PhotoRecord:
    return PhotoRecord(
        id=row["id"],
        sequence=row["sequence"],
        captured_at=row["captured_at"],
        captured_at_source=CapturedAtSource(row["captured_at_source"]),
        project_name=row["project_name"],
        area=row["area"],
        array_name=row["array_name"],
        process=row["process"],
        contractor=row["contractor"],
        description=row["description"],
        original_file_name=row["original_file_name"],
        file_size=row["file_size"],
        width=row["width"],
        height=row["height"],
        source_path=Path(row["source_path"]),
        thumbnail_cache_path=Path(row["thumbnail_cache_path"]),
        new_file_name=row["new_file_name"],
        archived_path=Path(row["archived_path"]) if row["archived_path"] else None,
        notes=row["notes"],
        archive_status=ArchiveStatus(
            _STATUS_MIGRATION.get(row["archive_status"], row["archive_status"])
        ),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _now_iso() -> str:
    return datetime.now(tz=UTC).isoformat(timespec="seconds")


_PATCHABLE = {
    "captured_at",
    "project_name",
    "area",
    "array_name",
    "process",
    "contractor",
    "description",
    "notes",
}


def _patch_clauses(patch: PhotoPatch) -> tuple[list[str], list[str | int]]:
    clauses: list[str] = []
    values: list[str | int] = []
    for field in _PATCHABLE:
        value = getattr(patch, field)
        if value is not None:
            clauses.append(f"{field} = ?")
            values.append(value)
    return clauses, values


class Database:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._conn = connection

    @classmethod
    def open(cls, db_path: Path) -> Database:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 5000")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute(_SCHEMA)
        # Migrate old English status values to Chinese
        for old, new in _STATUS_MIGRATION.items():
            conn.execute(
                "UPDATE photos SET archive_status = ? WHERE archive_status = ?",
                (new, old),
            )
        conn.commit()
        return cls(conn)

    def close(self) -> None:
        self._conn.close()

    # ------------------------------------------------------------------
    # CRUD
    # ------------------------------------------------------------------

    def insert_photo(self, photo: PhotoRecord) -> None:
        now = _now_iso()
        with self._conn:
            self._conn.execute(
                """INSERT INTO photos (
                    id, sequence, captured_at, captured_at_source,
                    project_name, area, array_name, process, contractor,
                    description, original_file_name, file_size, width, height,
                    source_path, thumbnail_cache_path, new_file_name, archived_path,
                    notes, archive_status, created_at, updated_at
                ) VALUES (
                    :id, :sequence, :captured_at, :captured_at_source,
                    :project_name, :area, :array_name, :process, :contractor,
                    :description, :original_file_name, :file_size, :width, :height,
                    :source_path, :thumbnail_cache_path, :new_file_name, :archived_path,
                    :notes, :archive_status, :created_at, :updated_at
                )""",
                {
                    "id": photo.id,
                    "sequence": photo.sequence,
                    "captured_at": photo.captured_at,
                    "captured_at_source": photo.captured_at_source.value,
                    "project_name": photo.project_name,
                    "area": photo.area,
                    "array_name": photo.array_name,
                    "process": photo.process,
                    "contractor": photo.contractor,
                    "description": photo.description,
                    "original_file_name": photo.original_file_name,
                    "file_size": photo.file_size,
                    "width": photo.width,
                    "height": photo.height,
                    "source_path": str(photo.source_path),
                    "thumbnail_cache_path": str(photo.thumbnail_cache_path),
                    "new_file_name": photo.new_file_name,
                    "archived_path": str(photo.archived_path) if photo.archived_path else None,
                    "notes": photo.notes,
                    "archive_status": photo.archive_status.value,
                    "created_at": now,
                    "updated_at": now,
                },
            )

    def list_photos(self) -> list[PhotoRecord]:
        rows = self._conn.execute(
            f"SELECT {_FIELDS} FROM photos ORDER BY sequence"
        ).fetchall()
        return [_row_to_photo(r) for r in rows]

    def update_photo(self, photo_id: str, patch: PhotoPatch) -> None:
        clauses, values = _patch_clauses(patch)
        if not clauses:
            return
        values.append(_now_iso())
        values.append(photo_id)
        with self._conn:
            self._conn.execute(
                f"UPDATE photos SET {', '.join(clauses)}, updated_at = ? WHERE id = ?",
                values,
            )

    def batch_update(self, photo_ids: Sequence[str], patch: PhotoPatch) -> None:
        clauses, values = _patch_clauses(patch)
        if not clauses:
            return
        values.append(_now_iso())
        placeholders = ", ".join("?" for _ in photo_ids)
        values.extend(photo_ids)
        with self._conn:
            self._conn.execute(
                f"UPDATE photos SET {', '.join(clauses)}, updated_at = ? "
                f"WHERE id IN ({placeholders})",
                values,
            )

    def update_archive_info(
        self, photo_id: str, new_file_name: str, archived_path: Path,
        status: ArchiveStatus,
    ) -> None:
        now = _now_iso()
        with self._conn:
            cur = self._conn.execute(
                "UPDATE photos SET new_file_name = ?, archived_path = ?, "
                "archive_status = ?, updated_at = ? WHERE id = ?",
                (new_file_name, str(archived_path), status.value, now, photo_id),
            )
        if cur.rowcount == 0:
            raise ValueError(f"记录不存在: {photo_id}")

    def delete_photo(self, photo_id: str) -> Path:
        row = self._conn.execute(
            "SELECT thumbnail_cache_path FROM photos WHERE id = ?", (photo_id,)
        ).fetchone()
        if row is None:
            raise ValueError(f"记录不存在: {photo_id}")
        cache_path = Path(row["thumbnail_cache_path"])
        with self._conn:
            self._conn.execute("DELETE FROM photos WHERE id = ?", (photo_id,))
        return cache_path
