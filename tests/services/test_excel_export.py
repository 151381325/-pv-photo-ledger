import os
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
        actual = tuple(cell.value for cell in wb.active[1])
        assert actual == _EXPECTED_HEADERS
        assert HEADERS == _EXPECTED_HEADERS

    def test_sort_order(self):
        p1 = _make_photo("p1", "2026-07-16T10:00:00", 2)
        p2 = _make_photo("p2", "2026-07-15T10:00:00", 1)
        p3 = _make_photo("p3", "2026-07-15T10:00:00", 3)
        wb = build_workbook((p1, p2, p3))
        assert wb.active.cell(2, 1).value == 1
        assert wb.active.cell(3, 1).value == 3
        assert wb.active.cell(4, 1).value == 2


class TestSaveWorkbookExclusive:
    def _save_and_reopen(self, tmp_path: Path, photos):
        wb = build_workbook(photos)
        dest = tmp_path / "out.xlsx"
        save_workbook_exclusive(wb, dest)
        return openpyxl.load_workbook(dest)

    def test_roundtrip_all_fields(self, tmp_path: Path):
        p1 = _make_photo("p1", "2026-07-15T10:30:00", 1, project_name="P1")
        p2 = _make_photo("p2", "2026-07-16T09:00:00", 2, project_name="P2",
                          archived_path=Path("/arc/p2.jpg"))
        wb2 = self._save_and_reopen(tmp_path, (p2, p1))  # p1 sorts first
        s = wb2.active
        assert s.title == "施工照片台账"
        assert tuple(cell.value for cell in s[1]) == _EXPECTED_HEADERS
        assert s.cell(2, 1).value == 1  # p1
        assert s.cell(2, 2).value == "2026-07-15"
        assert s.cell(2, 3).value == "P1"
        assert s.freeze_panes == "A2"
        assert s.auto_filter.ref == "A1:L1"
        # p2 has archived_path → cell K3 = "/arc/p2.jpg"
        assert Path(s.cell(3, 11).value) == Path("/arc/p2.jpg")

    def test_file_exists_raises(self, tmp_path: Path):
        dest = tmp_path / "e.xlsx"
        dest.write_bytes(b"orig")
        wb = build_workbook((_make_photo("p1", "2026-07-15T10:30:00", 1),))
        with pytest.raises(FileExistsError):
            save_workbook_exclusive(wb, dest)
        assert dest.read_bytes() == b"orig"

    def test_no_temp_left_behind(self, tmp_path: Path):
        wb = build_workbook((_make_photo("p1", "2026-07-15T10:30:00", 1),))
        save_workbook_exclusive(wb, tmp_path / "ok.xlsx")
        assert {p.name for p in tmp_path.iterdir()} == {"ok.xlsx"}

    def test_fallback_on_link_failure(self, tmp_path: Path, monkeypatch):
        import app.services.excel_export as mod

        def fail_link(src, dst):
            e = OSError()
            e.errno = 18
            raise e

        monkeypatch.setattr(mod.os, "link", fail_link)
        wb = build_workbook((_make_photo("p1", "2026-07-15T10:30:00", 1),))
        dest = tmp_path / "out.xlsx"
        save_workbook_exclusive(wb, dest)
        assert openpyxl.load_workbook(dest).active.title == "施工照片台账"

    def test_fdopen_failure_closes_fd_cleans_dest(self, tmp_path: Path, monkeypatch):
        """os.fdopen raises → fd closed, dest removed, temp cleaned."""
        import app.services.excel_export as mod
        monkeypatch.setattr(mod.os, "link", lambda s, d: (_ for _ in ()).throw(OSError(18, "")))

        saved_fd: list[int] = []

        def fail_fdopen(fd, *a):
            saved_fd.append(fd)
            raise OSError("simulated fdopen failure")

        monkeypatch.setattr(mod.os, "fdopen", fail_fdopen)
        wb = build_workbook((_make_photo("p1", "2026-07-15T10:30:00", 1),))
        dest = tmp_path / "out.xlsx"
        with pytest.raises(OSError, match="fdopen"):
            save_workbook_exclusive(wb, dest)
        assert not dest.exists()
        # fd must be closed
        assert len(saved_fd) == 1
        with pytest.raises(OSError):
            os.fstat(saved_fd[0])
        # No temp files
        assert len(list(tmp_path.glob("*.xlsx"))) == 0

    def test_copyfileobj_partial_write_cleans_dest(self, tmp_path: Path, monkeypatch):
        """copyfileobj partially writes then fails → dest removed, pre-existing safe."""
        import app.services.excel_export as mod
        monkeypatch.setattr(mod.os, "link", lambda s, d: (_ for _ in ()).throw(OSError(18, "")))

        def fail_copy(src, dst, *a, **kw):
            dst.write(b"partial")
            raise OSError("simulated copy error")

        monkeypatch.setattr(mod.shutil, "copyfileobj", fail_copy)
        pre = tmp_path / "safe.txt"
        pre.write_text("ok")
        wb = build_workbook((_make_photo("p1", "2026-07-15T10:30:00", 1),))
        dest = tmp_path / "out.xlsx"
        with pytest.raises(OSError, match="simulated copy error"):
            save_workbook_exclusive(wb, dest)
        assert not dest.exists()
        assert pre.read_text() == "ok"

    def test_workbook_save_fails_temp_cleaned(self, tmp_path: Path, monkeypatch):
        dest = tmp_path / "out.xlsx"
        wb = build_workbook((_make_photo("p1", "2026-07-15T10:30:00", 1),))
        monkeypatch.setattr(wb, "save", lambda p: (_ for _ in ()).throw(OSError("fail")))
        with pytest.raises(OSError, match="fail"):
            save_workbook_exclusive(wb, dest)
        assert not dest.exists()
        assert len(list(tmp_path.iterdir())) == 0

    def test_race_competitor_preserved(self, tmp_path: Path, monkeypatch):
        """os.link races: competitor writes dest, then raises FileExistsError."""
        import app.services.excel_export as mod
        dest = tmp_path / "race.xlsx"

        def racing_link(src, dst):
            Path(str(dst)).write_bytes(b"competitor data")
            raise FileExistsError("race detected")

        monkeypatch.setattr(mod.os, "link", racing_link)
        wb = build_workbook((_make_photo("p1", "2026-07-15T10:30:00", 1),))
        with pytest.raises(FileExistsError, match="race"):
            save_workbook_exclusive(wb, dest)
        assert dest.read_bytes() == b"competitor data"
        assert len(list(tmp_path.glob("*.xlsx"))) == 1  # only competitor

    def test_temp_in_same_dir_as_dest(self, tmp_path: Path, monkeypatch):
        import app.services.excel_export as mod
        temp_paths: list[Path] = []
        orig_ntf = tempfile.NamedTemporaryFile

        def tracking(**kw):
            t = orig_ntf(**kw)
            temp_paths.append(Path(t.name))
            return t

        monkeypatch.setattr(mod.tempfile, "NamedTemporaryFile", tracking)
        sub = tmp_path / "sub"
        save_workbook_exclusive(
            build_workbook((_make_photo("p1", "2026-07-15T10:30:00", 1),)),
            sub / "out.xlsx",
        )
        assert len(temp_paths) == 1
        assert temp_paths[0].parent == sub
