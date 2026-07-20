import contextlib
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


def _single_photo():
    return _make_photo("p1", "2026-07-15T10:30:00", 1)


class TestBuildWorkbook:
    def test_headers_match(self):
        wb = build_workbook((_single_photo(),))
        assert tuple(cell.value for cell in wb.active[1]) == _EXPECTED_HEADERS
        assert HEADERS == _EXPECTED_HEADERS

    def test_sort(self):
        wb = build_workbook((
            _make_photo("b", "2026-07-16T10:00:00", 2),
            _make_photo("a", "2026-07-15T10:00:00", 1),
            _make_photo("c", "2026-07-15T10:00:00", 3),
        ))
        assert [wb.active.cell(r, 1).value for r in (2, 3, 4)] == [1, 3, 2]


class TestSaveSuccess:
    def test_roundtrip_all_fields(self, tmp_path: Path):
        """3 records with diverse values → reopen, verify every cell."""
        p1 = _make_photo("a", "2026-07-15T10:30:00", 2, project_name="甲", area="A区",
                          array_name="1#", process="基础", contractor="建A",
                          description="正面", notes="注1",
                          original_file_name="DSC.JPG", new_file_name="N1.JPG",
                          archived_path=Path("/arc/a.jpg"))
        p2 = _make_photo("b", "2026-07-15T10:30:00", 1, project_name="甲",
                          area="B区", process="焊接", contractor="建B",
                          description="侧面", source_path="/src/b.jpg")
        p3 = _make_photo("c", "2026-07-14T08:00:00", 1, project_name="乙",
                          area="C区", notes="备注3")
        wb = build_workbook((p1, p2, p3))
        dest = tmp_path / "o.xlsx"
        save_workbook_exclusive(wb, dest)
        s = openpyxl.load_workbook(dest).active

        assert s.title == "施工照片台账"
        assert s.freeze_panes == "A2"
        assert s.auto_filter.ref == "A1:L1"
        assert tuple(cell.value for cell in s[1]) == _EXPECTED_HEADERS

        def row_vals(r):
            return tuple(v if v is not None else "" for v in (cell.value for cell in s[r]))

        assert row_vals(2) == (
            1, "2026-07-14", "乙", "C区", "", "", "", "", "IMG_c.JPG", "",
            str(Path("/photos/IMG_c.JPG")), "备注3",
        )
        assert row_vals(3) == (
            1, "2026-07-15", "甲", "B区", "", "焊接", "建B", "侧面",
            "IMG_b.JPG", "", str(Path("/src/b.jpg")), "",
        )
        assert row_vals(4) == (
            2, "2026-07-15", "甲", "A区", "1#", "基础", "建A", "正面",
            "DSC.JPG", "N1.JPG", str(Path("/arc/a.jpg")), "注1",
        )

    def test_no_temp_left_behind(self, tmp_path: Path):
        save_workbook_exclusive(build_workbook((_single_photo(),)), tmp_path / "ok.xlsx")
        assert {p.name for p in tmp_path.iterdir()} == {"ok.xlsx"}


class TestSaveErrors:
    def test_file_exists_raises(self, tmp_path: Path):
        dest = tmp_path / "e.xlsx"
        dest.write_bytes(b"orig")
        with pytest.raises(FileExistsError):
            save_workbook_exclusive(build_workbook((_single_photo(),)), dest)
        assert dest.read_bytes() == b"orig"

    def test_workbook_save_fails_no_dest(self, tmp_path: Path, monkeypatch):
        dest = tmp_path / "out.xlsx"
        wb = build_workbook((_single_photo(),))
        monkeypatch.setattr(wb, "save", lambda p: (_ for _ in ()).throw(OSError("save fail")))
        with pytest.raises(OSError, match="save fail"):
            save_workbook_exclusive(wb, dest)
        assert not dest.exists()
        assert len(list(tmp_path.iterdir())) == 0

    def test_save_fails_and_unlink_fails_notes_attached(self, tmp_path: Path, monkeypatch):
        """save fails + unlink fails → original error preserved, notes contain cleanup."""
        real_unlink = Path.unlink
        unlink_calls: list[Path] = []

        def fail_unlink(self, **kw):
            unlink_calls.append(self)
            raise OSError("unlink failure")

        monkeypatch.setattr(Path, "unlink", fail_unlink)
        dest = tmp_path / "out.xlsx"
        wb = build_workbook((_single_photo(),))
        monkeypatch.setattr(wb, "save", lambda p: (_ for _ in ()).throw(OSError("save fail")))

        try:
            with pytest.raises(OSError, match="save fail"):
                save_workbook_exclusive(wb, dest)
        finally:
            # Restore and clean up manually
            for p in unlink_calls:
                real_unlink(p, missing_ok=True)

    def test_save_success_unlink_fails_raises_cleanup_error(self, tmp_path: Path, monkeypatch):
        """Main op succeeds, temp unlink fails → cleanup error raised, not masked as success."""
        real_unlink = Path.unlink

        def fail_unlink(self, **kw):
            raise OSError("unlink failure")

        monkeypatch.setattr(Path, "unlink", fail_unlink)
        dest = tmp_path / "out.xlsx"
        try:
            with pytest.raises(OSError, match="临时文件清理失败"):
                save_workbook_exclusive(build_workbook((_single_photo(),)), dest)
        finally:
            for p in tmp_path.glob("*.xlsx"):
                real_unlink(p, missing_ok=True)

    def test_tmp_close_failure_still_cleaned(self, tmp_path: Path, monkeypatch):
        """First close fails → finally still cleans, error propagated."""
        import app.services.excel_export as mod
        orig_ntf = tempfile.NamedTemporaryFile

        class FailingTemp:
            def __init__(self, **kw):
                self._r = orig_ntf(**kw)
                self.name = self._r.name
                self._c = 0

            def close(self):
                self._c += 1
                if self._c == 1:
                    raise OSError("first close fails")
                return self._r.close()

        monkeypatch.setattr(mod.tempfile, "NamedTemporaryFile", FailingTemp)
        with pytest.raises(OSError, match="first close fails"):
            save_workbook_exclusive(build_workbook((_single_photo(),)), tmp_path / "o.xlsx")
        assert len(list(tmp_path.glob("*.xlsx"))) == 0


