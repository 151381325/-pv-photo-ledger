from pathlib import Path

import openpyxl
import pytest

from app.domain.models import (
    CapturedAtSource,
    PhotoRecord,
)
from app.services.excel_export import (
    build_workbook,
    save_workbook_exclusive,
)


def _make_photo(id: str, captured_at: str, sequence: int, **kw) -> PhotoRecord:
    return PhotoRecord(
        id=id, sequence=sequence,
        captured_at=captured_at,
        captured_at_source=CapturedAtSource.EXIF,
        project_name=kw.get("project_name", "测试项目"),
        area=kw.get("area", "A区"),
        array_name=kw.get("array_name", ""),
        process=kw.get("process", ""),
        contractor=kw.get("contractor", ""),
        description=kw.get("description", ""),
        original_file_name=kw.get("original_file_name", f"IMG_{id}.JPG"),
        file_size=1000, width=800, height=600,
        source_path=Path(kw.get("source_path", f"/photos/IMG_{id}.JPG")),
        thumbnail_cache_path=Path(f"/cache/{id}.jpg"),
        new_file_name=kw.get("new_file_name", ""),
        archived_path=kw.get("archived_path"),
        notes=kw.get("notes", ""),
    )


class TestBuildWorkbook:
    def test_sheet_name(self):
        photos = (_make_photo("p1", "2026-07-15T10:30:00", 1),)
        wb = build_workbook(photos)
        assert wb.active.title == "施工照片台账"

    def test_headers_row(self):
        photos = (_make_photo("p1", "2026-07-15T10:30:00", 1),)
        wb = build_workbook(photos)
        sheet = wb.active
        assert sheet.cell(1, 1).value == "序号"
        assert sheet.cell(1, 12).value == "备注"
        # 12 columns
        assert sheet.max_column == 12

    def test_sort_by_captured_at_then_sequence(self):
        p1 = _make_photo("p1", "2026-07-16T10:00:00", 2)
        p2 = _make_photo("p2", "2026-07-15T10:00:00", 1)
        p3 = _make_photo("p3", "2026-07-15T10:00:00", 3)
        wb = build_workbook((p1, p2, p3))
        sheet = wb.active
        # p2 (07-15,1) → p3 (07-15,3) → p1 (07-16,2)
        assert sheet.cell(2, 1).value == 1
        assert sheet.cell(3, 1).value == 3
        assert sheet.cell(4, 1).value == 2

    def test_date_format_yyyy_mm_dd(self):
        photos = (_make_photo("p1", "2026-07-15T10:30:00", 1),)
        wb = build_workbook(photos)
        sheet = wb.active
        assert sheet.cell(2, 2).value == "2026-07-15"

    def test_archived_path_priority_over_source(self):
        archived = Path("/archive/img.jpg")
        photos = (_make_photo(
            "p1", "2026-07-15T10:30:00", 1,
            source_path="/src/img.jpg",
            archived_path=archived,
        ),)
        wb = build_workbook(photos)
        sheet = wb.active
        assert Path(sheet.cell(2, 11).value) == archived

    def test_source_path_when_no_archived(self):
        src = Path("/src/img.jpg")
        photos = (_make_photo(
            "p1", "2026-07-15T10:30:00", 1,
            source_path=str(src),
        ),)
        wb = build_workbook(photos)
        sheet = wb.active
        assert Path(sheet.cell(2, 11).value) == src

    def test_freeze_panes(self):
        photos = (_make_photo("p1", "2026-07-15T10:30:00", 1),)
        wb = build_workbook(photos)
        assert wb.active.freeze_panes == "A2"

    def test_auto_filter(self):
        photos = (_make_photo("p1", "2026-07-15T10:30:00", 1),)
        wb = build_workbook(photos)
        assert wb.active.auto_filter.ref == "A1:L1"

    def test_multiple_rows(self):
        photos = tuple(_make_photo(f"p{i}", f"2026-07-1{i}T10:00:00", i) for i in range(1, 4))
        wb = build_workbook(photos)
        sheet = wb.active
        assert sheet.max_row == 4  # header + 3 data


class TestSaveWorkbookExclusive:
    def test_saves_successfully(self, tmp_path: Path):
        photos = (_make_photo("p1", "2026-07-15T10:30:00", 1),)
        wb = build_workbook(photos)
        dest = tmp_path / "output.xlsx"
        save_workbook_exclusive(wb, dest)
        assert dest.exists()
        # Re-open and verify
        wb2 = openpyxl.load_workbook(dest)
        assert wb2.active.title == "施工照片台账"

    def test_file_exists_raises(self, tmp_path: Path):
        photos = (_make_photo("p1", "2026-07-15T10:30:00", 1),)
        wb = build_workbook(photos)
        dest = tmp_path / "existing.xlsx"
        dest.write_bytes(b"original data")
        with pytest.raises(FileExistsError):
            save_workbook_exclusive(wb, dest)
        assert dest.read_bytes() == b"original data"

    def test_no_temp_left_behind_on_success(self, tmp_path: Path):
        photos = (_make_photo("p1", "2026-07-15T10:30:00", 1),)
        wb = build_workbook(photos)
        dest = tmp_path / "ok.xlsx"
        save_workbook_exclusive(wb, dest)
        files = list(tmp_path.iterdir())
        assert len(files) == 1
        assert files[0].name == "ok.xlsx"
