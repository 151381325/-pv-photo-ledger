from dataclasses import FrozenInstanceError

import pytest

from app.domain.models import (
    ArchiveStatus,
    CapturedAtSource,
    PhotoPatch,
    PhotoRecord,
)


class TestPhotoPatch:
    def test_all_fields_default_to_none(self):
        patch = PhotoPatch()
        assert patch.captured_at is None
        assert patch.project_name is None
        assert patch.area is None
        assert patch.array_name is None
        assert patch.process is None
        assert patch.contractor is None
        assert patch.description is None
        assert patch.notes is None

    def test_partial_patch_only_sets_given_fields(self):
        patch = PhotoPatch(project_name="毛坝子光伏项目", process="支架安装")
        assert patch.project_name == "毛坝子光伏项目"
        assert patch.process == "支架安装"
        assert patch.area is None
        assert patch.description is None

    def test_patch_is_immutable(self):
        patch = PhotoPatch(project_name="test")
        with pytest.raises(FrozenInstanceError):
            patch.project_name = "changed"  # type: ignore[misc]


class TestPhotoRecord:
    def test_record_is_immutable(self):
        record = PhotoRecord(
            id="abc-123",
            sequence=1,
            captured_at="2026-07-15T10:30:00",
            captured_at_source=CapturedAtSource.EXIF,
            project_name="测试项目",
            area="A区",
            array_name="1号方阵",
            process="基础施工",
            contractor="某某建设",
            description="现场原始说明",
            original_file_name="IMG_0001.JPG",
            file_size=2048000,
            width=4000,
            height=3000,
            source_path="/photos/IMG_0001.JPG",
            thumbnail_cache_path="/cache/thumb.jpg",
        )
        with pytest.raises(FrozenInstanceError):
            record.project_name = "changed"  # type: ignore[misc]

    def test_record_default_values(self):
        record = PhotoRecord(
            id="abc-123",
            sequence=1,
            captured_at="2026-07-15T10:30:00",
            captured_at_source=CapturedAtSource.FILE_MODIFIED,
            project_name="",
            area="",
            array_name="",
            process="",
            contractor="",
            description="",
            original_file_name="IMG_0001.JPG",
            file_size=2048000,
            width=4000,
            height=3000,
            source_path="/photos/IMG_0001.JPG",
            thumbnail_cache_path="/cache/thumb.jpg",
        )
        assert record.new_file_name == ""
        assert record.archived_path is None
        assert record.notes == ""
        assert record.archive_status == ArchiveStatus.PENDING
        assert record.created_at == ""
        assert record.updated_at == ""


class TestEnums:
    def test_captured_at_source_values(self):
        assert CapturedAtSource.EXIF == "exif"
        assert CapturedAtSource.FILE_MODIFIED == "fileModified"

    def test_archive_status_values(self):
        assert ArchiveStatus.PENDING == "pending"
        assert ArchiveStatus.ARCHIVED == "archived"
        assert ArchiveStatus.MISSING == "missing"
        assert ArchiveStatus.FAILED == "failed"
