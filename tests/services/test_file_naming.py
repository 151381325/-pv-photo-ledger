from pathlib import Path

from app.services.file_naming import (
    build_relative_path,
    next_available_path,
    sanitize_segment,
)


class TestSanitizeSegment:
    def test_replaces_invalid_chars_with_dash(self):
        result = sanitize_segment('a<>:"/\\|?*b', "fallback")
        assert result == "a-b"

    def test_replaces_control_chars(self):
        result = sanitize_segment("a\x00b\x1fc", "fallback")
        assert result == "a-b-c"

    def test_strips_trailing_spaces_and_dots(self):
        result = sanitize_segment("hello  ..", "fallback")
        assert result == "hello"

    def test_handles_reserved_name_CON(self):
        result = sanitize_segment("CON", "fallback")
        assert result == "CON-文件"

    def test_handles_reserved_name_PRN(self):
        result = sanitize_segment("PRN", "fallback")
        assert result == "PRN-文件"

    def test_handles_reserved_name_AUX(self):
        result = sanitize_segment("AUX", "fallback")
        assert result == "AUX-文件"

    def test_handles_reserved_name_NUL(self):
        result = sanitize_segment("NUL", "fallback")
        assert result == "NUL-文件"

    def test_handles_reserved_name_COM1(self):
        result = sanitize_segment("COM1", "fallback")
        assert result == "COM1-文件"

    def test_handles_reserved_name_LPT1(self):
        result = sanitize_segment("LPT1", "fallback")
        assert result == "LPT1-文件"

    def test_reserved_name_case_insensitive(self):
        result = sanitize_segment("con", "fallback")
        assert result == "con-文件"

    def test_empty_string_uses_fallback(self):
        result = sanitize_segment("", "未命名")
        assert result == "未命名"

    def test_whitespace_only_uses_fallback(self):
        result = sanitize_segment("   ", "未命名")
        assert result == "未命名"

    def test_preserves_chinese(self):
        result = sanitize_segment("毛坝子光伏项目", "fallback")
        assert result == "毛坝子光伏项目"

    def test_truncates_to_max_length(self):
        long_name = "a" * 100
        result = sanitize_segment(long_name, "fallback", max_length=60)
        assert len(result) == 60

    def test_truncated_result_strips_trailing_chars(self):
        result = sanitize_segment("a" * 60 + " .", "fallback", max_length=60)
        assert len(result) <= 60
        assert not result.endswith(" ")
        assert not result.endswith(".")

    def test_multiple_dashes_collapsed(self):
        result = sanitize_segment('a<>:"b', "fallback")
        assert "---" not in result
        assert result == "a-b"


class TestBuildRelativePath:
    def _make_photo(self, **kw):
        from app.domain.models import (
            CapturedAtSource,
            PhotoRecord,
        )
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
        photo = self._make_photo()
        rel = build_relative_path(photo)
        assert rel.parent == Path("毛坝子光伏项目/2026-07-15/A区-1号方阵-基础施工")

    def test_filename_structure(self):
        photo = self._make_photo()
        rel = build_relative_path(photo)
        assert rel.name == "2026-07-15_A区_1号方阵_基础施工_0001.JPG"

    def test_sanitizes_project_name_in_path(self):
        photo = self._make_photo(project_name='test<>:"/\\|?*')
        rel = build_relative_path(photo)
        assert "<" not in str(rel)
        assert ">" not in str(rel)

    def test_fallback_for_empty_project(self):
        photo = self._make_photo(project_name="")
        rel = build_relative_path(photo)
        assert rel.parent.parts[0] != ""

    def test_preserves_extension(self):
        photo = self._make_photo(original_file_name="IMG_0001.JPG")
        rel = build_relative_path(photo)
        assert rel.suffix == ".JPG"


class TestNextAvailablePath:
    def test_returns_candidate_when_no_conflict(self, tmp_path: Path):
        candidate = tmp_path / "file.jpg"
        result = next_available_path(candidate)
        assert result == candidate

    def test_appends_02_when_exists(self, tmp_path: Path):
        candidate = tmp_path / "file.jpg"
        candidate.write_text("existing")
        result = next_available_path(candidate)
        assert result.name == "file_02.jpg"
        assert result != candidate

    def test_appends_03_when_02_exists(self, tmp_path: Path):
        base = tmp_path / "file.jpg"
        base.write_text("base")
        (tmp_path / "file_02.jpg").write_text("v2")
        result = next_available_path(base)
        assert result.name == "file_03.jpg"

    def test_handles_no_extension(self, tmp_path: Path):
        candidate = tmp_path / "noext"
        candidate.write_text("data")
        result = next_available_path(candidate)
        assert result.name == "noext_02"

    def test_increments_until_free(self, tmp_path: Path):
        base = tmp_path / "x.txt"
        base.write_text("b")
        for i in range(2, 10):
            (tmp_path / f"x_{i:02d}.txt").write_text("dup")
        result = next_available_path(base)
        assert result.name == "x_10.txt"
