from pathlib import Path

from app.domain.models import (
    ArchiveStatus,
    CapturedAtSource,
    PhotoRecord,
)
from app.ui.ledger_filters import LedgerFilters, filter_photos


def _make_photo(
    id: str,
    captured_at: str = "2026-07-15T10:30:00",
    project_name: str = "项目A",
    area: str = "A区",
    array_name: str = "1号方阵",
    process: str = "基础施工",
    archive_status: str = ArchiveStatus.PENDING,
    original_file_name: str = "IMG_0001.JPG",
    description: str = "",
    notes: str = "",
) -> PhotoRecord:
    return PhotoRecord(
        id=id,
        sequence=1,
        captured_at=captured_at,
        captured_at_source=CapturedAtSource.EXIF,
        project_name=project_name,
        area=area,
        array_name=array_name,
        process=process,
        contractor="",
        description=description,
        original_file_name=original_file_name,
        file_size=1000,
        width=800,
        height=600,
        source_path=Path(f"/photos/{id}.JPG"),
        thumbnail_cache_path=Path(f"/cache/{id}.jpg"),
        notes=notes,
        archive_status=archive_status,
    )


PHOTOS = (
    _make_photo(
        "p1", captured_at="2026-07-15T10:30:00",
        project_name="项目A", area="A区", process="基础施工",
    ),
    _make_photo(
        "p2", captured_at="2026-07-16T09:00:00",
        project_name="项目B", area="B区", process="支架安装",
    ),
    _make_photo(
        "p3", captured_at="2026-07-15T14:00:00",
        project_name="项目A", area="A区", process="组件安装",
        description="正面特写", notes="需补拍",
        archive_status=ArchiveStatus.ARCHIVED,
        original_file_name="DSC_0001.JPG",
    ),
)


class TestFilterDate:
    def test_filter_by_date(self):
        result = filter_photos(PHOTOS, LedgerFilters(date="2026-07-15"))
        assert len(result) == 2
        ids = {r.id for r in result}
        assert ids == {"p1", "p3"}

    def test_empty_date_returns_all(self):
        result = filter_photos(PHOTOS, LedgerFilters(date=""))
        assert len(result) == 3


class TestFilterProject:
    def test_filter_by_project_name(self):
        result = filter_photos(PHOTOS, LedgerFilters(project_name="项目A"))
        assert len(result) == 2
        assert {r.id for r in result} == {"p1", "p3"}

    def test_filter_by_project_no_match(self):
        result = filter_photos(PHOTOS, LedgerFilters(project_name="项目C"))
        assert len(result) == 0


class TestFilterArea:
    def test_filter_by_area(self):
        result = filter_photos(PHOTOS, LedgerFilters(area="B区"))
        assert len(result) == 1
        assert result[0].id == "p2"


class TestFilterProcess:
    def test_filter_by_process(self):
        result = filter_photos(PHOTOS, LedgerFilters(process="支架安装"))
        assert len(result) == 1
        assert result[0].id == "p2"


class TestFilterArchiveStatus:
    def test_filter_by_archive_status(self):
        result = filter_photos(PHOTOS, LedgerFilters(archive_status="archived"))
        assert len(result) == 1
        assert result[0].id == "p3"

    def test_empty_status_returns_all(self):
        result = filter_photos(PHOTOS, LedgerFilters(archive_status=""))
        assert len(result) == 3


class TestFilterKeyword:
    def test_keyword_matches_original_file_name(self):
        result = filter_photos(PHOTOS, LedgerFilters(keyword="DSC"))
        assert len(result) == 1
        assert result[0].id == "p3"

    def test_keyword_matches_description(self):
        result = filter_photos(PHOTOS, LedgerFilters(keyword="特写"))
        assert len(result) == 1
        assert result[0].id == "p3"

    def test_keyword_matches_notes(self):
        result = filter_photos(PHOTOS, LedgerFilters(keyword="补拍"))
        assert len(result) == 1
        assert result[0].id == "p3"

    def test_keyword_does_not_match_project_name(self):
        result = filter_photos(PHOTOS, LedgerFilters(keyword="项目"))
        assert len(result) == 0

    def test_keyword_case_insensitive(self):
        result = filter_photos(PHOTOS, LedgerFilters(keyword="dsc"))
        assert len(result) == 1


class TestCombinedFilters:
    def test_date_and_project(self):
        result = filter_photos(PHOTOS, LedgerFilters(date="2026-07-15", project_name="项目A"))
        assert len(result) == 2

    def test_all_filters_match_none(self):
        result = filter_photos(PHOTOS, LedgerFilters(date="2026-07-15", project_name="项目B"))
        assert len(result) == 0