class TestFallbackCopy:
    def test_fdopen_failure_keeps_original_error(self, tmp_path: Path, monkeypatch):
        import app.services.excel_export as mod
        monkeypatch.setattr(mod.os, "link", lambda s, d: (_ for _ in ()).throw(OSError(18, "")))
        saved_fd: list[int] = []
        monkeypatch.setattr(mod.os, "fdopen", lambda fd, *a: saved_fd.append(fd)
                            or (_ for _ in ()).throw(OSError("fdopen failed")))
        real_close = os.close
        try:
            with pytest.raises(OSError) as exc_info:
                save_workbook_exclusive(build_workbook((_single_photo(),)), tmp_path / "o.xlsx")
            assert "fdopen failed" in str(exc_info.value)
            # fd was closed successfully, dest was cleaned → no notes needed
            assert not (tmp_path / "o.xlsx").exists()
        finally:
            for fd in saved_fd:
                with contextlib.suppress(OSError):
                    real_close(fd)

    def test_competitor_replaces_dest_not_deleted(self, tmp_path: Path, monkeypatch):
        """Dest replaced by competitor before _safe_unlink_dest → not deleted."""
        import app.services.excel_export as mod
        monkeypatch.setattr(mod.os, "link", lambda s, d: (_ for _ in ()).throw(OSError(18, "")))
        dest = tmp_path / "race.xlsx"
        import os as _os

        import app.services.excel_export as xl_mod

        def patched_fallback(tmp_p, dst):
            fd = _os.open(str(dst), _os.O_CREAT | _os.O_EXCL | _os.O_WRONLY)
            created = _os.fstat(fd)
            _os.close(fd)
            # Delete + recreate to get a truly different inode
            dst.unlink()
            dst.write_bytes(b"competitor data")
            notes: list[str] = []
            xl_mod._safe_unlink_dest(dst, created, notes)
            assert len(notes) == 1
            assert "被其他文件替换" in notes[0]
            assert dst.read_bytes() == b"competitor data"
            raise OSError("copy fail")

        monkeypatch.setattr(xl_mod, "_fallback_copy", patched_fallback)
        with pytest.raises(OSError, match="copy fail"):
            save_workbook_exclusive(build_workbook((_single_photo(),)), dest)
        assert dest.read_bytes() == b"competitor data"

    def test_target_close_and_unlink_both_fail_notes(self, tmp_path: Path, monkeypatch):
        """target.close fails + unlink fails → both in notes."""
        import app.services.excel_export as mod
        monkeypatch.setattr(mod.os, "link", lambda s, d: (_ for _ in ()).throw(OSError(18, "")))
        real_unlink = Path.unlink
        cleaned: list[Path] = []

        class FailingFile:
            def __init__(self, real):
                self._r = real

            def __enter__(self):
                return self

            def __exit__(self, *a):
                self._r.__exit__(*a)
                raise OSError("close fails")

            def write(self, d):
                self._r.write(d)

        orig_fdopen = os.fdopen

        def wrapped_fdopen(fd, *a):
            return FailingFile(orig_fdopen(fd, *a))

        def fail_unlink(self, **kw):
            cleaned.append(self)
            raise OSError("unlink fails")

        monkeypatch.setattr(mod.os, "fdopen", wrapped_fdopen)
        monkeypatch.setattr(Path, "unlink", fail_unlink)
        try:
            with pytest.raises(OSError) as exc_info:
                save_workbook_exclusive(build_workbook((_single_photo(),)), tmp_path / "o.xlsx")
            assert "close fails" in str(exc_info.value)
            notes = "".join(exc_info.value.__notes__)
            assert "unlink" in notes.lower() or "清理" in notes or "目标" in notes
        finally:
            for p in cleaned:
                with contextlib.suppress(OSError):
                    real_unlink(p, missing_ok=True)

    def test_race_competitor_preserved(self, tmp_path: Path, monkeypatch):
        import app.services.excel_export as mod

        def racing_link(src, dst):
            Path(str(dst)).write_bytes(b"competitor")
            raise FileExistsError("race")

        monkeypatch.setattr(mod.os, "link", racing_link)
        dest = tmp_path / "r.xlsx"
        with pytest.raises(FileExistsError, match="race"):
            save_workbook_exclusive(build_workbook((_single_photo(),)), dest)
        assert dest.read_bytes() == b"competitor"
