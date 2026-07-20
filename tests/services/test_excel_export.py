import tempfile
from pathlib import Path

import openpyxl
import pytest

from app.domain.models import (
    CapturedAtSource,
    PhotoRecord,
)
from app.services.excel_export import (
    HEADERS,
    build_workbook,
    save_workbook_exclusive,
)

_EXPECTED_HEADERS = (
    "序号", "拍摄日期", "项目名称", "施工区域", "方阵", "施工工序",
    "施工单位", "照片说明", "原文件名", "新文件名", "照片路径", "备注",
)


def _make_photo(id: str, captured_at: str, sequence: int, **kw) -> PhotoRecord:
    return PhotoRecord(
        id=id, sequence=sequence, captured_at=captured_at,
        captured_at_source=CapturedAtSource.EXIF,
        project_name=kw.get("project_name", "测试项目"),
        area=kw.get("area", "A区"), array_name=kw.get("array_name", ""),
        process=kw.get("process", ""), contractor=kw.get("contractor", ""),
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
        wb = build_workbook((_make_photo("p1", "2026-07-15T10:30:00", 1),))
        assert wb.active.title == "施工照片台账"

    def test_headers_exact_match(self):
        wb = build_workbook((_make_photo("p1", "2026-07-15T10:30:00", 1),))
        sheet = wb.active
        actual = tuple(cell.value for cell in sheet[1])
        assert actual == _EXPECTED_HEADERS
        assert HEADERS == _EXPECTED_HEADERS

    def test_sort_order(self):
        p1 = _make_photo("p1", "2026-07-16T10:00:00", 2)
        p2 = _make_photo("p2", "2026-07-15T10:00:00", 1)
        p3 = _make_photo("p3", "2026-07-15T10:00:00", 3)
        wb = build_workbook((p1, p2, p3))
        sheet = wb.active
        assert sheet.cell(2, 1).value == 1
        assert sheet.cell(3, 1).value == 3
        assert sheet.cell(4, 1).value == 2

    def test_date_format(self):
        wb = build_workbook((_make_photo("p1", "2026-07-15T10:30:00", 1),))
        assert wb.active.cell(2, 2).value == "2026-07-15"

    def test_archived_path_priority(self):
        wb = build_workbook((_make_photo("p1", "2026-07-15T10:30:00", 1,
            source_path="/src/a.jpg", archived_path=Path("/arc/a.jpg")),))
        assert Path(wb.active.cell(2, 11).value) == Path("/arc/a.jpg")

    def test_freeze_and_filter(self):
        wb = build_workbook((_make_photo("p1", "2026-07-15T10:30:00", 1),))
        assert wb.active.freeze_panes == "A2"
        assert wb.active.auto_filter.ref == "A1:L1"


class TestSaveWorkbookExclusive:
    def test_saves_and_reopens(self, tmp_path: Path):
        wb = build_workbook((_make_photo("p1", "2026-07-15T10:30:00", 1),))
        dest = tmp_path / "ok.xlsx"
        save_workbook_exclusive(wb, dest)
        wb2 = openpyxl.load_workbook(dest)
        s = wb2.active
        assert s.title == "施工照片台账"
        assert s.freeze_panes == "A2"
        assert tuple(cell.value for cell in s[1]) == _EXPECTED_HEADERS
        assert s.cell(2, 2).value == "2026-07-15"

    def test_file_exists_raises(self, tmp_path: Path):
        dest = tmp_path / "e.xlsx"
        dest.write_bytes(b"orig")
        wb = build_workbook((_make_photo("p1", "2026-07-15T10:30:00", 1),))
        with pytest.raises(FileExistsError):
            save_workbook_exclusive(wb, dest)
        assert dest.read_bytes() == b"orig"

    def test_no_temp_left_behind(self, tmp_path: Path):
        wb = build_workbook((_make_photo("p1", "2026-07-15T10:30:00", 1),))
        dest = tmp_path / "ok.xlsx"
        save_workbook_exclusive(wb, dest)
        assert {p.name for p in tmp_path.iterdir()} == {"ok.xlsx"}

    def test_fallback_on_link_failure(self, tmp_path: Path, monkeypatch):
        """os.link raises EXDEV → fallback path produces valid workbook."""
        import app.services.excel_export as mod

        def fail_link(src, dst):
            e = OSError()
            e.errno = 18
            raise e

        monkeypatch.setattr(mod.os, "link", fail_link)
        wb = build_workbook((_make_photo("p1", "2026-07-15T10:30:00", 1),))
        dest = tmp_path / "out.xlsx"
        save_workbook_exclusive(wb, dest)
        wb2 = openpyxl.load_workbook(dest)
        assert wb2.active.title == "施工照片台账"

    def test_fallback_copy_fails_cleans_dest(self, tmp_path: Path, monkeypatch):
        """Fallback copyfileobj fails mid-write → destination cleaned, temp removed."""
        import app.services.excel_export as mod
        monkeypatch.setattr(mod.os, "link", lambda s, d: (_ for _ in ()).throw(OSError(18, "")))

        def fail_copy(src, dst, *a, **kw):
            dst.write(b"partial")
            raise OSError("simulated write error")

        monkeypatch.setattr(mod.shutil, "copyfileobj", fail_copy)
        pre_existing = tmp_path / "unrelated.txt"
        pre_existing.write_text("safe")

        wb = build_workbook((_make_photo("p1", "2026-07-15T10:30:00", 1),))
        dest = tmp_path / "out.xlsx"
        with pytest.raises(OSError, match="simulated write error"):
            save_workbook_exclusive(wb, dest)
        assert not dest.exists(), "destination must not exist after failed fallback"
        assert pre_existing.read_text() == "safe"

    def test_workbook_save_fails_temp_cleaned(self, tmp_path: Path, monkeypatch):
        """workbook.save raises → temp removed, dest not created."""
        dest = tmp_path / "out.xlsx"
        wb = build_workbook((_make_photo("p1", "2026-07-15T10:30:00", 1),))

        monkeypatch.setattr(wb, "save", lambda p: (_ for _ in ()).throw(OSError("save fail")))
        with pytest.raises(OSError, match="save fail"):
            save_workbook_exclusive(wb, dest)
        assert not dest.exists()
        assert len(list(tmp_path.iterdir())) == 0

    def test_race_competitor_file_preserved(self, tmp_path: Path, monkeypatch):
        """os.link gets FileExistsError → raised, temp cleaned."""
        import app.services.excel_export as mod

        # Bypass the early existence check so we can exercise os.link → FileExistsError
        monkeypatch.setattr(Path, "exists", lambda self: False)
        monkeypatch.setattr(mod.os, "link",
            lambda s, d: (_ for _ in ()).throw(FileExistsError("race")))

        wb = build_workbook((_make_photo("p1", "2026-07-15T10:30:00", 1),))
        dest = tmp_path / "race.xlsx"
        with pytest.raises(FileExistsError):
            save_workbook_exclusive(wb, dest)
        assert not dest.exists()

    def test_temp_in_same_dir_as_dest(self, tmp_path: Path, monkeypatch):
        """Temp file must be created in destination.parent."""
        import app.services.excel_export as mod
        temp_paths: list[Path] = []
        orig_ntf = tempfile.NamedTemporaryFile

        def tracking_ntf(**kw):
            t = orig_ntf(**kw)
            temp_paths.append(Path(t.name))
            return t

        monkeypatch.setattr(mod.tempfile, "NamedTemporaryFile", tracking_ntf)
        wb = build_workbook((_make_photo("p1", "2026-07-15T10:30:00", 1),))
        sub = tmp_path / "sub"
        dest = sub / "out.xlsx"
        save_workbook_exclusive(wb, dest)
        assert len(temp_paths) == 1
        assert temp_paths[0].parent == sub
