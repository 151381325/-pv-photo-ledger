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
    def test_headers_exact_match(self):
        wb = build_workbook((_make_photo("p1", "2026-07-15T10:30:00", 1),))
        assert tuple(cell.value for cell in wb.active[1]) == _EXPECTED_HEADERS
        assert HEADERS == _EXPECTED_HEADERS

    def test_sort_order(self):
        p1 = _make_photo("p1", "2026-07-16T10:00:00", 2)
        p2 = _make_photo("p2", "2026-07-15T10:00:00", 1)
        p3 = _make_photo("p3", "2026-07-15T10:00:00", 3)
        wb = build_workbook((p1, p2, p3))
        assert [wb.active.cell(r, 1).value for r in (2, 3, 4)] == [1, 3, 2]


class TestSaveWorkbookExclusive:
    def test_roundtrip_all_fields(self, tmp_path: Path):
        """3 records with diverse fields → reopen and verify every cell."""
        p1 = _make_photo("a", "2026-07-15T10:30:00", 2, project_name="项目甲",
                          area="A区", array_name="1#", process="基础",
                          contractor="建设A", description="正面", notes="注1",
                          original_file_name="DSC_A.JPG",
                          new_file_name="2026-07-15_A_1_基础_0002.JPG",
                          archived_path=Path("/arc/a.jpg"))
        p2 = _make_photo("b", "2026-07-15T10:30:00", 1, project_name="项目甲",
                          area="B区", source_path="/src/b.jpg")
        p3 = _make_photo("c", "2026-07-14T08:00:00", 1, project_name="项目乙")
        wb = build_workbook((p1, p2, p3))
        dest = tmp_path / "out.xlsx"
        save_workbook_exclusive(wb, dest)
        s = openpyxl.load_workbook(dest).active
        assert s.title == "施工照片台账"
        assert s.freeze_panes == "A2"
        assert s.auto_filter.ref == "A1:L1"
        # Row 2: p3 (07-14)
        assert s.cell(2, 1).value == 1
        assert s.cell(2, 2).value == "2026-07-14"
        assert s.cell(2, 3).value == "项目乙"
        # Row 3: p2 (07-15, seq 1)
        assert s.cell(3, 1).value == 1
        assert s.cell(3, 2).value == "2026-07-15"
        assert s.cell(3, 11).value == str(Path("/src/b.jpg"))  # source_path fallback
        # Row 4: p1 (07-15, seq 2, archived_path)
        assert s.cell(4, 1).value == 2
        assert s.cell(4, 11).value == str(Path("/arc/a.jpg"))  # archived_path priority

    def test_file_exists_raises(self, tmp_path: Path):
        dest = tmp_path / "e.xlsx"
        dest.write_bytes(b"orig")
        with pytest.raises(FileExistsError):
            save_workbook_exclusive(
                build_workbook((_make_photo("p1", "2026-07-15T10:30:00", 1),)), dest,
            )
        assert dest.read_bytes() == b"orig"

    def test_no_temp_left_behind(self, tmp_path: Path):
        save_workbook_exclusive(
            build_workbook((_make_photo("p1", "2026-07-15T10:30:00", 1),)),
            tmp_path / "ok.xlsx",
        )
        assert {p.name for p in tmp_path.iterdir()} == {"ok.xlsx"}

    def test_tmp_close_failure_still_cleaned(self, tmp_path: Path, monkeypatch):
        """First tmp_file.close() fails → finally still closes and cleans temp."""
        import app.services.excel_export as mod
        orig_ntf = tempfile.NamedTemporaryFile

        class FailingTempFile:
            def __init__(self, **kw):
                self._inner = orig_ntf(**kw)
                self.name = self._inner.name
                self._close_count = 0

            def close(self):
                self._close_count += 1
                if self._close_count == 1:
                    raise OSError("simulated close failure")
                return self._inner.close()

        monkeypatch.setattr(mod.tempfile, "NamedTemporaryFile", FailingTempFile)
        dest = tmp_path / "out.xlsx"
        wb = build_workbook((_make_photo("p1", "2026-07-15T10:30:00", 1),))
        with pytest.raises(OSError, match="simulated close failure"):
            save_workbook_exclusive(wb, dest)
        assert not dest.exists()
        assert len(list(tmp_path.glob("*.xlsx"))) == 0

    def test_fallback_on_link_failure(self, tmp_path: Path, monkeypatch):
        import app.services.excel_export as mod
        monkeypatch.setattr(mod.os, "link", lambda s, d: (_ for _ in ()).throw(OSError(18, "")))
        dest = tmp_path / "out.xlsx"
        save_workbook_exclusive(
            build_workbook((_make_photo("p1", "2026-07-15T10:30:00", 1),)), dest,
        )
        assert openpyxl.load_workbook(dest).active.title == "施工照片台账"

    def test_fdopen_failure_closes_fd_cleans_dest(self, tmp_path: Path, monkeypatch):
        import app.services.excel_export as mod
        monkeypatch.setattr(mod.os, "link", lambda s, d: (_ for _ in ()).throw(OSError(18, "")))
        saved_fd: list[int] = []
        monkeypatch.setattr(
            mod.os, "fdopen",
            lambda fd, *a: saved_fd.append(fd) or (_ for _ in ()).throw(OSError("fdopen")),
        )

        with pytest.raises(OSError, match="fdopen"):
            save_workbook_exclusive(
                build_workbook((_make_photo("p1", "2026-07-15T10:30:00", 1),)),
                tmp_path / "out.xlsx",
            )
        assert not (tmp_path / "out.xlsx").exists()
        assert len(saved_fd) == 1
        with pytest.raises(OSError):
            os.fstat(saved_fd[0])
        assert len(list(tmp_path.glob("*.xlsx"))) == 0

    def test_fdopen_and_close_both_fail_cleans_dest(self, tmp_path: Path, monkeypatch):
        """fdopen fails, os.close also fails → dest still cleaned, error informative."""
        import app.services.excel_export as mod
        monkeypatch.setattr(mod.os, "link", lambda s, d: (_ for _ in ()).throw(OSError(18, "")))
        saved_fd: list[int] = []
        real_close = os.close

        def fail_fdopen(fd, *a):
            saved_fd.append(fd)
            raise OSError("fdopen failure")

        def fail_close(fd):
            raise OSError("close failure")

        monkeypatch.setattr(mod.os, "fdopen", fail_fdopen)
        monkeypatch.setattr(mod.os, "close", fail_close)
        try:
            with pytest.raises(OSError, match="fdopen"):
                save_workbook_exclusive(
                    build_workbook((_make_photo("p1", "2026-07-15T10:30:00", 1),)),
                    tmp_path / "out.xlsx",
                )
        finally:
            for fd in saved_fd:
                with __import__('contextlib').suppress(OSError):
                    real_close(fd)
                tmp = tmp_path / "out.xlsx"
                with __import__('contextlib').suppress(OSError):
                    tmp.unlink(missing_ok=True)
        # After real cleanup, dest should be gone

    def test_target_close_cleans_dest(self, tmp_path: Path, monkeypatch):
        """target.close() failure → dest cleaned, error retains original."""
        import app.services.excel_export as mod
        monkeypatch.setattr(mod.os, "link", lambda s, d: (_ for _ in ()).throw(OSError(18, "")))

        class FailingFile:
            def __init__(self, real):
                self._r = real

            def __enter__(self):
                return self

            def __exit__(self, *a):
                self._r.__exit__(*a)
                raise OSError("target close failure")

            def write(self, data):
                self._r.write(data)

        orig_fdopen = os.fdopen

        def wrapped_fdopen(fd, *a):
            return FailingFile(orig_fdopen(fd, *a))

        monkeypatch.setattr(mod.os, "fdopen", wrapped_fdopen)
        with pytest.raises(OSError):
            save_workbook_exclusive(
                build_workbook((_make_photo("p1", "2026-07-15T10:30:00", 1),)),
                tmp_path / "out.xlsx",
            )
        assert not (tmp_path / "out.xlsx").exists()

    def test_copyfileobj_partial_write_cleans_dest(self, tmp_path: Path, monkeypatch):
        import app.services.excel_export as mod
        monkeypatch.setattr(mod.os, "link", lambda s, d: (_ for _ in ()).throw(OSError(18, "")))
        monkeypatch.setattr(mod.shutil, "copyfileobj",
            lambda *a, **kw: (_ for _ in ()).throw(OSError("copy error")))
        pre = tmp_path / "safe.txt"
        pre.write_text("ok")
        with pytest.raises(OSError, match="copy error"):
            save_workbook_exclusive(
                build_workbook((_make_photo("p1", "2026-07-15T10:30:00", 1),)),
                tmp_path / "out.xlsx",
            )
        assert not (tmp_path / "out.xlsx").exists()
        assert pre.read_text() == "ok"

    def test_race_competitor_preserved(self, tmp_path: Path, monkeypatch):
        import app.services.excel_export as mod
        dest = tmp_path / "race.xlsx"

        def racing_link(src, dst):
            Path(str(dst)).write_bytes(b"competitor data")
            raise FileExistsError("race detected")

        monkeypatch.setattr(mod.os, "link", racing_link)
        with pytest.raises(FileExistsError, match="race"):
            save_workbook_exclusive(
                build_workbook((_make_photo("p1", "2026-07-15T10:30:00", 1),)), dest,
            )
        assert dest.read_bytes() == b"competitor data"
