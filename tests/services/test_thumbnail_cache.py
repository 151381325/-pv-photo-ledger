from pathlib import Path

import pytest
from PIL import Image

from app.services.thumbnail_cache import ThumbnailCache


def _make_test_image(path: Path, width: int = 800, height: int = 600) -> None:
    img = Image.new("RGB", (width, height), color=(100, 150, 200))
    img.save(path, "JPEG")


class TestThumbnailCreate:
    def test_creates_jpeg_thumbnail(self, tmp_path: Path):
        src = tmp_path / "src.jpg"
        _make_test_image(src)
        cache_root = tmp_path / "thumbnails"
        cache = ThumbnailCache(cache_root)

        thumb_path = cache.create("photo-001", src)
        assert thumb_path.exists()
        assert thumb_path.suffix.lower() in (".jpg", ".jpeg")

    def test_thumbnail_longest_edge_not_exceeds_320(self, tmp_path: Path):
        src = tmp_path / "src.jpg"
        _make_test_image(src, width=800, height=600)
        cache_root = tmp_path / "thumbnails"
        cache = ThumbnailCache(cache_root)

        thumb_path = cache.create("photo-001", src)
        with Image.open(thumb_path) as thumb:
            assert max(thumb.width, thumb.height) <= 320

    def test_creates_cache_directory_if_missing(self, tmp_path: Path):
        src = tmp_path / "src.jpg"
        _make_test_image(src)
        cache_root = tmp_path / "nested" / "cache"
        cache = ThumbnailCache(cache_root)

        cache.create("photo-001", src)
        assert cache_root.is_dir()

    def test_thumbnail_is_valid_image(self, tmp_path: Path):
        src = tmp_path / "src.jpg"
        _make_test_image(src)
        cache_root = tmp_path / "thumbnails"
        cache = ThumbnailCache(cache_root)

        thumb_path = cache.create("photo-001", src)
        with Image.open(thumb_path) as thumb:
            assert thumb.mode == "RGB"
            thumb.verify()

    def test_creates_unique_paths_per_id(self, tmp_path: Path):
        src = tmp_path / "src.jpg"
        _make_test_image(src)
        cache_root = tmp_path / "thumbnails"
        cache = ThumbnailCache(cache_root)

        p1 = cache.create("a", src)
        p2 = cache.create("b", src)
        assert p1 != p2


class TestThumbnailRead:
    def test_read_returns_path_to_existing_file(self, tmp_path: Path):
        src = tmp_path / "src.jpg"
        _make_test_image(src)
        cache_root = tmp_path / "thumbnails"
        cache = ThumbnailCache(cache_root)

        created = cache.create("photo-001", src)
        read = cache.read("photo-001")
        assert read == created
        assert read.exists()

    def test_read_missing_raises(self, tmp_path: Path):
        cache = ThumbnailCache(tmp_path / "nope")
        with pytest.raises(FileNotFoundError):
            cache.read("no-such-id")


class TestThumbnailDelete:
    def test_delete_removes_file(self, tmp_path: Path):
        src = tmp_path / "src.jpg"
        _make_test_image(src)
        cache_root = tmp_path / "thumbnails"
        cache = ThumbnailCache(cache_root)

        created = cache.create("photo-001", src)
        assert created.exists()

        cache.delete("photo-001")
        assert not created.exists()

    def test_delete_missing_is_noop(self, tmp_path: Path):
        cache = ThumbnailCache(tmp_path / "nonexistent")
        # Should not raise
        cache.delete("no-such-id")

    def test_delete_only_removes_file_inside_cache_root(self, tmp_path: Path):
        src = tmp_path / "src.jpg"
        _make_test_image(src)
        cache_root = tmp_path / "thumbnails"
        cache = ThumbnailCache(cache_root)

        cache.create("photo-001", src)
        # Attempt to delete a path outside cache_root must not succeed
        outside = tmp_path / "outside.txt"
        outside.write_text("safe")
        cache.delete("../../../outside")  # path traversal
        assert outside.exists(), "must not delete files outside cache_root"


class TestPathTraversal:
    """Regression: sibling-directory attacks must be blocked."""

    def test_create_blocks_sibling_dir_traversal(self, tmp_path: Path):
        src = tmp_path / "src.jpg"
        _make_test_image(src)
        cache_root = tmp_path / "thumbnails"
        cache = ThumbnailCache(cache_root)

        # Sibling directory: ../thumbnails-evil/victim
        evil = tmp_path / "thumbnails-evil"
        evil.mkdir()
        victim = evil / "victim.jpg"
        victim.write_bytes(b"do-not-touch")

        with pytest.raises(ValueError, match="越界"):
            cache.create("../thumbnails-evil/victim", src)

        assert victim.read_bytes() == b"do-not-touch"

    def test_read_blocks_sibling_dir_traversal(self, tmp_path: Path):
        cache_root = tmp_path / "thumbnails"
        cache_root.mkdir()
        cache = ThumbnailCache(cache_root)

        evil = tmp_path / "thumbnails-evil"
        evil.mkdir()
        victim = evil / "victim.jpg"
        victim.write_bytes(b"do-not-touch")

        with pytest.raises(ValueError, match="越界"):
            cache.read("../thumbnails-evil/victim")

    def test_delete_blocks_sibling_dir_traversal(self, tmp_path: Path):
        cache_root = tmp_path / "thumbnails"
        cache_root.mkdir()
        cache = ThumbnailCache(cache_root)

        evil = tmp_path / "thumbnails-evil"
        evil.mkdir()
        victim = evil / "victim.jpg"
        victim.write_bytes(b"do-not-touch")

        cache.delete("../thumbnails-evil/victim")
        assert victim.read_bytes() == b"do-not-touch"
