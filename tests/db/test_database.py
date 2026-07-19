import sqlite3
from pathlib import Path

import pytest

from app.db.database import Database
from app.domain.models import (
    CapturedAtSource,
    PhotoPatch,
    PhotoRecord,
)


def make_photo(
    id: str = "test-001",
    sequence: int = 1,
    source_path: str | None = None,
    description: str = "现场原始说明",
    project_name: str = "",
    thumbnail_cache_path: str | None = None,
) -> PhotoRecord:
    return PhotoRecord(
        id=id,
        sequence=sequence,
        captured_at="2026-07-15T10:30:00",
        captured_at_source=CapturedAtSource.EXIF,
        project_name=project_name,
        area="",
        array_name="",
        process="",
        contractor="",
        description=description,
        original_file_name="IMG_0001.JPG",
        file_size=2048000,
        width=4000,
        height=3000,
        source_path=Path(source_path or f"/photos/{id}.JPG"),
        thumbnail_cache_path=Path(thumbnail_cache_path or f"/cache/{id}.jpg"),
    )


class TestDatabaseOpen:
    def test_creates_parent_directory(self, tmp_path: Path):
        db_dir = tmp_path / "sub" / "data"
        db_path = db_dir / "ledger.db"
        db = Database.open(db_path)
        assert db_path.exists()
        assert db_dir.is_dir()
        db.close()

    def test_tables_created_on_first_open(self, tmp_path: Path):
        db_path = tmp_path / "ledger.db"
        db = Database.open(db_path)
        # Verify photos table exists by inserting and reading back
        photo = make_photo()
        db.insert_photo(photo)
        results = db.list_photos()
        assert len(results) == 1
        db.close()


class TestInsertAndList:
    def test_insert_and_retrieve_single_photo(self, tmp_path: Path):
        db = Database.open(tmp_path / "ledger.db")
        photo = make_photo(id="abc-123", sequence=1)
        db.insert_photo(photo)
        results = db.list_photos()
        assert len(results) == 1
        saved = results[0]
        assert saved.id == "abc-123"
        assert saved.sequence == 1
        assert saved.original_file_name == "IMG_0001.JPG"
        assert saved.file_size == 2048000
        assert saved.width == 4000
        assert saved.height == 3000
        db.close()

    def test_list_photos_returns_all_records(self, tmp_path: Path):
        db = Database.open(tmp_path / "ledger.db")
        db.insert_photo(make_photo(id="p1", sequence=1))
        db.insert_photo(make_photo(id="p2", sequence=2))
        db.insert_photo(make_photo(id="p3", sequence=3))
        results = db.list_photos()
        assert len(results) == 3
        db.close()

    def test_source_path_unique_constraint(self, tmp_path: Path):
        db = Database.open(tmp_path / "ledger.db")
        db.insert_photo(make_photo(id="p1", source_path="/photos/same.JPG"))
        with pytest.raises(sqlite3.IntegrityError):
            db.insert_photo(make_photo(id="p2", source_path="/photos/same.JPG"))
        db.close()


class TestUpdatePhoto:
    def test_update_single_photo_fields(self, tmp_path: Path):
        db = Database.open(tmp_path / "ledger.db")
        db.insert_photo(make_photo(id="p1", project_name="旧名称"))
        db.update_photo("p1", PhotoPatch(project_name="新名称", area="B区"))
        saved = db.list_photos()[0]
        assert saved.project_name == "新名称"
        assert saved.area == "B区"
        assert saved.description == "现场原始说明"  # unchanged
        db.close()

    def test_update_clears_field_with_empty_string(self, tmp_path: Path):
        db = Database.open(tmp_path / "ledger.db")
        db.insert_photo(make_photo(id="p1", project_name="有值"))
        db.update_photo("p1", PhotoPatch(project_name=""))
        saved = db.list_photos()[0]
        assert saved.project_name == ""
        db.close()


class TestBatchUpdate:
    def test_batch_update_preserves_unset_description(self, tmp_path: Path):
        db = Database.open(tmp_path / "ledger.db")
        db.insert_photo(make_photo(id="p1", description="现场原始说明"))
        db.insert_photo(make_photo(id="p2", description="另一条说明"))

        db.batch_update(
            ["p1", "p2"],
            PhotoPatch(project_name="毛坝子光伏项目", process="支架安装"),
        )

        saved = db.list_photos()
        for photo in saved:
            assert photo.project_name == "毛坝子光伏项目"
            assert photo.process == "支架安装"
        # descriptions must remain unchanged
        assert saved[0].description == "现场原始说明"
        assert saved[1].description == "另一条说明"
        db.close()

    def test_batch_update_only_touches_given_fields(self, tmp_path: Path):
        db = Database.open(tmp_path / "ledger.db")
        db.insert_photo(make_photo(id="p1", project_name="p1_area_orig"))

        db.batch_update(["p1"], PhotoPatch(area="新区域"))

        saved = db.list_photos()[0]
        assert saved.area == "新区域"
        # project_name should remain unchanged since patch didn't set it
        assert saved.project_name == "p1_area_orig"
        db.close()


class TestDeletePhoto:
    def test_delete_removes_record(self, tmp_path: Path):
        db = Database.open(tmp_path / "ledger.db")
        db.insert_photo(make_photo(id="p1"))
        db.insert_photo(make_photo(id="p2"))
        assert len(db.list_photos()) == 2
        db.delete_photo("p1")
        results = db.list_photos()
        assert len(results) == 1
        assert results[0].id == "p2"
        db.close()

    def test_delete_returns_thumbnail_cache_path(self, tmp_path: Path):
        db = Database.open(tmp_path / "ledger.db")
        db.insert_photo(make_photo(id="p1"))
        result = db.delete_photo("p1")
        assert result == Path("/cache/p1.jpg")
        db.close()

    def test_delete_nonexistent_raises(self, tmp_path: Path):
        db = Database.open(tmp_path / "ledger.db")
        with pytest.raises(ValueError):
            db.delete_photo("no-such-id")
        db.close()


class TestDataPersistence:
    def test_data_survives_reopen(self, tmp_path: Path):
        db_path = tmp_path / "ledger.db"
        db1 = Database.open(db_path)
        db1.insert_photo(make_photo(id="p1", description="持久化测试"))
        db1.close()

        db2 = Database.open(db_path)
        results = db2.list_photos()
        assert len(results) == 1
        assert results[0].description == "持久化测试"
        db2.close()

    def test_archive_status_persists(self, tmp_path: Path):
        db_path = tmp_path / "ledger.db"
        db1 = Database.open(db_path)
        db1.insert_photo(make_photo(id="p1"))
        db1.update_photo("p1", PhotoPatch(notes="已归档备注"))
        db1.close()

        db2 = Database.open(db_path)
        saved = db2.list_photos()[0]
        assert saved.notes == "已归档备注"
        db2.close()
