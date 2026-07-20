import os
import threading
from pathlib import Path

from app.services.file_naming import (
    atomic_claim_path,
    build_relative_path,
    next_available_path,
    sanitize_segment,
)


class TestSanitizeSegment:
    def test_replaces_invalid_chars_with_dash(self):
        assert sanitize_segment('a<>:"/\\|?*b', "x") == "a-b"

    def test_replaces_control_chars(self):
        assert sanitize_segment("a\x00b\x1fc", "x") == "a-b-c"

    def test_handles_reserved_name_CON(self):
        assert sanitize_segment("CON", "x") == "CON-文件"

    def test_handles_CON_txt(self):
        assert sanitize_segment("CON.txt", "x") == "CON-文件.txt"

    def test_handles_CON_tar_gz(self):
        assert sanitize_segment("CON.tar.gz", "x") == "CON-文件.tar.gz"

    def test_handles_NUL_photo_jpg(self):
        assert sanitize_segment("NUL.photo.jpg", "x") == "NUL-文件.photo.jpg"

    def test_handles_lpt1_backup_zip(self):
        assert sanitize_segment("lpt1.backup.zip", "x") == "lpt1-文件.backup.zip"

    def test_reserved_name_case_insensitive(self):
        assert sanitize_segment("con", "x") == "con-文件"

    def test_normal_name_with_dot_not_affected(self):
        assert sanitize_segment("report.txt", "x") == "report.txt"

    def test_empty_string_uses_fallback(self):
        assert sanitize_segment("", "未命名") == "未命名"

    def test_whitespace_only_uses_fallback(self):
        assert sanitize_segment("   ", "未命名") == "未命名"

    def test_preserves_chinese(self):
        assert sanitize_segment("毛坝子光伏项目", "x") == "毛坝子光伏项目"

    def test_truncates_to_max_length(self):
        assert len(sanitize_segment("a" * 100, "x", max_length=60)) == 60

    def test_truncated_strips_trailing(self):
        result = sanitize_segment("a" * 60 + " .", "x", max_length=60)
        assert not result.endswith(" ") and not result.endswith(".")

    def test_strips_trailing_spaces_and_dots(self):
        assert sanitize_segment("hello  ..", "x") == "hello"

    def test_multiple_dashes_collapsed(self):
        assert sanitize_segment('a<>:"b', "x") == "a-b"


class TestBuildRelativePath:
    def _make_photo(self, **kw):
        from app.domain.models import CapturedAtSource, PhotoRecord
        defaults = dict(
            id="p1", sequence=1,
            captured_at="2026-07-15T10:30:00",
            captured_at_source=CapturedAtSource.EXIF,
            project_name="毛坝子光伏项目", area="A区", array_name="1号方阵",
            process="基础施工", contractor="某某建设",
            description="", original_file_name="IMG_0001.JPG",
            file_size=1000, width=800, height=600,
            source_path=Path("/photos/IMG_0001.JPG"),
            thumbnail_cache_path=Path("/cache/t.jpg"),
        )
        defaults.update(kw)
        return PhotoRecord(**defaults)

    def test_directory_structure(self):
        rel = build_relative_path(self._make_photo())
        assert rel.parent == Path("毛坝子光伏项目/2026-07-15/A区-1号方阵-基础施工")

    def test_filename_structure(self):
        rel = build_relative_path(self._make_photo())
        assert rel.name == "2026-07-15_A区_1号方阵_基础施工_0001.JPG"

    def test_sanitizes_project_name_in_path(self):
        rel = build_relative_path(self._make_photo(project_name='a<>b'))
        assert "<" not in str(rel)

    def test_preserves_extension(self):
        rel = build_relative_path(self._make_photo(original_file_name="IMG_0001.JPG"))
        assert rel.suffix == ".JPG"

    def test_fallback_for_empty_project(self):
        rel = build_relative_path(self._make_photo(project_name=""))
        assert rel.parent.parts[0] != ""


class TestNextAvailablePath:
    def test_returns_candidate_when_no_conflict(self, tmp_path: Path):
        assert next_available_path(tmp_path / "f.jpg") == tmp_path / "f.jpg"

    def test_appends_02_when_exists(self, tmp_path: Path):
        (tmp_path / "f.jpg").write_text("x")
        assert next_available_path(tmp_path / "f.jpg").name == "f_02.jpg"

    def test_increments_through_10(self, tmp_path: Path):
        base = tmp_path / "x.txt"
        base.write_text("b")
        for i in range(2, 10):
            (tmp_path / f"x_{i:02d}.txt").write_text("dup")
        assert next_available_path(base).name == "x_10.txt"


class TestAtomicClaimPath:
    def test_claims_free_path_and_returns_fd(self, tmp_path: Path):
        path, fd = atomic_claim_path(tmp_path / "new.jpg")
        assert path.exists()
        assert fd >= 0
        os.close(fd)

    def test_retries_on_conflict(self, tmp_path: Path):
        base = tmp_path / "file.jpg"
        base.write_text("v1")
        (tmp_path / "file_02.jpg").write_text("v2")
        path, fd = atomic_claim_path(base)
        assert path.name == "file_03.jpg"
        os.close(fd)

    def test_existing_file_unchanged_on_conflict(self, tmp_path: Path):
        base = tmp_path / "important.jpg"
        base.write_bytes(b"original-bytes")
        (tmp_path / "important_02.jpg").write_bytes(b"raced")
        path, fd = atomic_claim_path(base)
        os.close(fd)
        assert base.read_bytes() == b"original-bytes"

    def test_claim_blocks_competitor(self, tmp_path: Path):
        """While one claim holds the fd open, a competitor cannot O_EXCL the same path."""
        path1, fd1 = atomic_claim_path(tmp_path / "shared.jpg")
        # Competitor must get _02, not the original
        path2, fd2 = atomic_claim_path(tmp_path / "shared.jpg")
        os.close(fd2)
        os.close(fd1)
        assert path1 != path2
        assert "_02" in path2.name

    def test_claim_released_after_close_then_reclaimable(self, tmp_path: Path):
        path1, fd1 = atomic_claim_path(tmp_path / "x.jpg")
        os.close(fd1)
        # Now the path is freed — but the file still exists, so next claim gets _02
        path2, fd2 = atomic_claim_path(tmp_path / "x.jpg")
        os.close(fd2)
        assert path2.name == "x_02.jpg"

    def test_returns_path_inside_parent(self, tmp_path: Path):
        sub = tmp_path / "sub"
        sub.mkdir()
        path, fd = atomic_claim_path(sub / "x.jpg")
        os.close(fd)
        assert path.parent == sub

    def test_two_threads_race_same_candidate(self, tmp_path: Path):
        """Two threads competing for the same candidate: one gets original, other gets _02."""
        results: list[Path] = []
        barrier = threading.Barrier(2, timeout=5)

        def competitor():
            barrier.wait()
            path, fd = atomic_claim_path(tmp_path / "race.jpg")
            results.append(path)
            os.close(fd)

        t1 = threading.Thread(target=competitor)
        t2 = threading.Thread(target=competitor)
        t1.start()
        t2.start()
        t1.join(timeout=5)
        t2.join(timeout=5)
        assert len(results) == 2
        names = {p.name for p in results}
        assert "race.jpg" in names
        assert "race_02.jpg" in names
