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

    def test_handles_reserved_name_CON(self):
        assert sanitize_segment("CON", "x") == "CON-文件"

    def test_handles_CON_txt(self):
        assert sanitize_segment("CON.txt", "x") == "CON-文件.txt"

    def test_handles_CON_tar_gz(self):
        """Multi-extension: first-dot-before determines stem."""
        assert sanitize_segment("CON.tar.gz", "x") == "CON-文件.tar.gz"

    def test_handles_NUL_photo_jpg(self):
        assert sanitize_segment("NUL.photo.jpg", "x") == "NUL-文件.photo.jpg"

    def test_handles_lpt1_backup_zip(self):
        assert sanitize_segment("lpt1.backup.zip", "x") == "lpt1-文件.backup.zip"

    def test_normal_name_with_dot_not_affected(self):
        assert sanitize_segment("report.txt", "x") == "report.txt"

    def test_empty_string_uses_fallback(self):
        assert sanitize_segment("", "未命名") == "未命名"

    def test_preserves_chinese(self):
        assert sanitize_segment("毛坝子光伏项目", "x") == "毛坝子光伏项目"

    def test_truncates_to_max_length(self):
        assert len(sanitize_segment("a" * 100, "x", max_length=60)) == 60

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

    def test_fallback_for_empty_project(self):
        rel = build_relative_path(self._make_photo(project_name=""))
        assert rel.parent.parts[0] != ""


class TestNextAvailablePath:
    def test_returns_candidate_when_no_conflict(self, tmp_path: Path):
        assert next_available_path(tmp_path / "f.jpg") == tmp_path / "f.jpg"

    def test_appends_02_when_exists(self, tmp_path: Path):
        (tmp_path / "f.jpg").write_text("x")
        assert next_available_path(tmp_path / "f.jpg").name == "f_02.jpg"


class TestAtomicClaimPath:
    def test_claims_free_path(self, tmp_path: Path):
        path = atomic_claim_path(tmp_path / "new.jpg")
        assert path.exists()

    def test_retries_on_conflict(self, tmp_path: Path):
        base = tmp_path / "file.jpg"
        base.write_text("v1")
        (tmp_path / "file_02.jpg").write_text("v2")
        assert atomic_claim_path(base).name == "file_03.jpg"

    def test_existing_file_unchanged_on_conflict(self, tmp_path: Path):
        base = tmp_path / "important.jpg"
        base.write_bytes(b"original-bytes")
        (tmp_path / "important_02.jpg").write_bytes(b"raced")
        atomic_claim_path(base)
        assert base.read_bytes() == b"original-bytes"
